"""Current access, aligned decisions and bounded responses from the public SDK."""

from copy import deepcopy
from types import SimpleNamespace

import pytest
from qmtl import Failure, Quotes, Recording, Session, read_strategy, simulate, worker
from qmtl_runtime.comparison_reply import check
from qmtl_runtime.gateway import Gateway
from qmtl_runtime.paper import Paper
from qmtl_runtime.trace_comparison import Observation, compare
from qmtl_runtime.transport import encode

from scripts import bar_age_cases, reaction_cases, state_edit_cases
from scripts.trace_comparison_cases import DATA, WANT, summary, verify

MAKER = Quotes("X", 5, 12, 2, 1)


def planned(source, name):
    if source == "day1":
        program = {
            "template": MAKER,
            "gap": MAKER,
            "short": MAKER.window(30),
            "short_simulation": MAKER.window(30),
            "expanded": MAKER.expand(),
        }[name]
        data = "gap" if name == "gap" else "day1"
    else:
        if source == "edits":
            raw = state_edit_cases.declaration(name.removesuffix("_simulation"))
            data = state_edit_cases.tape()
        elif source == "late":
            raw = reaction_cases.declaration()
            if name == "delayed":
                raw["decision"]["ttl_ms"] = DATA["late_ttl_ms"]
            data = reaction_cases.late()
        else:
            raw = bar_age_cases.declaration(strict=name == "strict")
            data = bar_age_cases.tape()
        program = read_strategy(encode(raw))
        data = Recording(data)
    opts = dict(data=data, request_id=name)
    if name.endswith("_simulation"):
        opts.update(action=simulate, placement=worker)
    return program, opts


def submit(w, source, name):
    program, opts = planned(source, name)
    return w.submit(program, **opts)


@pytest.mark.parametrize("case", DATA["cases"])
def test_compare_observed_runs(world, case):
    _, w = world
    source, a, b = DATA["cases"][case]
    left, right = submit(w, source, a), submit(w, source, b)
    before = (w.requests(), left.result(), right.result())
    observed = left.compare(right)
    verify(observed, case)
    assert observed["left"]["run"] == left.run and observed["right"]["run"] == right.run
    assert left.compare(right) == observed
    assert (w.requests(), left.result(), right.result()) == before
    reverse = right.compare(left)
    for axis, diff in observed["first"].items():
        assert reverse["first"][axis] == (
            dict(diff, left=diff["right"], right=diff["left"]) if diff else None
        )


def test_partial_prefixes_end_of_recording_and_invalid_recovery(world):
    _, w = world
    left = submit(w, "edits", "original")
    right = submit(w, "edits", "edited")
    a, b = left.trace(), right.trace()
    before = Observation.read(left.receipt, a)
    for n, expected in zip(DATA["prefixes"], WANT["prefixes"], strict=True):
        stopped = Observation.read(
            right.receipt,
            dict(b, rows=b["rows"][:n], complete=False, state="propagated", stage="propagated"),
        )
        assert summary(compare(before, stopped)) == expected
    shorter = Observation.read(right.receipt, dict(b, rows=b["rows"][:8]))
    end = compare(before, shorter)
    assert end["status"] == "misaligned" and end["aligned"] == 8
    assert end["timeline"]["row"] == 9 and end["timeline"]["right"] is None
    with pytest.raises(Failure, match="recovery_required"):
        Observation.read(right.receipt, dict(b, state="recovery_required", complete=False))
    with pytest.raises(Failure, match="invalid_response"):
        Observation.read(right.receipt, dict(b, rows=[{}]))
    stopped = Observation.read(
        right.receipt,
        dict(b, rows=b["rows"][:2], complete=False, state="propagated", stage="propagated"),
    )
    assert compare(stopped, before)["aligned"] == 2
    assert compare(stopped, before)["status"] == "prefix"


def test_existing_handles_check_access_and_source_each_time(world, tmp_path):
    owner, w = world
    a = submit(w, "day1", "template")
    b = submit(w, "day1", "short")
    initial = a.compare(b)

    def allow(enabled):
        owner.operate("world", dict(op="permission", read=enabled, subject="researcher"))

    allow(False)
    with pytest.raises(Failure, match="read_revoked"):
        a.compare(b)
    allow(True)
    assert a.compare(b)["read_version"] > initial["read_version"]
    with Session.connect(tmp_path / "profile.json") as other:
        old = other.world("paper").lookup("short")
        with pytest.raises(Failure, match="wrong_scope"):
            a.compare(old)
    manifest = owner.data / "gateway" / "recordings.json"
    manifest.write_bytes(encode(dict(schema=1, entries=[])))
    manifest.chmod(0o600)
    with pytest.raises(Failure, match="read_revoked"):
        a.compare(b)
    manifest.unlink()
    assert a.compare(b)["first"] == initial["first"]


@pytest.mark.parametrize(
    ("service", "stage", "rows"),
    [("gateway", "accepted", 0), ("dag", "first_judgment", 1), ("dag", "first_record", 1)],
)
def test_comparison_does_not_advance_a_held_request(world, service, stage, rows):
    owner, w = world
    left = submit(w, "day1", "template")
    owner.operate(service, dict(op="hold_stage", stage=stage))
    right = submit(w, "day1", "short_simulation")
    owner.operate(service, dict(op="hold_stage", stage=None))
    before = right.trace()
    report = left.compare(right)
    assert report["status"] == "prefix" and report["aligned"] == len(before.get("rows", []))
    if stage == "first_record":
        assert before["orders"] and before["rows"][-1]["command"]
    assert report["aligned"] == rows
    assert right.trace() == before
    assert not right.compare(right)["left"]["complete"]
    assert right.resume().summary()["complete"]
    verify(left.compare(right), "window")


def test_preacceptance_capability_and_scope_guards(world, monkeypatch):
    _, w = world
    a = submit(w, "day1", "template")
    b = submit(w, "day1", "short_simulation")
    stopped = b.withdraw(request_id="stop")
    with pytest.raises(Failure, match="wrong_scope"):
        w._session._call(dict(op="compare", world="paper", left=a.run, right=stopped.run))

    def unexpected(*args, **kwargs):
        pytest.fail("unavailable comparison reached the gateway")

    monkeypatch.setattr(type(w._session._target.channel), "call", unexpected)
    for invalid in (None, object(), stopped):
        with pytest.raises(Failure, match="wrong_scope"):
            a.compare(invalid)
    monkeypatch.setattr(w._session, "_has_comparison", False)
    with pytest.raises(Failure, match="unsupported_capability") as error:
        a.compare(b)
    assert error.value.context == {"port": DATA["feature"]}


def test_reject_tampered_or_unrelated_replies(world):
    _, w = world
    a = submit(w, "day1", "template")
    b = submit(w, "day1", "short")
    original = a.compare(b)
    for keys, value in [
        (["project"], "other"),
        (["world"], "trade"),
        (["read_version"], False),
        (["left", "run"], b.run),
        (["right", "input"], "changed"),
        (["right", "graph"], "other"),
        (["left", "commands"], "simulated"),
        (["right", "rows"], 0),
        (["status"], "prefix"),
        (["timeline"], {}),
        (["aligned"], 5),
        (["first", "decision", "row"], False),
        (["first", "decision", "row"], 7),
        (["first", "decision", "automatic"], 1),
        (["first", "command", "right"], None),
        (["first", "command", "right"], ["id", "fill", "X"]),
        (["first", "decision", "event", "at"], [0]),
        (["first", "private"], {}),
        (["first", "fill"], {}),
        (["first", "decision", "event", "at"], [2, 1, 3]),
        (["first", "decision", "event", "type"], "fake"),
        (["first", "decision", "right", "lots"], True),
        (["first", "decision", "right", "bid"], 1.0),
        (["first", "decision", "right", "partial"], 1),
        (["first", "decision", "left", "intent"], "fill"),
        (["first", "decision", "event", "seq"], False),
        (["first", "decision", "event", "seq"], 42),
        (["first", "command", "right"], ["x", "new", "X", 9, 0]),
        (["first", "command", "right"], ["x", "new", "X"]),
        (["first", "command", "right"], ["x", "cancel", "X", True]),
    ]:
        altered = deepcopy(original)
        target = altered
        for key in keys[:-1]:
            target = target[key]
        target[keys[-1]] = value
        with pytest.raises(Failure, match="invalid_response"):
            check(altered, a.receipt, b.receipt)


def test_no_cross_version_reply_or_second_read_of_one_run():
    calls = []

    def admission(*_):
        return {"read": True, "version": 1 if not calls else 3}

    class TestGateway(Gateway):
        def __init__(self):
            self.admit = admission
            self.settings = SimpleNamespace(project="test")
            self.dag = SimpleNamespace(
                call=lambda request: Paper.compare(
                    SimpleNamespace(handle=self.observe, settings=self.settings), request
                )
            )

        def _lookup(self, subject, request):
            receipt = dict(
                world="paper",
                action="evaluate",
                plan=dict(
                    kind="evaluate",
                    input="data",
                    strategy={"ir": 3},
                    placement="worker",
                    latency="exploratory",
                    artifact="build",
                ),
            )
            return SimpleNamespace(identity=encode(receipt), artifact="build", request_id="single")

        def observe(self, request):
            assert request["operation"] == "lookup"
            calls.append(request["run"])
            return dict(state="accepted", complete=False, trading=False, stage="accepted")

    peer = TestGateway()
    body = dict(op="compare", world="paper", left="run", right="run")
    with pytest.raises(Failure, match="permission_changed"):
        peer.handle("reader", body, False)
    assert calls == ["run"]
