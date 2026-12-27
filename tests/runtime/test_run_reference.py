"""Portable receipts remain read-only across sessions and unrelated local storage."""

import json
from pathlib import Path

import pytest
from qmtl import Failure, Quotes, RunReference, Session
from qmtl.run_reference import receipt_bytes

SPEC = json.loads(Path("contracts/fixtures/run_reference.json").read_bytes())
DATA, EXPECTED = SPEC["input"], SPEC["expected"]
MAKER = Quotes("X", 5, 12, 2, 1)


def test_reference_canonical_bytes_and_id_limits():
    receipt = DATA["encoding_example"]
    key = RunReference._from_bytes(receipt["run"], receipt_bytes(receipt))
    assert key == RunReference.parse(EXPECTED["text"])
    assert str(key) == EXPECTED["text"]
    assert str(RunReference.parse(str(key))) == str(key)
    for run in ("X", "0a_-", "a" * 80):
        token = str(key).replace(":R7:", f":{run}:")
        assert str(RunReference.parse(token)) == token
    with pytest.raises(Failure, match="invalid_input"):
        RunReference("bad:id", "0" * 64)


def test_reopen_matches_only_the_accepted_run(tmp_path, kernel_path, monkeypatch):
    with Session.local(tmp_path) as session:
        run = session.world("paper").submit(MAKER, data="day1", request_id="q7").wait()
        other = session.world("paper").submit(MAKER, data="day1", request_id="q8").wait()
    # Reference creation is offline. A caller mutating its receipt copy cannot retarget it.
    run.receipt["run"] = other.run
    saved = str(run.reference())
    assert len(saved) == 105 and run.run in saved and "day1" not in saved
    with Session.local(tmp_path) as session:
        world = session.world("paper")
        exchange = session._call
        calls = []

        def observe(message):
            calls.append(message)
            return exchange(message)

        monkeypatch.setattr(session, "_call", observe)
        value = saved.rsplit(":", 1)[-1]
        for malformed in DATA["malformed"]:
            text = malformed.format(
                sum=value, upper=value.upper(), nonhex="z" + value[1:], long="a" * 81
            )
            with pytest.raises(Failure, match="invalid_input"):
                world.reopen(text)
        for invalid in (None, True, {}, saved.encode(), "\n" + saved, saved + "\n"):
            with pytest.raises(Failure, match="invalid_input"):
                world.reopen(invalid)
        assert not calls
        # Even a damaged local request file cannot supply or replace a run receipt.
        (original,) = tmp_path.glob(".qmtl-requests-*/7137.qref")
        original.write_bytes(b"damaged")
        reopened = world.reopen(saved)
        assert calls == [{"op": "lookup", "run": run.run}]
        assert reopened.receipt == run.receipt
        assert reopened.summary() == run.summary()
        assert world.reopen(reopened.reference()).receipt == run.receipt
        assert original.read_bytes() == b"damaged"
        changed = saved[:-1] + ("0" if saved[-1] != "0" else "1")
        for invalid in (changed, saved.replace(run.run, other.run)):
            with pytest.raises(Failure, match="recovery_required") as exc:
                world.reopen(invalid)
            assert exc.value.stage == "reference"
        with pytest.raises(Failure, match="not_found"):
            world.reopen(saved.replace(run.run, "unknown"))
        assert all(c.keys() == {"op", "run"} and c["op"] == "lookup" for c in calls)
        assert len(calls) == 5
        with pytest.raises(Failure, match="recovery_required"):
            world.lookup("q7")
        assert reopened.resume().receipt == run.receipt
