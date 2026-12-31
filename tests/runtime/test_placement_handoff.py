"""Recorded resource windows, consumer evidence and single-writer handoff."""

from copy import deepcopy
from itertools import islice, product

import pytest

from qmtl_runtime.transport import Failure, encode
from scripts.dispatch_cases import case

DATA, WANT = case("placement_handoff")
PLAN, NEXT, GEN = (DATA[name] for name in ("plan", "next", "new_generation"))
A, B = PLAN["consumers"]
STAMP = dict(at=DATA["at"], versions=PLAN["versions"])


def review():
    late, reader, position, delay = DATA["late"]
    trials = []
    for layout, windows, setup in DATA["paths"]:
        readers = []
        for client in PLAN["consumers"]:
            evidence = deepcopy(DATA["consumer"])
            evidence[0] = client["name"]
            if layout == late and evidence[0] == reader:
                for sample in evidence[1]:
                    if sample[0] == position:
                        sample[1] = delay
            readers.append(evidence)
        trials.append(DATA["trial"] | dict(layout=layout, windows=deepcopy(windows), setup=setup, readers=readers))
    return STAMP | dict(kind="review", id="proposal", trials=trials)


def warm(client):
    return STAMP | dict(kind="warm", id="proposal", consumer=client["name"], generation=GEN, row=client["row"])


def deliver(generation, row=NEXT):
    return STAMP | dict(kind="deliver", consumer=B["name"], generation=generation, row=row)


COMMIT = STAMP | dict(kind="commit", id="proposal")
HANDOFF = [review(), warm(A), COMMIT, warm(B), COMMIT]
GAP = deliver(GEN, [NEXT[0] + 1, *NEXT[1:]])
STEPS = HANDOFF + [deliver(B["generation"]), GAP, deliver(GEN), deliver(GEN)]


def run(engine, *events, plan=PLAN):
    return engine("placementHandoff", plan=plan, events=events)["frames"]


def test_late_consumer_eliminates_the_cheapest_candidate_before_pricing(engine):
    frames = run(engine, *STEPS)
    first = frames[0]["review"]
    for field in ("preview", "prices", "rejected"):
        assert first[field] == WANT[field]
    assert [e["result"] for e in frames] == WANT["outcomes"]
    assert all(e["current"] == "LL" and e["positions"] == WANT["previous"] for e in frames[:4])
    assert all(e["current"] == "II" and e["positions"] == WANT["new"] for e in frames[4:7])
    assert frames[-1]["positions"] == frames[-2]["positions"] == WANT["after"]
    assert all(e["publishing"] for e in frames)


@pytest.mark.parametrize(
    "reason,edit",
    [
        ("required_input", lambda r: r[1].pop()),
        ("required_input", lambda r: r[1].append(r[1][0])),
        ("required_input", lambda r: r[1].reverse()),
        ("stale_input", lambda r: r[1][1].__setitem__(2, 9)),
        ("queue_wait", lambda r: r[1][1].__setitem__(3, 4)),
        ("invalid_evidence", lambda r: r[1][1].__setitem__(3, 20)),
        ("backlog", lambda r: r.__setitem__(2, 1)),
        ("recovery", lambda r: r.__setitem__(3, 7)),
    ],
)
def test_consumer_limits_are_never_pooled(engine, reason, edit):
    event = review()
    edit(event["trials"][1]["readers"][1])
    frame, = run(engine, event)
    result = frame["review"]
    assert ["II", "B", reason] in result["rejected"]
    assert result["prices"] == {"LL": WANT["prices"]["LL"]}
    assert result["preview"] == {"kind": "keep", "layout": "LL"}


@pytest.mark.parametrize(
    "field,value,reason",
    [("input", "later", "unmatched"), ("load", "idle", "unmatched"),
     ("expires", DATA["at"], "expired"), ("layout", "IR", "outside_approval"),
     ("readers", [], "coverage")],
)
def test_missing_or_incomparable_trials_cannot_authorize_delivery(engine, field, value, reason):
    event = review()
    event["trials"] = [event["trials"][1] | {field: value}]
    frame, block = run(engine, event, deliver(3))
    assert frame["review"]["rejected"] == [[event["trials"][0]["layout"], "", reason]]
    assert frame["result"] == "held" and not frame["publishing"]
    assert block["result"] == "unqualified" and block["positions"] == WANT["previous"]


def test_publication_is_not_permission_to_recompute_or_substitute_history(engine):
    read = PLAN | {"consumers": [A, B | {"rights": "read"}]}
    frame, wait = run(engine, review(), deliver(3), plan=read)
    assert ["LL", "B", "recompute_forbidden"] in frame["review"]["rejected"]
    assert frame["pending"] == ["proposal", "II"] and wait["result"] == "unqualified"
    assert run(engine, *HANDOFF, plan=read)[-1]["publishing"]
    local = PLAN | {"consumers": [A, B | {"rights": "source_compute"}]}
    frame, = run(engine, review(), plan=local)
    assert ["II", "B", WANT["denied"]] in frame["review"]["rejected"]
    assert frame["result"] == "kept"
    other = deepcopy(B)
    other["row"][1].reverse()
    stale, = run(engine, review(), plan=PLAN | {"consumers": [A, other]})
    assert ["II", "B", "different_lineage"] in stale["review"]["rejected"]
    assert stale["result"] == "kept"
    revoked = PLAN | {"producer": ["publisher", "read"], "consumers": [A, B | {"rights": "none"}]}
    frame, = run(engine, review(), plan=revoked)
    assert frame["result"] == "held"
    assert ["II", "A", "recompute_forbidden"] in frame["review"]["rejected"]


EVIDENCE, LIMITS = case("operator_evidence")


def placement_review():
    control = EVIDENCE["placement"]
    names = control["consumers"]
    sites = product(control["sites"], repeat=len(names))
    layouts = ["".join(path) for path in islice(sites, control["count"])]
    clients = [A | {"name": name} for name in names]
    readers = [[name, *DATA["consumer"][1:]] for name in names]
    plan = PLAN | dict(consumers=clients, approved=layouts, current=layouts[0])
    sample = review()["trials"][0]
    event = review() | {"trials": [sample | dict(layout=layout, readers=readers) for layout in layouts]}
    changed = deepcopy(readers)
    changed[names.index(control["changed_reader"])][2] = control["backlog"]
    last = event["trials"][-1] | dict(readers=changed)
    other = event | dict(id="second", trials=[*event["trials"][:-1], last])
    return plan, event, other


def test_many_placements_share_reader_eligibility_and_recheck_each_window(engine):
    plan, event, other = placement_review()
    first, second = run(engine, event, other, plan=plan)
    expected = LIMITS["placement"]
    assert len(first["review"]["qualified"]) == expected["qualified"]
    assert second["review"]["rejected"] == [[plan["approved"][-1], "C", expected["reason"]]]
    assert len(second["review"]["qualified"]) == expected["remaining"]


@pytest.mark.parametrize("mode", EVIDENCE["modes"])
def test_review_evidence_survives_operator_restart_and_rechecks_one_reader(tmp_path, kernel_path, mode):
    from qmtl_runtime.deployment import Deployment

    plan, first, next_event = placement_review()
    assert LIMITS["control_bytes"] < len(encode(first)) < LIMITS["message_bytes"]
    with Deployment(tmp_path, kernel_path, mode=mode, diagnostics=True) as owner:
        def ask(**args):
            return owner.operate("dag", dict(op="placement", run="evidence", **args))

        saved = ask(plan=plan, request="start", event=first)
        want = LIMITS["placement"]
        assert len(saved["frame"]["review"]["qualified"]) == want["qualified"]
        owner.stop("dag", crash=True)
        owner.start("dag")
        assert ask() == saved | {"cache": "replay"}
        result = ask(request="repeat", event=next_event)["frame"]["review"]
        assert len(result["qualified"]) == want["remaining"]
        assert result["rejected"] == [[plan["approved"][-1], "C", want["reason"]]]
        assert ask(request="repeat", event=next_event)["total"] == 2


@pytest.mark.parametrize("mode", EVIDENCE["modes"])
def test_history_limit_rejects_before_a_write_and_keeps_request_available(tmp_path, kernel_path, mode):
    from qmtl_runtime.deployment import Deployment

    plan, event, _ = placement_review()
    positions = list(range(1, EVIDENCE["placement"]["wide_positions"] + 1))
    plan = plan | dict(required=positions)
    rows = [[pos, 9, 5, 2] for pos in positions]
    readers = [[name, rows, 0, 6] for name in EVIDENCE["placement"]["consumers"]]
    trials = [trial | dict(readers=readers) for trial in event["trials"]]
    initial = event | dict(trials=trials)
    other = initial | dict(id="second")
    # Each review fits the transport. The combined kernel replay does not.
    assert LIMITS["message_bytes"] // 2 < len(encode(initial)) < LIMITS["message_bytes"]
    with Deployment(tmp_path, kernel_path, mode=mode, diagnostics=True) as owner:
        def ask(**args):
            return owner.operate("dag", dict(op="placement", run="limit", **args))

        original = ask(plan=plan, request="first", event=initial)
        for oversized in (other, other | {"trials": trials * 2}):
            with pytest.raises(Failure, match=LIMITS["overflow"]):
                ask(request="other", event=oversized)
        recovered = ask(evict=True)
        assert recovered["total"] == LIMITS["committed_after_overflow"]
        assert recovered["frame"] == original["frame"]
        retry = ask(request="other", event=other | {"trials": trials[:1]})
        assert retry["total"] == LIMITS["after_retry"]
        assert retry["frame"]["review"]["qualified"] == [plan["current"]]


def test_large_invalid_control_or_subscription_never_uses_the_evidence_allowance(engine):
    import sqlite3
    from contextlib import closing
    from qmtl_runtime.subscriptions import Recordings

    with closing(sqlite3.connect(":memory:")) as db:
        db.row_factory = sqlite3.Row
        journal = Recordings(db, engine)
        for op, kind in (("subscription", "plan"), ("placement", "deliver"), ("allocation", "approve"),
                         ("allocation", "apply"), ("placement", ["review"])):
            event = {"kind": kind, "id": "x" * LIMITS["control_bytes"]}
            with pytest.raises(Failure, match=LIMITS["overflow"]):
                journal.handle(dict(op=op, run="x", event=event, request="r"))
        assert not db.execute("select * from subscription_runs").fetchall()


def test_rates_and_matched_windows_are_required_for_profitable_switches(engine):
    for override in (dict(rates=None), dict(h=None), dict(age=1), dict(k=4), dict(margin=130)):
        frame, = run(engine, review(), plan=PLAN | override)
        assert frame["result"] == "kept"
    event = review()
    event["trials"][1]["expires"] = DATA["at"] + 4
    frame, = run(engine, event)
    assert frame["review"]["horizon"] == 4 and frame["result"] == "kept"
    missing = PLAN | {"rates": None, "current": None}
    event = review()
    frame, = run(engine, event, plan=missing)
    assert frame["pending"] == ["proposal", "LL"] and not frame["publishing"]
    assert all(xs == [] for xs in frame["review"]["prices"].values())
    event["trials"][0]["readers"][0][2] = 2
    alternative, = run(engine, event, plan=missing)
    assert alternative["pending"] == ["proposal", "II"]
    committed = run(engine, event, warm(A), warm(B), COMMIT | {"at": 27}, plan=missing)[-1]
    assert committed["result"] == "committed" and committed["review"] is None


@pytest.mark.parametrize("kind", ["order", "digest", "readiness", "reason", "value", "ordinal"])
def test_compare_the_full_decision_and_discard_a_divergence(engine, kind):
    event = deepcopy(warm(A if kind == "value" else B))
    row = event["row"]
    if kind == "order":
        row[1].reverse()
    elif kind == "digest":
        row[1][0][-1] = "samePositionOtherContent"
    elif kind == "value":
        row[3] += 1
    elif kind == "readiness":
        row[2:] = ["ready", 4]
    elif kind == "reason":
        row[3] = "closed"
    else:
        row[0] += 1
    _, mismatch, refused = run(engine, review(), event, COMMIT)
    assert mismatch["result"] == WANT["wrong"] and mismatch["pending"] is None
    assert refused["result"] == "not_prepared" and refused["publishing"]
    assert refused["positions"] == WANT["previous"]


def test_residence_starts_at_the_first_event(engine):
    initial = PLAN | {"age": DATA["resident"]["age"]}
    again = review() | {"at": DATA["resident"]["again"], "id": "later"}
    history = run(engine, review(), again, plan=initial)
    assert [f["result"] for f in history] == WANT["resident"]
    assert history[-1]["review"]["preview"] == WANT["preview"]


def test_commit_prices_only_unspent_windows_and_preserves_the_current_writer(engine):
    for now, expected in zip(DATA["commit_windows"], WANT["commit_windows"], strict=True):
        delayed = COMMIT | {"at": now}
        final = run(engine, *HANDOFF[:-1], delayed)[-1]
        audit = final["review"]
        assert [final["result"], final["current"], audit["horizon"], audit["preview"].get("gain")] == expected
        assert final["pending"] is None and final["publishing"]
        changed = final["result"] == "committed"
        assert final["positions"] == WANT["new" if changed else "previous"]
        assert run(engine, *HANDOFF[:-1], delayed, delayed)[-1]["result"] == "not_prepared"
    assert run(engine, *HANDOFF)[-1]["review"] is None
    # Queueing at an earlier warm-up step cannot reset the forecast either.
    later = [event | {"at": 16} for event in HANDOFF[1:]]
    assert run(engine, review(), *later)[-1]["result"] == "review_required"
    assert run(engine, *HANDOFF[:-1], COMMIT | {"at": 11}, plan=PLAN | {"h": 5})[-1]["current"] == "LL"


def test_initial_residence_depends_only_on_elapsed_windows(engine):
    for start, age, gap in product((0, 1, 10, 12), (0, 1, 2, 3, 5), range(5)):
        first = review() | {"at": start}
        later = review() | {"at": start + gap, "id": "later"}
        frames = run(engine, first, later, plan=PLAN | {"age": age})
        assert [frame["result"] for frame in frames] == [
            "prepared" if lived >= 2 else "kept" for lived in (age, age + gap)
        ]


def test_commit_depends_on_remaining_savings_regardless_of_when_warming_pauses(engine):
    horizons = (5, 6, 8, 9, 10, 11, 15, 18, 19, 22, 40)
    for h, delay, pause in product(horizons, range(21), range(len(HANDOFF) - 1)):
        now = DATA["at"] + delay
        steps = [e if i <= pause else e | {"at": now} for i, e in enumerate(HANDOFF)]
        # The shared evidence covers 18 windows. The independent worst saving
        # is 18 per window against a setup cost and margin of 80.
        remaining = max(0, min(h, 18) - delay)
        switch = remaining * 18 > 80
        owner, other = (GEN, B["generation"]) if switch else (B["generation"], GEN)
        probes = [deliver(gen) | {"at": now} for gen in (other, owner)] if delay < 18 else []
        frames = run(engine, *steps, *probes, plan=PLAN | {"h": h})
        decision = frames[len(steps) - 1]
        assert decision["positions"] == WANT["new" if switch else "previous"]
        assert decision["pending"] is None and decision["publishing"] == (delay < 18)
        if probes:
            assert decision["result"] == ("committed" if switch else "review_required")
            if delay:
                assert decision["review"]["horizon"] == remaining
            assert [f["result"] for f in frames[-2:]] == ["ownership_lost", "applied"]
            assert frames[-1]["positions"][-1] == [B["name"], owner, NEXT[0]]


def test_a_different_winner_does_not_inherit_a_warmed_generation(engine):
    initial = review()
    layout, windows, setup = DATA["alternative"]
    initial["trials"].append(initial["trials"][0] | dict(layout=layout, windows=windows, setup=setup))
    trace = run(engine, initial, *HANDOFF[1:-1], COMMIT | {"at": 15})
    assert trace[0]["review"]["preview"] == WANT["preview"]
    assert trace[-1]["review"]["preview"] == WANT["alternative"]
    assert trace[-1]["result"] == "review_required" and trace[-1]["pending"] is None
    assert trace[-1]["current"] == "LL" and trace[-1]["positions"] == WANT["previous"]


def test_advancing_before_commit_invalidates_warmup_and_suspends_on_conflict(engine):
    frames = run(engine, review(), warm(B), warm(A), deliver(3), COMMIT, warm(B) | {"row": NEXT},
                 COMMIT, deliver(4), deliver(4, NEXT[:2] + ["ready", 1]))
    assert frames[4]["result"] == "warming"
    assert frames[-3]["positions"] == WANT["after"]
    assert frames[-2]["result"] == "duplicate"
    assert frames[-1]["result"] == "conflict" and not frames[-1]["publishing"]


def test_reused_position_cannot_rewrite_an_immutable_source_after_handoff(engine):
    conflict = deliver(GEN, DATA["conflict"])
    for key, value in ((0, "unapproved"), (1, 3)):
        altered = deepcopy(deliver(GEN))
        altered["row"][1][1][key] = value
        held = run(engine, *HANDOFF, altered)[-1]
        assert held["result"] == WANT["changed"] and not held["publishing"]
    frames = run(engine, *HANDOFF, conflict, deliver(GEN), review() | {"id": "again"})
    assert frames[-3]["result"] == WANT["conflict"]
    assert all(f["positions"] == WANT["new"] and not f["publishing"] for f in frames[-3:])
    # The previous cursor no longer names X41. A later reference still has to match.
    earlier = deepcopy(deliver(GEN, B["row"]))
    earlier["row"][0] = 43
    earlier["row"][1][0][-1] = "rewritten"
    assert run(engine, *HANDOFF, deliver(GEN), earlier)[-1]["result"] == WANT["conflict"]
    bad = deepcopy(deliver(GEN))
    bad["row"][1][0][-1] = "different"
    frames = run(engine, *HANDOFF, deliver(GEN), bad | {"consumer": "A"})
    assert frames[-1]["result"] == WANT["conflict"] and frames[-1]["positions"] == WANT["after"]


def test_change_just_one_consumer_and_return_on_another_generation(engine):
    event = review()
    event["trials"][1]["layout"] = "LI"
    back = deepcopy(event)
    back.update(id="rollback", at=12)
    back["trials"][1]["windows"], back["trials"][0]["windows"] = (
        back["trials"][0]["windows"], back["trials"][1]["windows"]
    )
    early = run(engine, event, warm(B), COMMIT, back | {"at": 11})
    assert early[-1]["result"] == "kept" and early[-1]["current"] == "LI"
    frames = run(engine, event, warm(B), COMMIT, back, warm(B) | dict(id="rollback", at=12, generation=5),
                 COMMIT | dict(id="rollback", at=12), deliver(3) | dict(at=12), deliver(5) | dict(at=12))
    assert frames[2]["positions"] == [["A", 3, 41], ["B", 4, 41]]
    assert frames[5]["positions"] == [["A", 3, 41], ["B", 5, 41]]
    assert frames[5]["current"] == "LL" and frames[6]["result"] == "ownership_lost"
    assert frames[7]["result"] == "applied"


def test_approval_is_never_extended_by_a_switch(engine):
    for index in range(len(PLAN["versions"])):
        versions = PLAN["versions"].copy()
        versions[index] += 1
        frames = run(engine, *HANDOFF[:-1], COMMIT | {"versions": versions}, review() | {"id": "again"})
        assert all(f["result"] == WANT["changed"] and not f["publishing"] for f in frames[-2:])
    for expiry in (DATA["trial"]["expires"], PLAN["until"]):
        frame = run(engine, *HANDOFF[:-1], COMMIT | {"at": expiry})[-1]
        assert frame["result"] == WANT["expired"] and not frame["publishing"]


def test_invalid_decisions_and_repeated_plan_ids_fail_closed(engine):
    duplicate = review()
    duplicate["trials"] *= 2
    for events in [[review(), review()], [duplicate], [warm(A) | {"generation": 0}],
                   [deliver(GEN, NEXT[:2] + ["none", 0])],
                   [deliver(GEN, NEXT[:1] + [NEXT[1] * 2] + NEXT[2:])],
                   [review(), COMMIT | {"at": DATA["at"] - 1}]]:
        with pytest.raises(Failure):
            run(engine, *events)


@pytest.mark.parametrize("mode", ["pseudo-distributed", "distributed"])
def test_admin_journal_survives_warmup_restart_and_retains_revocation(tmp_path, kernel_path, mode):
    from qmtl_runtime.deployment import Deployment

    with Deployment(tmp_path, kernel_path, mode=mode, diagnostics=True) as owner:
        def record(op="placement", **kwargs):
            return owner.operate("dag", dict(op=op, run="move", **kwargs))

        def append(i, event):
            return record(request=f"r{i}", event=event, **({"plan": PLAN} if i == 0 else {}))

        for i, event in enumerate(STEPS):
            saved = append(i, event)
            assert saved["frame"]["result"] == WANT["outcomes"][i]
            if event == warm(B):
                owner.stop("dag", crash=True)
                owner.start("dag")
                assert record() == saved | {"cache": "replay"}
        assert saved["frame"]["positions"] == WANT["after"]
        with pytest.raises(Failure, match="not_found"):
            record(op="subscription")
        with pytest.raises(Failure):
            owner.client().call({"op": "placement", "run": "move"})
        revoked = append(len(STEPS), deliver(GEN) | {"versions": [2, 3, 4, 6, 6]})
        assert not revoked["frame"]["publishing"]
        assert record(evict=True) == append(0, STEPS[0]) == revoked | {"cache": "replay"}
        with pytest.raises(Failure, match="request_conflict"):
            append(0, COMMIT)
