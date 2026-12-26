"""Rehearse custody handoff with two distinct private volumes and real journals."""

from contextlib import closing
from pathlib import Path
import json
import shutil
import sqlite3
import time

import pytest
from qmtl_runtime.deployment import Deployment, Project
from qmtl_runtime.layout import provision
from qmtl_runtime.snapshots import backup, relocate
from qmtl_runtime.transport import Channel, Failure


def test_offline_handoff(tmp_path, kernel_path, examples, monkeypatch):
    root = tmp_path / "source"
    volume = tmp_path / "storage"
    project = provision(root, volume, Project.open)["project"]
    tmp = tmp_path / "snapshot"
    move = tmp_path / "current"
    owner = Deployment(root, kernel_path, mode="pseudo-distributed")
    with owner:
        assert owner.data == volume.resolve()
        assert owner.kernel.parent.parent == volume / "artifacts"
        with pytest.raises(Failure, match="project_busy"):
            backup(root, tmp)
        old = owner.client()
        for name in ["publish", "analyze"]:
            result = old.call(
                {
                    "op": "submit",
                    "world": "research",
                    "request_id": name,
                    "dag": examples[0]["input"][name],
                }
            )
        deadline = time.monotonic() + 10
        while True:
            original = old.call({"op": "trace", "request_id": "analyze"})["progress"]["trace"]
            if original["complete_evidence"]:
                break
            assert time.monotonic() < deadline
            time.sleep(0.02)
        owner.stop("world")
        path = volume / "world/state.sqlite"
        path.rename(path.with_suffix(".save"))
        with pytest.raises(Failure, match="missing_journal"):
            owner.start("world")
        path.with_suffix(".save").rename(path)
    first = tmp_path / "before"
    backup(root, first)
    with Deployment(root, kernel_path, mode="distributed") as active:
        active.operate("world", {"op": "permission", "subject": "researcher", "read": False})
    with pytest.raises(Failure, match="stale_snapshot"):
        relocate(root, first, move)
    assert not move.exists()
    saved = backup(root, tmp)
    assert saved["project"] == project and not (tmp / "identity.json").exists()
    with pytest.raises(Failure, match="ownership_lost"):
        with Deployment(tmp, kernel_path, mode="pseudo-distributed"):
            pytest.fail()
    path = tmp / "world/state.sqlite"
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("update policy set can_read=1")
    with pytest.raises(Failure, match="invalid_checkpoint"):
        relocate(root, tmp, move)
    final = tmp_path / "final"
    assert backup(root, final) == saved
    # Interrupt after the original authority retires, before the new one activates.
    unlink = Path.unlink

    def crash(path, *args, **kwargs):
        if path == move / "preparing.json":
            raise OSError("interrupted")
        return unlink(path, *args, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(Path, "unlink", crash)
        with pytest.raises(OSError, match="interrupted"):
            relocate(root, final, move)
    for blocked in (move, root):
        with pytest.raises(Failure, match="ownership_lost"):
            with Deployment(blocked, kernel_path, mode="distributed"):
                pytest.fail()
    assert relocate(root, final, move)["prior"] == "retired"
    with pytest.raises(Failure, match="ownership_lost"):
        relocate(root, final, tmp_path / "other")
    with Deployment(move, kernel_path, mode="distributed") as current:
        peer = current.client()
        assert peer.project == project and peer.token != old.token
        with pytest.raises(Failure, match="unauthorized"):
            Channel(peer.address, old.token, project).call({"op": "ready"})
        with pytest.raises(Failure, match="read_revoked"):
            peer.call({"op": "trace", "request_id": "analyze"})
        current.operate("world", {"op": "permission", "subject": "researcher", "read": True})
        deadline = time.monotonic() + 10
        while True:
            after = peer.call({"op": "trace", "request_id": "analyze"})
            trace = after["progress"]["trace"]
            if trace["complete_evidence"]:
                break
            assert time.monotonic() < deadline
            time.sleep(0.02)
        assert after["receipt"] == result["receipt"]
        assert trace["generation"] == original["generation"] + 2
        assert trace["events"] == original["events"]
    inv = json.loads((move / "inventory.json").read_bytes())
    assert inv["project"] == project
    stale = tmp_path / "copy"
    shutil.copytree(move, stale, ignore=shutil.ignore_patterns("questdb"))
    with pytest.raises(Failure, match="configuration_mismatch"):
        with Deployment(stale, kernel_path, mode="distributed"):
            pytest.fail()
    path = move / "world/state.sqlite"
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("update identity set schema_no=899")
    with pytest.raises(Failure, match="configuration_mismatch"):
        with Deployment(move, kernel_path, mode="distributed"):
            pytest.fail()
    (move / "identity.json").unlink()
    with pytest.raises(Failure, match="missing_journal"):
        with Deployment(move, kernel_path, mode="distributed"):
            pytest.fail()


def test_archived_m4_upgrade():
    report = json.loads(Path("verification/m5-upgrade.json").read_text())
    assert report["baseline"] == "31d0532a3ed8647a9562b51bcfce3cab38d46f32"
    roles = ("dag", "world", "gateway", "events")
    assert report["before"] == dict.fromkeys(roles, 2)
    assert report["partial"] == {"world": 3, "events": 3, "gateway": 2, "dag": 2}
    assert report["final"] == dict.fromkeys(roles, 3)
    assert report["generations"] == [1, 3]
    assert report["ack"] == report["applied"] == 20
    assert report["receipt_matching"] is report["history_matching"] is True
    assert report["trade"] is False
    assert report["kernel"] != report["baseline_kernel"]
    assert report["old_artifact"] != report["new_artifact"]
    assert report["mixed_build"] == {"code": "configuration_mismatch", "stage": "artifact"}
    assert (
        report["partial_rollback"]
        == report["rollback"]
        == {"reason": "configuration_mismatch", "stage": "world"}
    )
    assert report["interrupted_after_us"] > 0 and report["restored_us"] > 0
