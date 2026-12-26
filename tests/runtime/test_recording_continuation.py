"""Only the committed history may authorize a new recording."""

from contextlib import closing
import sqlite3

import pytest

from scripts import confirmation_checks as checks

from qmtl_runtime import dispatch, kernel, transport
from qmtl_runtime.dispatch import Journal
from qmtl_runtime.kernel import Kernel
from qmtl_runtime.transport import Failure, encode
from scripts.action_cases import DATA, episode
from scripts.dispatch_cases import case, config, prepared, quote, record, request, send

SAMPLE, WANT = case("recording_continuation")


def pending(path, kernel_path):
    return Journal(path, kernel_path, config(limit=SAMPLE["limit"]), create=True)


def stored(path):
    with closing(sqlite3.connect(path)) as db:
        rows = db.execute("select frame from entries order by n").fetchall()
    return len(rows), transport.decode(rows[-1][0])["reserved"]


@pytest.mark.parametrize("fault", ["insert", "commit"])
def test_aborted_computation_is_not_an_authority(tmp_path, kernel_path, fault):
    path = tmp_path / "ledger"
    order = request(SAMPLE["order"], SAMPLE["quantity"])
    seed = prepared(order)
    assert [e["type"] for e in seed] == SAMPLE["prepared"]
    observed = []

    def observe(result):
        count, reserved = stored(path)
        observed.append(
            (
                count,
                int(result is not None and result.outbound is not None),
                reserved,
                None if result is None else result.duplicate,
            )
        )

    def inject(code, name, *_):
        if (code, name) == fail:
            return sqlite3.SQLITE_DENY
        return sqlite3.SQLITE_OK

    with pending(path, kernel_path) as owner:
        record(owner, seed)
        fail = (
            (sqlite3.SQLITE_INSERT, "entries")
            if fault == "insert"
            else (sqlite3.SQLITE_TRANSACTION, "COMMIT")
        )
        owner._db.set_authorizer(inject)
        with pytest.raises(Failure, match="recovery_required"):
            owner.apply("consume", send(order))
        owner._db.set_authorizer(None)
        observe(None)
        observe(owner.apply("consume", send(order)))
        observe(owner.apply("consume", send(order)))
    with Journal(path, kernel_path, config()) as reopened:
        observe(reopened.apply("consume", send(order)))
    rows = (WANT[k] for k in ("committed_rows", "commands", "reserved", "duplicate"))
    assert observed == list(zip(*rows, strict=True))


CORRUPTION = {
    "event": ("update entries set body=? where n=1", (encode(quote(n=2)),)),
    "response": ("update entries set frame=? where n=2", (b"{}",)),
    "dispatch": ("update entries set dispatch=? where n=3", (b"{}",)),
    "digest": ("update entries set digest='replaced' where n=1", ()),
    "tail": ("update metadata set tail='replaced'", ()),
    "missing": ("delete from entries where n=2", ()),
}


@pytest.mark.parametrize("damage", SAMPLE["changed"])
def test_damage_while_running_blocks_both_reuse_and_dispatch(tmp_path, kernel_path, damage):
    path = tmp_path / "ledger"
    with pending(path, kernel_path) as owner:
        record(owner, prepared(request()))
        with closing(sqlite3.connect(path)) as other:
            with other:
                other.execute(*CORRUPTION[damage])
        for key, event in (("e1", quote()), ("consume", send(request()))):
            with pytest.raises(Failure, match=WANT["on_damage"]):
                owner.apply(key, event)
        (consumed,) = owner._db.execute(
            "select count(*) from entries where request='consume'"
        ).fetchone()
        assert consumed == WANT["commands_on_damage"]


def test_last_writer_is_seen_even_when_the_caller_changes_a_returned_frame(tmp_path, kernel_path):
    path = tmp_path / "ledger"
    order = request()
    with pending(path, kernel_path) as first:
        record(first, prepared(order))
        with Journal(path, kernel_path, config()) as second:
            actual = second.apply("consume", send(order))
            assert actual.outbound
            actual.frame.clear()
            second.read().frames[-1].clear()
            for owner in first, second:
                repeat = owner.apply("consume", send(order))
                assert repeat.duplicate and not repeat.outbound and repeat.frame["reserved"] == 10
                repeat.frame.clear()
            assert first.read() == second.read()
            assert len(first.read().keys) == 4


def test_private_step_requires_a_matching_position_and_a_fresh_start_on_refusal(kernel_path):
    with Kernel(kernel_path, journal=True) as owner:
        step = dict(after=0, event=quote())
        with pytest.raises(Failure, match="invalid_checkpoint"):
            owner("accountReplay", **step)
        assert owner("accountReplay", config=config(), events=[]) == []
        with pytest.raises(Failure, match="invalid_checkpoint"):
            owner("accountReplay", after=2, event=quote())
        with pytest.raises(Failure, match="invalid_checkpoint"):
            owner("accountReplay", **step)
        owner("accountReplay", config=config(), events=[])
        (frame,) = owner("accountReplay", **step)
    with Kernel(kernel_path) as ordinary:
        with pytest.raises(Failure):
            ordinary("accountReplay", **step)
        assert ordinary("accountReplay", config=config(), events=[quote()]) == [frame]


@pytest.mark.parametrize("name", DATA["paths"])
def test_each_extension_has_the_same_frame_and_full_replay_size(tmp_path, kernel_path, name):
    trial = episode(name)
    events = []
    with (
        Kernel(kernel_path) as reference,
        Journal(tmp_path / "ledger", kernel_path, trial.config, create=True) as owner,
    ):
        for key, event in trial.events:
            events.append(dispatch.evidence_for(event, dispatch.Authority.SENDER))
            full = reference.exchange("accountReplay", config=trial.config, events=events)
            result = owner.apply(key, event)
            assert result.frame == full.value[-1]
            assert owner._checkpoint.request_bytes == full.request_bytes
            assert owner._checkpoint.response_bytes == full.response_bytes
        assert list(owner.read().frames) == full.value


@pytest.mark.parametrize("shortfall,code", [(1, "message_limit"), (2, "kernel_unavailable")])
def test_small_step_cannot_commit_if_full_recovery_would_overflow(
    tmp_path, kernel_path, monkeypatch, shortfall, code
):
    path = tmp_path / "ledger"
    order = request()
    prior = prepared(order)
    events = [dispatch.evidence_for(e, dispatch.Authority.SENDER) for e in [*prior, send(order)]]
    with Kernel(kernel_path) as plain:
        result = plain.exchange("accountReplay", config=config(), events=events)
    limit = result.response_bytes - shortfall
    assert result.request_bytes < limit
    with pending(path, kernel_path) as owner:
        record(owner, prior)
        with monkeypatch.context() as patch:
            for module in (dispatch, kernel, transport):
                patch.setattr(module, "LIMIT", limit)
            with pytest.raises(Failure, match=code):
                owner.apply("consume", send(order))
        assert stored(path) == (3, 10)
    with Journal(path, kernel_path, config()) as restored:
        assert restored.apply("consume", send(order)).outbound


@pytest.mark.parametrize("fault", checks.DATA["recording"]["faults"])
def test_no_recording_without_both_writes(kernel_path, fault):
    assert checks.columns(checks.recording(kernel_path, fault)) == checks.EXPECTED["recording"]
