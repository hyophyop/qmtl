"""Operator recordings on the real DAG owner. No raw quote capability."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import sqlite3

import pytest

from qmtl_runtime.deployment import Deployment
from qmtl_runtime.kernel import Kernel
from qmtl_runtime.transport import Failure


CASE = json.loads(Path("contracts/fixtures/subscription.json").read_bytes())
DATA, WANT = CASE["input"], CASE["expected"]
RULES = json.loads(Path("contracts/fixtures/tag_query.json").read_bytes())["expected"]
KEY = {name: [name, v] for name, v, _, _ in DATA["catalog"]}


def test_journal_preserves_the_original_record_format_for_large_events():
    from qmtl_runtime.subscriptions import chain

    prior = sha256(b"plan").digest()
    for index, size in enumerate((7, 8192, 8193, 86829, 1163787)):
        event, result = b"0" * size, b'{"trade":false}'
        request = f"request{index}"
        expected = sha256(prior + request.encode() + b"\0" + event + b"\0" + result).digest()
        prior = chain(prior, request, event, result)
        assert prior == expected


def plan(mode="collection"):
    return dict(
        scope=DATA["scope"],
        operation=DATA["operation"],
        queries=DATA["queries"],
        catalog=[[*row, mode] for row in DATA["catalog"]],
    )


def snapshot(n):
    keys = [KEY[k] for k in DATA["visible"][n - 1]]
    return dict(kind="snapshot", scope=DATA["scope"], revision=n, visible=keys, allowed=keys)


def publish(name, n, v, writer=1):
    return dict(kind="publish", member=KEY[name], writer=writer, n=n, time=n, ticks=v)


def view(frame):
    return {k: v["value"] for k, v in frame["membership"].items()}


def names(frame, what):
    return sorted(k for k, v in frame["membership"].items() if v["state"] == what)


def notice(i, version, items):
    q = DATA["queries"][i]
    return dict(kind="notice", name=q[0], query=q, revision=version, members=[KEY[m] for m in items])


def bindings(frame):
    def rows(k):
        return [x[0] for x in frame["membership"][k]["positions"]]

    def single(k):
        return rows(k)[0] if rows(k) else frame["membership"][k]["state"]

    return dict(
        any=rows("either"), all=rows("both"), fixed_one=single("pin"), following_one=single("pick")
    )


@pytest.mark.parametrize("mode", ["pseudo-distributed", "distributed"])
def test_transition_cuts_cache_invalidation_recovery_and_revocation(tmp_path, kernel_path, mode):
    with Deployment(tmp_path, kernel_path, mode=mode, diagnostics=True) as owner:

        def op(**kwargs):
            return owner.operate("dag", dict(op="subscription", run="history", **kwargs))

        def apply(key, event):
            return op(request=key, event=event)["frame"]

        initial = op(plan=plan(), request="start", event=snapshot(1))
        assert bindings(initial["frame"]) == RULES["initial"]
        assert bindings(apply("refresh", notice(0, 1, ["X", "Y"]))) == RULES["after_refresh"]
        for i, row in enumerate(DATA["before"]):
            frame = apply(f"before{i}", publish(*row))
        assert view(frame) == WANT["first"]
        assert op()["cache"] == "hit"
        assert op(evict=True) == {"frame": frame, "total": 6, "cache": "replay"}
        during = apply("change", snapshot(2))
        assert bindings(during) == RULES["after_replace"]
        old, new = {k: (a, b) for k, a, b in during["cuts"]}["either"]
        cut = WANT["switch"]
        assert old == cut["either"] and new == cut["next"]
        assert names(during, "ready") == cut["ready"] and names(during, "warming") == sorted(
            cut["waiting"]
        )
        assert names(during, "ambiguous") == cut["ambiguous"]
        assert during["membership"]["pin"]["resolution"] == 1
        owner.stop("dag", crash=True)
        owner.start("dag")
        assert op() == {"cache": "replay", "total": 7, "frame": during}
        for i, row in enumerate(DATA["after"]):
            frame = apply(f"after{i}", publish(*row))
            if i < 2:
                assert frame["membership"]["either"]["value"] is None
        assert view(frame) == WANT["second"]
        revoked = apply("revoke", snapshot(3))
        assert names(revoked, "stopped") == WANT["stopped"]
        assert bindings(revoked)["fixed_one"] == RULES["after_revoke"]["fixed_one"]
        for i, row in enumerate(DATA["late"]):
            frame = apply(f"late{i}", publish(*row))
            if row[0] == "X":
                assert frame["applied"] == []
        assert view(frame) == WANT["last"] and frame["membership"]["pin"]["positions"] == []
        owner.stop("dag", crash=True)
        owner.start("dag")
        # Replaying a previous request cannot disclose the old result or apply twice.
        assert op(request="start", plan=plan(), event=snapshot(1)) == dict(
            total=13, cache="replay", frame=frame
        )
        with pytest.raises(Failure, match="request_conflict"):
            apply("revoke", snapshot(1))
        assert op(evict=True)["frame"] == frame
        with pytest.raises(Failure, match="unauthorized|forbidden"):
            owner.client().call({"op": "subscription", "run": "history"})
        owner.stop("dag")
        with closing(sqlite3.connect(owner.data / "dag/state.sqlite")) as db, db:
            db.execute("delete from subscription_log where run='history' and pos=7")
        owner.start("dag")
        with pytest.raises(Failure, match="invalid_checkpoint"):
            op()


def test_stale_scoped_notifications_and_missing_query_do_not_authorize(kernel_path):
    start = snapshot(1)
    both = notice(1, 1, ["X"])
    unrelated = {**both, "query": ["both", *DATA["queries"][0][1:]], "members": [KEY["X"], KEY["Y"]]}
    for damaged in [{**both, "revision": 4}, {**both, "members": []}, {**both, "query": None}]:
        steps = [
            start,
            publish("X", 1, 2),
            publish("X", 2, 4),
            unrelated,
            damaged,
            start,
            snapshot(2),
            both,
            {**snapshot(2), "allowed": []},
            snapshot(3),
        ]
        with Kernel(kernel_path) as kernel:
            frames = kernel("subscriptions", plan=plan(), events=steps)["frames"]
        assert frames[3]["result"] == "unrelated"
        assert view(frames[3])["both"] == [6]
        assert frames[4]["result"] == "refresh" and names(frames[4], "refresh") == ["both"]
        assert view(frames[4])["pin"] == [6] and view(frames[4])["both"] is None
        assert frames[5]["membership"] == frames[2]["membership"]
        assert frames[7]["result"] == "old" and frames[7]["membership"] == frames[6]["membership"]
        assert frames[8]["result"] == "conflict" and len(names(frames[8], "refresh")) == 4
        assert names(frames[9], "stopped") == ["pin"]


def test_cycles_unknown_dependencies_scope_cut_and_cardinality(kernel_path):
    with Kernel(kernel_path) as kernel:
        for deps in [([KEY["X"]], []), ([KEY["Y"]], [KEY["X"]]), ([["U", 1]], [])]:
            declaration = deepcopy(plan())
            declaration["catalog"][0][3], declaration["catalog"][1][3] = deps
            with pytest.raises(Failure, match="invalid_catalog"):
                kernel("subscriptions", plan=declaration, events=[])
        for i, value in enumerate(["other", "live", 99, "west"]):
            st = deepcopy(snapshot(1))
            st["scope"][i] = value
            with pytest.raises(Failure, match="wrong_scope"):
                kernel("subscriptions", plan=plan(), events=[st])
        for fault, why in [
            ({**snapshot(1), "visible": [KEY["X"]] * 2}, "invalid_catalog"),
            ({**snapshot(1), "allowed": [["X", 4]]}, "invalid_catalog"),
            ({**publish("X", 1, 2), "time": 101}, "noncausal_input"),
            ({**publish("X", 1, 2), "ticks": -1}, "invalid_input"),
            ({**publish("X", 1, 2), "bid": 1}, "unsupported_schema"),
            (dict(kind="restore", member=KEY["X"], writer=1, n=1, tail=[2]), "invalid_checkpoint"),
        ]:
            with pytest.raises(Failure, match=why):
                kernel("subscriptions", plan=plan(), events=[snapshot(1), fault])
        frames = kernel("subscriptions", plan=plan(), events=[{**snapshot(1), "allowed": []}])["frames"]
        assert names(frames[0], "waiting_input") == ["both", "either", "pick", "pin"]


def restore(n, tail):
    return dict(kind="restore", member=KEY["X"], writer=2, n=n, tail=tail)


def test_generation_gaps_conflicts_and_recovery(kernel_path):
    wanted = WANT["lease"]
    events = [
        snapshot(1),
        publish("X", 1, 2),
        publish("X", 2, 4),
        dict(kind="transfer", member=KEY["X"], writer=DATA["first_producer"]),
        publish("X", 3, 8),
        publish("X", 3, 8, 2),
        restore(2, [2, 4]),
        publish("X", 4, 16, 2),
        restore(2, [2, 4]),
        publish("X", 3, 8, 2),
        publish("X", 3, 8, 2),
        publish("X", 3, 9, 2),
        restore(3, wanted["tail"]),
        publish("X", 4, 16, 2),
    ]
    with Kernel(kernel_path) as kernel:
        rows = kernel("subscriptions", plan=plan(), events=events)["frames"]
        for tail in [[8, 4], [8], [4, 9]]:
            with pytest.raises(Failure, match="invalid_checkpoint"):
                kernel("subscriptions", plan=plan(), events=events[:12] + [restore(3, tail)])
    assert rows[3]["producers"][0]["writer"] == wanted["new"]
    assert [row["result"] for row in rows[4:12]] == [
        wanted["old"],
        "recovery_required",
        "restored",
        wanted["before_next"],
        "restored",
        "published",
        wanted["same"],
        wanted["different"],
    ]
    assert [i for i, row in enumerate(rows) if row["applied"]] == [1, 2, 9, 13]
    for i in [3, 4, 5, 7, 11]:
        assert view(rows[i])["pin"] is None and "pin" in names(rows[i], "recovery_required")
    assert view(rows[12])["pin"] == [12] and view(rows[13])["pin"] == [24]


def test_concurrent_submit_last_reader_and_independent_producer(tmp_path, kernel_path):
    with Deployment(tmp_path, kernel_path, mode="distributed", diagnostics=True) as owner:

        def append(request, event, **params):
            return owner.operate(
                "dag", dict(op="subscription", run="shared", request=request, event=event, **params)
            )

        declared = deepcopy(plan("demand"))
        declared["queries"] = [[k, "all", "one", "fixed", ["demo", "quote"]] for k in ("A", "B")]
        declared["catalog"][1][-1] = "collection"
        with ThreadPoolExecutor(2) as pool:
            first = list(pool.map(lambda _: append("start", snapshot(1), plan=declared), range(2)))
            assert sorted(x["cache"] for x in first) == ["append", "replay"]
            assert all(x["total"] == 1 for x in first)
            responses = list(pool.map(lambda req: append(req, publish("X", 1, 2)), ("P", "Q")))
        assert sorted(x["frame"]["result"] for x in responses) == ["duplicate", "published"]
        assert sorted(x["frame"]["applied"] for x in responses) == [[], ["A", "B"]]
        frames = append("a_stop", dict(kind="stop", name="A"))["frame"]
        assert frames["producers"][0]["readers"] == [["B", 1]]
        next_frame = append("more", publish("X", 2, 4))["frame"]
        assert view(next_frame) == {"B": [6]} and next_frame["applied"] == ["B"]
        final = append("b_stop", dict(kind="stop", name="B"))["frame"]
        x, y, _ = final["producers"]
        assert x["state"] == "Released" and x["n"] == 2 and x["writer"] == 2
        assert y["state"] == "Producing"
        assert append("late", publish("X", 3, 8))["frame"]["result"] == "ownership_lost"
        assert append("independent", publish("Y", 1, 5))["frame"]["result"] == "published"
