"""Interrupted startup, supervisor lifetime and publication of the retained kernel."""

import asyncio
import json
from pathlib import Path
from threading import Event
import subprocess
import sys

import pytest

from qmtl import AsyncSession, Session, Failure
from qmtl_runtime.layout import StorageLayout, digest
from qmtl_runtime import layout

FIXTURE = json.loads(Path("contracts/fixtures/storage_handoff.json").read_bytes())
START = FIXTURE["input"]["startup"]
WANT = FIXTURE["expected"]["cleanup"]


@pytest.mark.parametrize("failure", [False, True])
def test_cancel_twice_before_local_start_returns(monkeypatch, failure):
    entered = Event()
    let_start = Event()
    closed = []

    class Candidate:
        def close(self):
            closed.append(self)

    def local(*args, **kwargs):
        entered.set()
        assert let_start.wait(4)
        if failure:
            raise Failure("startup_failed", stage="launcher")
        return Candidate()

    async def scenario():
        opening = asyncio.create_task(AsyncSession.local("example"))
        try:
            assert await asyncio.to_thread(entered.wait, 3)
            for _ in range(START["cancel_requests"]):
                opening.cancel()
                await asyncio.sleep(0)
        finally:
            let_start.set()
        with pytest.raises(asyncio.CancelledError):
            await asyncio.wait_for(opening, 3)

    monkeypatch.setattr(Session, "local", local)
    asyncio.run(scenario())
    assert len(closed) == (0 if failure else WANT["closed"])


def test_repeat_cancel_during_cleanup_waits_for_its_owner(monkeypatch):
    opening, finish_open, stopping, finish_close = Event(), Event(), Event(), Event()

    class Candidate:
        def close(self):
            stopping.set()
            assert finish_close.wait(4)

    def local(*args, **kwargs):
        opening.set()
        assert finish_open.wait(4)
        return Candidate()

    async def scenario():
        task = asyncio.create_task(AsyncSession.local("example"))
        try:
            assert await asyncio.to_thread(opening.wait, 3)
            task.cancel()
            await asyncio.sleep(0)
            finish_open.set()
            assert await asyncio.to_thread(stopping.wait, 3)
            task.cancel()
            await asyncio.sleep(0)
            assert not task.done()
        finally:
            finish_open.set()
            finish_close.set()
        with pytest.raises(asyncio.CancelledError):
            await asyncio.wait_for(task, 3)

    monkeypatch.setattr(Session, "local", local)
    asyncio.run(scenario())


def test_interrupted_copy_can_retry_without_touching_a_published_file(tmp_path, monkeypatch):
    source = tmp_path / "kernel"
    source.write_bytes(b"example kernel")
    volume = StorageLayout(tmp_path / "project", tmp_path / "dedicated", "example")
    dest = volume.data / "artifacts" / digest(source) / "qmtl-kernel"

    def broken(source, output):
        output.write(source.read(4))
        raise OSError("copy interrupted")

    with monkeypatch.context() as patch:
        patch.setattr(layout.shutil, "copyfileobj", broken)
        with pytest.raises(OSError, match="copy interrupted"):
            volume.kernel(source)
    assert dest.exists() == WANT["published_on_failure"]
    assert volume.kernel(source) == dest and dest.read_bytes() == source.read_bytes()
    assert dest.stat().st_mode & 0o777 == 0o500
    other = tmp_path / "other"
    other.write_bytes(b"different")
    other.replace(dest)
    with pytest.raises(Failure, match=WANT["wrong_digest"]):
        volume.kernel(source)
    assert dest.read_bytes() == b"different"


def test_process_exit_during_copy_leaves_no_published_prefix(tmp_path):
    source = tmp_path / "kernel"
    source.write_bytes(b"contents")
    volume = StorageLayout(tmp_path / "root", tmp_path / "volume", "example")
    dest = volume.data / "artifacts" / digest(source) / "qmtl-kernel"
    script = """
import os,sys
from pathlib import Path
from qmtl_runtime import layout
def crash(src,output):
    output.write(src.read(2))
    output.flush()
    os._exit(93)
layout.shutil.copyfileobj=crash
root,data,source=map(Path,sys.argv[1:])
layout.StorageLayout(root,data,"example").kernel(source)
"""
    finished = subprocess.run(
        [sys.executable, "-c", script, volume.root, volume.data, source],
        cwd=Path(layout.__file__).resolve().parents[1],
        timeout=15,
    )
    assert finished.returncode == 93 and not dest.exists()
    assert volume.kernel(source).read_bytes() == source.read_bytes()
    assert list(dest.parent.iterdir()) == [dest]


def test_publication_checks_staged_contents_and_never_replaces_a_final_name(tmp_path, monkeypatch):
    source = tmp_path / "kernel"
    source.write_bytes(b"complete")
    volume = StorageLayout(tmp_path / "root", tmp_path / "volume", "project")
    dest = volume.data / "artifacts" / digest(source) / "qmtl-kernel"

    with monkeypatch.context() as patch:
        patch.setattr(layout.shutil, "copyfileobj", lambda src, out: out.write(b"other"))
        with pytest.raises(Failure, match="configuration_mismatch"):
            volume.kernel(source)
    assert not list(dest.parent.iterdir())

    def raced(temp, path):
        path.write_bytes(b"raced")
        path.chmod(0o500)
        raise FileExistsError()

    with monkeypatch.context() as patch:
        patch.setattr(layout.os, "link", raced)
        with pytest.raises(Failure, match="configuration_mismatch"):
            volume.kernel(source)
    assert dest.read_bytes() == b"raced" and list(dest.parent.iterdir()) == [dest]
    dest.unlink()
    dest.symlink_to(source)
    with pytest.raises(Failure, match="configuration_mismatch"):
        volume.kernel(source)
    assert dest.is_symlink() and source.read_bytes() == b"complete"


def test_cancelled_close_is_joined_even_when_another_caller_is_waiting():
    started, finish = Event(), Event()
    stopped = []

    class Supervisor:
        def close(self):
            started.set()
            assert finish.wait(5)
            stopped.append(True)

    async def scenario():
        owner = AsyncSession(Supervisor())
        first = asyncio.create_task(owner.close())
        try:
            assert await asyncio.to_thread(started.wait, 3)
            other = asyncio.create_task(owner.close())
            await asyncio.sleep(0)
            for _ in range(2):
                first.cancel()
                await asyncio.sleep(0)
            assert not first.done() and not other.done()
        finally:
            finish.set()
        with pytest.raises(asyncio.CancelledError):
            await first
        await other
        await owner.close()

    asyncio.run(scenario())
    assert stopped == [True]


def test_loop_shutdown_does_not_cancel_the_supervisors_cleanup(monkeypatch):
    started, complete = Event(), Event()
    stopped = []

    class Supervisor:
        def close(self):
            stopped.append(True)

    def local(*args, **kwargs):
        started.set()
        assert complete.wait(5)
        return Supervisor()

    async def scenario():
        task = asyncio.create_task(AsyncSession.local("shutdown"))
        try:
            assert await asyncio.to_thread(started.wait, 3)
            task.cancel()
            await asyncio.sleep(0)
        finally:
            complete.set()
        # asyncio.run now cancels outstanding tasks, including the opening task.

    monkeypatch.setattr(Session, "local", local)
    asyncio.run(scenario())
    assert stopped == [True]
