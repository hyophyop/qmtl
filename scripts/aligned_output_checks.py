"""One authored strategy across installed readers, placements, review and DAG restart."""

from copy import deepcopy

from .trace_comparison_checks import readers
from .aligned_output_cases import DATA, WANT, invalid, tape, verify
from .event_checks import clients, store
from .feature_sites_checks import limited_peer
from .sdk_conformance import Installed, control, emit, external


def check_offline(install, folder, sdk, path):
    feature, location, _ = WANT["feature"]
    for cmd in sdk:
        assert install.invoke([*cmd, "-", "aligned_outputs", "-", "-", "-"]) == DATA["declaration"]
        explain = install.invoke([*cmd, "-", "explain", path, "-", "-"])
        assert explain["required_features"] == [["strategy@3", "/ir"], [feature, location]]
        moved = install.invoke([*cmd, "-", "markets", path, "Y", "X"])["changed"]
        assert [p[0] for p in moved["ports"]] == ["X.bid", "Y.bid", "Y.inventory", "Y.minute"]
        assert moved["decision"]["outputs"][0][2][1:] == [["read", "X.bid"], ["read", "Y.bid"]]
        swapped = store(folder, "swapped", moved)
        assert install.invoke([*cmd, "-", "markets", swapped, "X", "Y"])["changed"] == DATA["declaration"]
    for case, code, port in WANT["invalid"]:
        bad = store(folder, case, invalid(case))
        for cmd in sdk:
            assert install.invoke([*cmd, "-", "read", bad, "-", "-"]) == dict(error=code, port=port)
    with limited_peer(folder / "peer", {feature}) as (profile, _):
        for cmd in sdk:
            for mode in ("check", "check_async"):
                reply = install.invoke([*cmd, profile, mode, path, "-", "unsupported"])
                assert reply == dict(
                    error="unsupported_capability", stage="strategy", port=feature, consumer=location
                ), reply


def verify_operation(reply, expected_call):
    bindings = reply["receipt"]["plan"]["operations"]
    assert len(bindings) == expected_call["bindings"]
    assert bindings[0]["semantic"] == DATA["output_operation"]
    calls = []
    for index, row in enumerate(reply["progress"]["rows"], 1):
        for call in row.get("calls", []):
            assert call["operation"] == DATA["output_operation"]
            delta, = call["arguments"]
            calls.append([index, delta, call["result"]])
            assert row["outputs"]["basis"] == ["emit", ["ticks", call["result"]]]
    assert calls == expected_call["calls"]


def aligned_output_checks(install: Installed):
    sdk = clients(install)
    folder = install.root / "aligned"
    folder.mkdir()
    path = store(folder, "declaration", DATA["declaration"])
    recording = store(folder, "recording", tape())
    ready = store(folder, "ready", tape(ready=True))
    check_offline(install, folder, sdk, path)
    registered = deepcopy(DATA["declaration"])
    basis = registered["decision"]["outputs"][0]
    basis[2] = ["op", DATA["output_operation"], basis[2]]
    with_call = store(folder, "registered", registered)
    cuts = []
    with external(install, "aligned_outputs") as (profile, service):
        def run(cmd, action, key, data=recording, source=path):
            reply = install.invoke([*cmd, profile, action, source, data, key])
            assert "error" not in reply, (action, reply)
            return reply

        a, b = sdk
        worker = run(a, "evaluate", "worker")
        local = run(b, "evaluate_local", "local")
        rows = worker["progress"]["rows"]
        verify(rows)
        for result in (worker, local):
            assert result["progress"]["rows"] == rows and not result["progress"]["orders"]
            for field in ("first_valid", "preparation", "first_input_hold", "first_command_hold"):
                assert result["summary"][field] == WANT[field]
        expected_call = WANT["output_operation"]
        for command, key in ((a, "call_py"), (b, "call_rs")):
            required = install.invoke([*command, "-", "explain", with_call, "-", "-"])
            assert dict(required["required_features"])["operations@1"] == expected_call["site"]
            reply = run(command, "evaluate", key, source=with_call)
            verify_operation(reply, expected_call)
        changed = deepcopy(DATA["declaration"])
        changed["decision"]["outputs"][0][2] = DATA["reverse"]
        other = store(folder, "reverse", changed)
        run(b, "evaluate", "reverse", source=other)
        expected = WANT["compare"]
        for cmd in readers(install):
            for mode in ("sync", "async"):
                report = install.invoke([*cmd, mode, profile, "worker", "reverse"])
                first = report["first"]
                assert first["private"] is None and first["command"] is None
                assert first["decision"]["row"] == expected["row"]
                for side in ("left", "right"):
                    assert first["decision"][side]["outputs"]["basis"] == expected[side]
        for i, (writer, reader) in enumerate(((a, b), (b, a))):
            key = f"sim{i}"
            stop, n = (("first_judgment", 1), ("first_record", 3))[i]
            control(service, "hold_stage", service="dag", stage=stop)
            first = run(writer, "simulate", key)
            assert first["progress"]["rows"] == rows[:n] and not first["progress"]["complete"]
            control(service, "crash", service="dag")
            control(service, "start", service="dag")
            final = run(reader, "recover", key)
            assert final["receipt"] == first["receipt"] and final == run(writer, "recover", key)
            result = final["progress"]
            assert result["complete"] and not result["trading"]
            assert result["rows"] == rows and result["orders"] == worker["progress"]["hypothetical"]
            cuts.append(n)
        for key, cmd, data in (("review", b, recording), ("aligned_review", a, ready)):
            result = run(cmd, "review", key, data)["progress"]
            assert result["state"] == WANT[key] and not result["allowed"]
            assert not result["orders"] and not result["account"]["members"]
            if key == "review":
                assert result["rows"] == rows
    emit(
        stage="aligned_outputs", cuts=cuts, rows=len(rows), first=expected["row"],
        review=[WANT["review"], WANT["aligned_review"]], trade=False,
    )
