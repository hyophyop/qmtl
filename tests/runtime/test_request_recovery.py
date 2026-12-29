"""Read authority, explicit recovery and compatibility through a real paper world."""

import json

import pytest
from qmtl import Failure, Quotes, Session

from scripts.strategy_cases import FIXTURES

WANT = json.loads((FIXTURES / "request_recovery.json").read_bytes())["expected"]
MAKER = Quotes("X", 5, 12, 2, 1)


def test_refresh_only_addresses_the_accepted_run(tmp_path, kernel_path, monkeypatch):
    with Session.local(tmp_path) as session:
        held = session.world("paper").submit(MAKER, request_id="q7", data="day1").wait()
        exchange = session._call
        calls = []

        def read(message, *, read_limit=None):
            assert message == {"op": message["op"], "run": held.run}
            calls.append(message["op"])
            if len(calls) == 4:
                assert 0 < read_limit <= 10
            else:
                assert read_limit is None
            response = exchange(message, read_limit=read_limit)
            assert "reference_scope" not in response
            return response

        monkeypatch.setattr(session, "_call", read)
        for method in (held.status, held.result, held.trace, held.wait, held.resume):
            method()
        assert calls == ["lookup", "lookup", "trace", "lookup", "resume"]


def test_checked_lookup_is_read_only_and_scoped(tmp_path, kernel_path, monkeypatch):
    with Session.local(tmp_path) as session:
        world = session.world("paper")
        submitted = world.submit(MAKER, request_id="q7", data="day1")
        (path,) = tmp_path.glob(".qmtl-requests-*/*.qref")
        original = path.read_bytes()
        exchange = session._call
        calls = []

        def call(message):
            calls.append(message["op"])
            response = exchange(message)
            if message["op"] == "lookup" and "request_id" in message:
                assert len(response["reference_scope"]) == 64
                if variant == "previous":
                    del response["reference_scope"]
                if variant == "invalid":
                    response["reference_scope"] = bad
                if variant == "action":
                    response["receipt"]["action"] = response["summary"]["action"] = "simulate"
            return response

        monkeypatch.setattr(session, "_call", call)
        for variant in ("current", "previous"):
            calls.clear()
            recovered = world.lookup("q7")
            assert recovered.receipt == submitted.receipt
            assert calls == WANT["calls"][variant]
            assert path.read_bytes() == original

        variant = "invalid"
        for bad in (None, 1, True, {}, "x" * 64, ".", "f" * 63, "a" * 65):
            calls.clear()
            with pytest.raises(Failure, match=WANT["invalid_scope"]):
                world.lookup("q7")
            assert calls == WANT["calls"][variant]

        variant = "action"
        with pytest.raises(Failure, match="invalid_response"):
            world.lookup("q7")

        variant = "current"
        path.write_bytes(original[:-1])
        assert recovered.status() == submitted.status()
        with pytest.raises(Failure, match=WANT["cases"]["damaged"]):
            world.lookup("q7")
        assert path.read_bytes() == original[:-1]

        # A missing target behind a symlink is not an absent reference.
        path.unlink()
        path.symlink_to(tmp_path / "missing")
        with pytest.raises(Failure, match="recovery_required"):
            world.lookup("q7")
        path.unlink()
        assert world.lookup("q7").receipt == submitted.receipt
        assert not path.exists()


def test_matching_file_only(tmp_path, kernel_path, monkeypatch):
    with Session.local(tmp_path) as session:
        world = session.world("paper")
        first = world.submit(MAKER, request_id="q7")
        (other,) = tmp_path.glob(".qmtl-requests-*/*.qref")
        second = world.submit(MAKER, request_id="q8")
        other.write_bytes(b"broken")
        with monkeypatch.context() as patch:

            def deny_listing(_):
                pytest.fail("A single lookup must not enumerate private request history")

            patch.setattr(type(tmp_path), "iterdir", deny_listing)
            assert world.lookup("q8").receipt == second.receipt
            with pytest.raises(Failure, match="recovery_required"):
                world.lookup("q7")
        assert first.receipt != second.receipt
        with pytest.raises(Failure, match="recovery_required"):
            world.requests()
