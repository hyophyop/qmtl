"""A command may escape only once, after its complete ordered prefix is durable."""

import sqlite3
from contextlib import closing

import pytest
from qmtl_runtime import dispatch, kernel, transport
from qmtl_runtime.dispatch import Authority, Journal, command_record, evidence_for
from qmtl_runtime.kernel import Kernel
from qmtl_runtime.transport import Failure, encode

from scripts.action_cases import episode, verify
from scripts.dispatch_cases import (
    case,
    config,
    grant,
    quote,
    request,
    reserve,
    revoke,
    send,
    trade,
)
from scripts.dispatch_trial import crash_trial, interrupt_inputs

DATA, WANT = case("ready_dispatch")


@pytest.mark.parametrize("location", [Authority.SENDER, Authority.PROCESS_WAL])
@pytest.mark.parametrize("name", DATA["paths"])
def test_action_prefixes_match_full_replay_at_each_commit(tmp_path, kernel_path, name, location):
    trial = episode(name)
    files = tmp_path / "journal"
    frames = []
    observed = []
    commits = 0
    with (
        Journal(files, kernel_path, trial.config, create=True, location=location) as owner,
        Kernel(kernel_path) as reference,
    ):
        while len(frames) < len(trial.events):
            pending = trial.events[len(frames) :]
            applied = owner.apply_ready(pending)
            assert applied and not any(e.duplicate for e in applied)
            assert all(e.outbound is None for e in applied[:-1])
            commits += 1
            for (_, event), effect in zip(pending, applied):
                observed.append(evidence_for(event, location))
                frames.append(effect.frame)
            full = reference.exchange("accountReplay", config=trial.config, events=observed)
            assert frames == full.value
            command = command_record(frames[-1])
            assert applied[-1].outbound == (encode(command) if command else None)
            assert owner._checkpoint.request_bytes == full.request_bytes
            assert owner._checkpoint.response_bytes == full.response_bytes
        assert len(frames) == WANT["events"][name]
        assert commits == WANT["commits"][name]
        verify(trial, frames)
    with Journal(files, kernel_path, trial.config, location=location) as restored:
        assert restored.read().frames == tuple(frames)
        for n in range(len(trial.events)):
            (duplicate,) = restored.apply_ready(trial.events[n:])
            assert (
                duplicate.duplicate and duplicate.outbound is None and duplicate.frame == frames[n]
            )


def test_no_wait_for_more_input_or_lookahead_past_attempt(tmp_path, kernel_path):
    r = request()
    variants = dict(
        quote=quote(),
        reserve=reserve(r),
        send=send(r),
        grant=grant(r),
        revoke=revoke(r, 3),
        trade=trade(r, 4),
    )
    for idx, (kinds, n) in enumerate(zip(DATA["ready"], WANT["taken"], strict=True)):
        events = tuple((f"k{i}", variants[k]) for i, k in enumerate(kinds))
        with Journal(tmp_path / f"case{idx}", kernel_path, config(), create=True) as owner:
            assert len(owner.apply_ready(events)) == n
            assert owner.read().keys == tuple(key for key, _ in events[:n])
    with Journal(tmp_path / "fence", kernel_path, config(), create=True) as owner:
        for bad in ((), iter(()), ((),), (("bad key", {}),), (("key", 1),)):
            with pytest.raises(Failure, match="invalid_input"):
                owner.apply_ready(bad)
        (denied,) = owner.apply_ready((("x", send(r)), ("not an id", object())))
        assert denied.outbound is None
        (again,) = owner.apply_ready((("x", send(r)), ("bad", object())))
        assert again.duplicate and again.outbound is None
        (one,) = owner.apply_ready((("y", quote()), ("y", reserve(r))))
        assert not one.duplicate
        with pytest.raises(Failure, match="request_conflict"):
            owner.apply("y", reserve(r))
        assert owner.read().keys == ("x", "y")


@pytest.mark.parametrize("point", DATA["cuts"][:3])
def test_failed_prefix_commits_nothing_and_retry_is_exact(tmp_path, kernel_path, point):
    idx = DATA["cuts"].index(point)
    settings, seed, offered = interrupt_inputs("after_commit")
    assert [key for key, _ in offered] == DATA["account"]
    db = tmp_path / "ledger"

    def guard(code, action, *_):
        if code == sqlite3.SQLITE_TRANSACTION and action == "COMMIT":
            return sqlite3.SQLITE_DENY
        return sqlite3.SQLITE_OK

    with Journal(db, kernel_path, settings, create=True) as owner:
        for key, event in seed:
            owner.apply(key, event)
        if point == "commit":
            owner._db.set_authorizer(guard)
        else:
            before = {
                "insert": "insert on entries when new.request='reserve'",
                "metadata": "update of tail on metadata",
            }
            owner._db.execute(
                f"create trigger skip before {before[point]} begin select raise(ignore); end"
            )
        with pytest.raises(Failure, match=WANT["on_damage"]):
            owner.apply_ready(offered)
        owner._db.set_authorizer(None)
        owner._db.execute("drop trigger if exists skip")
        assert owner._checkpoint is None
        with closing(sqlite3.connect(db)) as other:
            assert (
                other.execute("select count(*) from entries").fetchone()[0]
                == len(seed) + WANT["new_entries"][idx]
            )
        history = owner.read()
        assert history.frames[-1]["reserved"] == WANT["reserved"][idx]
        *earlier, final = owner.apply_ready(offered)
        assert not any(e.outbound for e in earlier)
        assert bool(final.outbound) == WANT["retry_bytes"][idx]
        assert final.frame["command"]["id"] == DATA["command"]
        assert owner.read().keys == tuple(key for key, _ in (*seed, *offered))


@pytest.mark.parametrize("point", DATA["cuts"][3:])
def test_process_loss_does_not_restore_consumed_authority(tmp_path, kernel_path, point):
    idx = DATA["cuts"].index(point)
    row = crash_trial(tmp_path, kernel_path, point)
    assert row["new_entries"] == WANT["new_entries"][idx]
    assert row["restored"]["reserved"] == WANT["reserved"][idx]
    assert row["restored"]["action"] == "reconcile"
    assert row["consumption"]["command"]["id"] == DATA["command"]
    assert bool(row["resends"]) == WANT["retry_bytes"][idx]
    assert row["bytes"] == {"after_commit": 0, "after_first": 1, "after_write": row["full"]}[point]


def test_late_revoke_and_expiry_inside_a_ready_queue(tmp_path, kernel_path):
    r = request()
    with Journal(tmp_path / "withdraw", kernel_path, config(), create=True) as j:
        j.apply("g", grant(r))
        head = (("q", quote()), ("r", reserve(r)), ("withdraw", revoke(r, 3)), ("issue", send(r)))
        assert len(j.apply_ready(head)) == 2
        assert len(j.apply_ready(head[2:])) == 1
        (blocked,) = j.apply_ready(head[3:])
        assert blocked.frame["reason"] == WANT["blocked_after_withdrawal"]
        assert blocked.outbound is None
        assert blocked.frame["reserved"] == r["quantity"]
    with Journal(tmp_path / "expires", kernel_path, config(), create=True) as j:
        j.apply("g", grant(r, expires=4, bound=[4, 0]))
        q, reserved, blocked = j.apply_ready(
            (("q", quote()), ("r", reserve(r)), ("send", send(r, t=4)))
        )
        assert reserved.frame["reserved"] == r["quantity"]
        assert blocked.frame["reason"] == "expired"
        assert blocked.outbound is None


def test_malformed_tail_never_consumes_the_beginning(tmp_path, kernel_path):
    r = request()
    first = (("q", quote()), ("r", reserve(r)))
    with Journal(tmp_path / "invalid", kernel_path, config(), create=True) as journal:
        journal.apply("g", grant(r))
        with pytest.raises(Failure):
            journal.apply_ready(first + (("open", {**send(r), "unexpected": 0}),))
        assert journal._checkpoint is None
        assert journal.read().keys == ("g",)
        assert journal.apply_ready(first + (("open", send(r)),))[-1].outbound


def test_kernel_rejects_multiple_attempts_and_intervening_authority(kernel_path):
    r = request()
    events = [quote(), reserve(r), send(r), revoke(r, 3)]
    q, hold, issue, deny = [evidence_for(e, Authority.SENDER) for e in events]
    with Kernel(kernel_path, journal=True) as private:
        for batch in (
            [],
            [q],
            [q, q],
            [issue, issue],
            [hold, deny, issue],
            [issue, q],
            [q, hold, issue, issue],
        ):
            private("accountReplay", config=config(), events=[])
            with pytest.raises(Failure, match="invalid_input"):
                private("accountReplay", after=0, events=batch)
            with pytest.raises(Failure, match="invalid_checkpoint"):
                private("accountReplay", after=0, event=q)


@pytest.mark.parametrize("limit_field", ["request_bytes", "response_bytes"])
def test_full_replay_framing_applies_to_batched_calls(
    tmp_path, kernel_path, monkeypatch, limit_field
):
    settings, seed, offered = interrupt_inputs("after_commit")
    events = [evidence_for(e, Authority.SENDER) for _, e in (*seed, *offered)]
    with Kernel(kernel_path) as reference:
        history = reference.exchange("accountReplay", config=settings, events=events)
    limit = getattr(history, limit_field) - 1
    with Journal(tmp_path / "framing", kernel_path, settings, create=True) as owner:
        for key, event in seed:
            owner.apply(key, event)
        with monkeypatch.context() as patch:
            for module in (dispatch, transport, kernel):
                patch.setattr(module, "LIMIT", limit)
            with pytest.raises(Failure, match="message_limit"):
                owner.apply_ready(offered)
        assert owner._kernel.alive() == (limit_field == "request_bytes")
    with Journal(tmp_path / "framing", kernel_path, settings) as restored:
        assert restored.read().keys == tuple(key for key, _ in seed)
        assert restored.apply_ready(offered)[-1].outbound
