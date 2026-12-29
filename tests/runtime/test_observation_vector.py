"""Recorded operator inputs, including equal-clock events and recovery."""

from copy import deepcopy

import pytest

from qmtl_runtime.transport import Failure
from scripts.dispatch_cases import case

DATA, WANT = case("observation_vector")
PLAN, FIRST, EXPAND = (DATA[k] for k in ("plan", "first", "expand"))
X, Y = EXPAND["visible"]
BEGIN, QUEUED, CORRECTION, CUT = (DATA[k] for k in ("begin", "queued", "correction", "first_cut"))


def publication(name, version, n, at, ticks):
    return dict(kind="publish", member=[name, version], writer=1, n=n, time=at, ticks=ticks)


X1, X2, Y1 = map(lambda row: publication(*row), DATA["published"])
INITIAL = [FIRST, X1, X2, EXPAND, Y1]


def frames(engine, *events, plan=PLAN):
    return engine("subscriptions", plan=plan, events=events)["frames"]


def view(frame):
    return frame["membership"]["pair"]


def failed():
    return dict(kind="lookup_failed", name="pair", scope=PLAN["scope"])


def test_dynamic_extension_missing_lookup_recovery_and_grant(engine):
    empty = FIRST | {"visible": [], "allowed": [], "revision": 3}
    added, repeated, error, waiting, again = frames(
        engine, *INITIAL[:-1], EXPAND, failed(), empty, EXPAND | {"revision": 4}
    )[-5:]
    assert added["cuts"] == WANT["start"]
    assert view(added) == view(repeated) and not repeated["cuts"]
    assert view(error)["state"] == WANT["failed"]
    assert view(waiting)["state"] == WANT["empty"]
    assert view(error)["positions"] == view(waiting)["positions"] == []
    assert view(again)["state"] == "warming" and view(again)["resolution"] == 4
    assert view(frames(engine, *INITIAL, publication("Y", 2, 2, 3, 7))[-1])["value"] == [6, 12]
    early = EXPAND | {"revision": 4, "allowed": [X]}
    stale = frames(engine, *INITIAL, early, EXPAND)[-1]
    assert stale["result"] == "old"
    assert view(stale)["positions"] == [["X", 3, 2]]
    assert view(stale)["value"] == [6]


@pytest.mark.parametrize("index,wrong", list(enumerate(("spread@2", "usd", "bar"))))
def test_check_authorized_matches_before_cardinality(engine, index, wrong):
    bad = deepcopy(EXPAND)
    bad["add"][0][-1][index] = wrong
    single = PLAN | {"queries": [["pair", "all", "one", "following", ["quote"]]]}
    held = view(frames(engine, FIRST, bad, plan=single)[-1])
    assert held["state"] == WANT["incompatible"][index] and not held["positions"]
    hidden = view(frames(engine, FIRST, bad | {"allowed": [X]}, plan=single)[-1])
    assert hidden["state"] == "warming" and hidden["positions"] == [["X", 3, 0]]
    with pytest.raises(Failure, match="invalid_port"):
        frames(engine, FIRST, plan=PLAN | {"port": bad["add"][0][-1]})


def test_dynamic_declarations_are_immutable_and_acyclic(engine):
    for parents in ([Y], [["missing", 1]]):
        cyclic = deepcopy(EXPAND)
        cyclic["add"][0][3] = parents
        with pytest.raises(Failure, match="invalid_catalog"):
            frames(engine, FIRST, cyclic)
    other = deepcopy(EXPAND)
    other["add"][0][-1][0] = "spread@2"
    with pytest.raises(Failure, match="invalid_catalog"):
        frames(engine, FIRST, EXPAND, other | {"revision": 3})
    with pytest.raises(Failure, match="wrong_scope"):
        frames(engine, FIRST, failed() | {"scope": ["study", "recording", 101, "east"]})
    from_empty = EXPAND | {"visible": [Y], "allowed": [Y]}
    result = frames(engine, from_empty, plan=PLAN | {"catalog": []})[0]
    assert view(result)["positions"] == [["Y", 2, 0]]


def moment(kind, **values):
    return {"kind": kind, "clock": BEGIN["clock"], "policy": BEGIN["policy"], "at": 20, **values}


def apply(member, n, **values):
    return moment("apply", member=member, n=n, **values)


WARM = [*INITIAL, BEGIN, *(apply([s, v], n) for s, v, n in DATA["order"])]
BOTH = [*WARM, QUEUED, CUT, CORRECTION, apply(Y, 2), apply(X, 3), CUT | {"trigger": "b", "state": 13}]


def test_fixed_cut_before_simultaneous_applications_and_explicit_correction(engine):
    timeline = frames(engine, *BOTH)
    first, second = timeline[-5], timeline[-1]
    for frame in (first, second):
        assert frame["result"] == "frozen"
        observed = frame["observation"]
        assert observed["clock"] == "mono_us" and observed["at"] == 20
        assert observed["history"] == WANT["history"] and observed["revision"] == 2
        assert observed["policy"] == 7 and observed["writers"] == [1, 1]
    before, after = [f["observation"] for f in (first, second)]
    assert before["positions"] == WANT["before"] and after["positions"] == WANT["after"]
    assert before["selected"] == WANT["selected"] and after["selected"] == WANT["corrected"]
    assert before["receipt_order"] == [2, 3] and after["receipt_order"] == [4, 5]
    assert before["applied"] == 3 and after["applied"] == 5
    assert (before["state"], after["state"]) == (12, 13)
    assert frames(engine, *BOTH[:-4])[-1] == first
    alternate = frames(engine, *BOTH[:-3], apply(X, 3), apply(Y, 2), BOTH[-1])[-1]["observation"]
    assert alternate["positions"] == after["positions"]
    assert alternate["receipt_order"] == after["receipt_order"]
    assert [s[-2] for s in alternate["selected"]] == [4, 5]
    with pytest.raises(Failure, match="duplicate_trigger"):
        frames(engine, *BOTH, CUT)


def test_history_is_contiguous_and_overlap_requires_content_equality(engine):
    overlap = QUEUED | {"n": 2, "time": 2, "ticks": 4}
    changed = overlap | {"ticks": 9}
    start, wait, dupe, bad, stopped = frames(engine, *INITIAL, BEGIN, CUT, overlap, changed, CUT)[-5:]
    assert start["observation"]["history"] == WANT["history"]
    assert wait["result"] == "warming"
    assert dupe["result"] == WANT["duplicate"] and dupe["observation"]["applied"] == 0
    assert bad == stopped == {"result": WANT["conflict"], "observation": None}
    assert frames(engine, *WARM, overlap, apply(X, 2), CUT)[-1]["observation"]["applied"] == 3
    for index in (3, 4):
        missing = deepcopy(BEGIN)
        missing["sources"][0][index] = 4
        with pytest.raises(Failure, match="gap"):
            frames(engine, *INITIAL, missing)


def test_gap_is_an_interval_and_recovery_does_not_skip_or_double_apply(engine):
    later = QUEUED | {"n": 4, "ticks": 9}
    events = [*WARM, later, apply(X, 4), CUT]
    for frame in frames(engine, *events)[-3:]:
        assert frame["result"] == "gap"
        assert frame["observation"]["gaps"] == WANT["missing"]
        assert frame["observation"]["applied"] == 3
    recovered = frames(engine, *events, QUEUED, apply(X, 3), apply(X, 4), apply(X, 3), CUT)
    assert recovered[-2]["result"] == WANT["duplicate"]
    assert recovered[-1]["observation"]["applied"] == 5
    assert recovered[-1]["observation"]["positions"][0] == ["X", 3, 4, 4]
    far = frames(engine, *WARM, later | {"n": 2**45})[-1]["observation"]
    assert far["gaps"] == [["X", 3, 3, 2**45 - 1]]


def test_recover_overflow_from_verified_log_only(engine):
    recover = moment("recover", member=X)
    replay = [*INITIAL, BEGIN | {"capacity": 1}, *WARM[len(INITIAL) + 1:],
              QUEUED, QUEUED | {"n": 4, "ticks": 9}, CUT, recover]
    held = frames(engine, *replay)
    assert held[-3]["result"] == held[-2]["result"] == WANT["overrun"]
    assert held[-2]["observation"]["gaps"] == [["X", 3, 4, 4]]
    assert held[-1]["result"] == "recovery_required"
    logged = [publication("X", 3, 3, 11, 8), publication("X", 3, 4, 11, 9)]
    late = frames(engine, *replay, *logged, recover, apply(X, 3), apply(X, 4), CUT)
    assert late[-4]["result"] == "recovered"
    assert late[-1]["observation"]["positions"] == [["X", 3, 4, 4], ["Y", 2, 1, 1]]
    assert late[-1]["observation"]["applied"] == 5
    damaged = [logged[0], logged[1] | {"ticks": 99}]
    assert frames(engine, *replay, *damaged, recover)[-1]["result"] == WANT["conflict"]


DURABLE = DATA["publish_correction"]
GAP, RESTORE, X3, X4 = DATA["repair_x"]
REREAD_X = moment("recover", member=X)
REREAD_Y = moment("recover", member=Y)
REPAIR = [GAP, CUT, RESTORE, CUT, X3, CUT, X4, REREAD_X]


def test_correction_link_survives_publication_receipt_and_recovery(engine):
    later = apply(Y, 2)
    for order in ((CORRECTION, DURABLE), (DURABLE, CORRECTION)):
        trace = frames(engine, *WARM, *order, DURABLE, REREAD_Y, later, CUT)
        assert [f["result"] for f in trace[-4:]] == [WANT["duplicate"], "recovered", "applied", "frozen"]
        assert trace[-1]["observation"]["selected"][1] == WANT["durable_y"]
        assert trace[-1]["observation"]["received"] == 4
    historic = [*INITIAL, DURABLE, BEGIN, *WARM[len(INITIAL) + 1:], later, CUT]
    assert frames(engine, *historic)[-1]["observation"]["selected"][1] == WANT["protected_y"]
    partial = deepcopy(BEGIN)
    partial["sources"][1][3] = 2
    with pytest.raises(Failure, match="invalid_correction"):
        frames(engine, *INITIAL, DURABLE, partial)


def test_corrections_cannot_be_silently_replaced_by_ordinary_publications(engine):
    ordinary = {k: v for k, v in DURABLE.items() if k != "corrects"}
    rejected = {"result": WANT["conflict"], "observation": None}
    for pair in ((ordinary, CORRECTION), (CORRECTION, ordinary), (DURABLE, ordinary)):
        assert frames(engine, *WARM, *pair, CUT)[-1] == rejected
    for target in [0, 2, 3]:
        with pytest.raises(Failure, match="invalid_correction"):
            frames(engine, *WARM, DURABLE | {"corrects": target})
    with pytest.raises(Failure):
        frames(engine, *WARM, DURABLE | {"corrects": None})
    backdated = X3 | {"time": 1, "corrects": 1}
    trace = frames(engine, *WARM, backdated, X4 | {"time": 1}, CUT)
    assert [f["result"] for f in trace[-3:]] == ["published", "conflict", WANT["conflict"]]


def test_recovered_overflow_and_missing_rows_keep_the_original_reference(engine):
    # The incoming Y3 overtakes Y2. Replay must preserve both original links.
    later = CORRECTION | {"n": 3, "ticks": 8}
    log = [DURABLE, DURABLE | {"n": 3, "ticks": 8}]
    # The overflow was received once before being read a second time.
    for events, receipts in (([later], 5), ([CORRECTION, later], 6)):
        start = [*INITIAL, BEGIN | {"capacity": 1}, *WARM[len(INITIAL) + 1:], *events]
        trace = frames(engine, *start, *log, REREAD_Y, apply(Y, 2), CUT, apply(Y, 3),
                       apply(Y, 3), CUT | {"trigger": "last"})
        second = trace[-4]["observation"]
        assert second["selected"][1] == WANT["durable_y"]
        assert (second["received"], second["applied"]) == (receipts, 4)
        last = trace[-1]["observation"]
        assert last["selected"][1] == ["Y", 2, 3, 1, 8, 20, 20, 5, 1]
        assert (last["received"], last["applied"]) == (receipts, 5)
        assert trace[-2]["result"] == WANT["duplicate"]
        bad = log[-1] | {"corrects": 2}
        assert frames(engine, *start, DURABLE, bad, REREAD_Y)[-1]["result"] == WANT["conflict"]


def test_producer_repair_resumes_without_reapplying_or_losing_the_cut(engine):
    trace = frames(engine, *WARM, *REPAIR, REREAD_X, apply(X, 3), apply(X, 4), CUT)
    assert [f["result"] for f in trace[len(WARM):-4]] == WANT["repair_results"]
    for pos in (1, 3, 5):
        assert trace[len(WARM) + pos]["observation"] is None
    repaired = trace[-5]["observation"]
    assert repaired == trace[-4]["observation"]
    assert repaired["positions"] == WANT["read_after_repair"]
    assert (repaired["received"], repaired["applied"]) == (5, 3)
    assert trace[-1]["observation"]["selected"][0] == WANT["repaired_x"]
    # A stale writer cannot introduce a gap, and a genuine loss is permanent.
    assert frames(engine, *WARM, GAP | {"writer": 2}, CUT)[-1]["result"] == "frozen"
    for change, reason in [
        (dict(kind="transfer", member=X, writer=1), "wrong_session"),
        (failed(), "renew"),
    ]:
        assert frames(engine, *WARM, GAP, change, CUT)[-1]["result"] == WANT[reason]
    with pytest.raises(Failure, match="invalid_checkpoint"):
        frames(engine, *WARM, GAP, RESTORE | {"tail": [2, 99]})
    changed = X2 | {"ticks": 8}
    assert frames(engine, *WARM, changed, RESTORE, CUT)[-1]["result"] == WANT["conflict"]


def test_loss_of_eligibility_between_cuts_cannot_restore_old_vector(engine):
    for events, reason in [
        ([QUEUED | {"writer": 2}], "wrong_session"),
        ([dict(kind="transfer", member=X, writer=1)], "wrong_session"),
        ([failed(), EXPAND], "renew"),
        ([EXPAND | {"revision": 3, "allowed": [X]}], "renew"),
    ]:
        final = frames(engine, *WARM, *events, CUT)[-1]
        assert final == {"result": WANT[reason], "observation": None}
    for event, denial in [
        (QUEUED | {"clock": "utc_ms"}, WANT["wrong_clock"]),
        (QUEUED | {"policy": 5}, WANT["wrong_policy"]),
        (QUEUED | {"at": 19}, WANT["wrong_clock"]),
        (QUEUED | {"time": 21}, "noncausal_input"),
        (CORRECTION | {"corrects": 2}, "invalid_correction"),
    ]:
        with pytest.raises(Failure, match=denial):
            frames(engine, *WARM, event)


@pytest.mark.parametrize("mode", ["pseudo-distributed", "distributed"])
def test_recorded_owner_replays_queued_receipts_and_application_order(tmp_path, kernel_path, mode):
    from qmtl_runtime.deployment import Deployment

    with Deployment(tmp_path, kernel_path, mode=mode, diagnostics=True) as owner:
        def request(**body):
            return owner.operate("dag", dict(op="subscription", run="multi", **body))

        def append(i, event):
            return request(request=f"event{i}", event=event, **({"plan": PLAN} if i == 0 else {}))

        for i, event in enumerate(BOTH):
            result = append(i, event)
            if event == CUT:
                assert result["frame"]["observation"]["selected"] == WANT["selected"]
            if event in (QUEUED, CORRECTION):
                # Reopen with an applied prefix and one or more receipts still waiting.
                owner.stop("dag", crash=True)
                owner.start("dag")
                assert request() == result | {"cache": "replay"}
                assert append(i, event) == result | {"cache": "replay"}
        assert result["frame"]["observation"]["selected"] == WANT["corrected"]
        assert request(evict=True) == result | {"cache": "replay"}
        # Durable overlap and a producer gap must survive a second owner.
        assert append(len(BOTH), DURABLE)["frame"]["result"] == "published"
        repair = [GAP, RESTORE, X3, X4, REREAD_X, apply(X, 4), CUT | {"trigger": "repaired"}]
        for i, event in enumerate(repair, len(BOTH) + 1):
            updated = append(i, event)
            if event in (GAP, REREAD_X):
                owner.stop("dag", crash=True)
                owner.start("dag")
                assert request() == updated | {"cache": "replay"}
        recovered = updated["frame"]["observation"]
        assert recovered["selected"][1] == WANT["durable_y"]
        assert recovered["selected"][0] == ["X", 3, 4, 12, 9, 20, 20, 6, None]
        assert recovered["applied"] == 6
        offset = len(BOTH) + 1 + len(repair)
        lost = failed()
        held = append(offset, lost)
        assert view(held["frame"])["state"] == WANT["failed"]
        owner.stop("dag", crash=True)
        owner.start("dag")
        assert append(0, FIRST) == held | {"cache": "replay"}
        invalid = append(offset + 1, CUT | {"trigger": "new"})
        assert invalid["frame"] == {"result": WANT["renew"], "observation": None}


def test_damaged_receipt_or_application_never_serves_a_vector(tmp_path, engine):
    from contextlib import closing
    import sqlite3
    from qmtl_runtime.subscriptions import Subscriptions

    with closing(sqlite3.connect(tmp_path / "journal.sqlite")) as db:
        db.row_factory = sqlite3.Row
        service = Subscriptions(db, engine)
        key = {"op": "subscription", "run": "multi"}
        for i, event in enumerate(BOTH):
            service.handle(dict(key, request=f"r{i}", event=event, plan=PLAN))
        assert service.handle(key)["frame"]["observation"]["selected"] == WANT["corrected"]
        for field in ("event", "result"):
            db.execute(f"update subscription_log set {field}=? where pos=2", (b"{}",))
            with pytest.raises(Failure, match="invalid_checkpoint"):
                service.handle(dict(key, evict=True))
            db.rollback()
            assert service.handle(key)["frame"]["observation"]["applied"] == 5


def test_conflict_with_durable_history_in_both_orders_and_no_false_gap(engine):
    different = publication("X", 3, 3, 11, 99)
    for pair in ([QUEUED, different], [different, QUEUED]):
        assert frames(engine, *WARM, *pair, CUT)[-1] == {"result": WANT["conflict"], "observation": None}
    ordered = frames(engine, *WARM, QUEUED, QUEUED | {"n": 4}, apply(X, 4))[-1]
    assert ordered["result"] == "pending_input" and not ordered["observation"]["gaps"]


def test_repeated_request_checks_journal_then_reuses_only_the_current_head(engine):
    import sqlite3
    from contextlib import closing
    from qmtl_runtime.subscriptions import Subscriptions

    calls = []

    def counted(op, **body):
        reply = engine.exchange(op, **body)
        calls.append(reply.request_bytes + 1 + reply.response_bytes)
        return reply.value

    with closing(sqlite3.connect(":memory:")) as db:
        db.row_factory = sqlite3.Row
        key = {"op": "subscription", "run": "recorded"}
        owner = Subscriptions(db, counted)
        for i, event in enumerate(BOTH):
            row = owner.handle(dict(key, request=f"r{i}", event=event, plan=PLAN))
        retry = dict(key, request="r0", event=FIRST, plan=PLAN)
        latest = row | {"cache": "replay"}
        calls.clear()
        assert owner.handle(retry) == latest
        assert not calls
        cold = Subscriptions(db, counted)
        assert cold.handle(retry) == latest
        assert len(calls) == 1 and calls[0] > 0
        print(f"cold retry: {calls[0]} bytes, current head: 0")
        hidden = owner.handle(dict(key, request="close", event=failed()))
        calls.clear()
        assert cold.handle(retry) == hidden | {"cache": "replay"}
        assert len(calls) == 1
        with pytest.raises(Failure, match="request_conflict"):
            cold.handle(retry | {"event": EXPAND})
        db.execute("update subscription_log set result=? where pos=2", (b"{}",))
        with pytest.raises(Failure, match="invalid_checkpoint"):
            cold.handle(retry)
