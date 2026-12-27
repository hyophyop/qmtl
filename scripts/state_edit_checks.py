"""Read, revise and recover the other SDK's immutable strategy declaration."""

from .event_checks import clients, store
from .sdk_conformance import Installed, control, emit, external
from .state_edit_cases import VARIANTS, WANT, declaration, tape, verify


def invalid():
    reasons = {name: (code, port) for name, code, port in WANT["invalid"]}
    for kind in ("add_twice", "wrong_update", "wrong_output", "unowned"):
        d = declaration()
        body = d["decision"]
        if kind == "add_twice":
            body["updates"].append(body["updates"][-1])
        elif kind == "wrong_update":
            body["updates"][-1][2] = ["ticks", 1]
        elif kind == "wrong_output":
            body["output"] = ["unchanged"]
        else:
            body["output"][1] = ["previous", "absent"]
        yield d, reasons[kind]


def state_edit_checks(install: Installed):
    folder = install.root / "state_edit"
    folder.mkdir()
    python, rust = clients(install)
    data = store(folder, "recording", tape())
    rejected = 0
    for i, (raw, (code, port)) in enumerate(invalid()):
        path = store(folder, f"bad{i}", raw)
        before = path.read_bytes()
        for cmd in (python, rust):
            assert install.invoke([*cmd, "-", "read", path, "-", "-"]) == dict(
                error=code, port=port
            )
            assert path.read_bytes() == before
            rejected += 1

    recoveries = []
    conflicts = 0
    for i, (writer, reader) in enumerate(((python, rust), (rust, python))):
        with external(install, f"stateedit{i}") as (profile, service):

            def run(cmd, action, source="-", key="original"):
                return install.invoke([*cmd, profile, action, source, data, key])

            src = run(writer, "bar_age")
            assert src == declaration("original")
            rule = store(folder, f"writer{i}", src)
            before = rule.read_bytes()
            baseline = run(writer, "evaluate", rule)
            verify(baseline["progress"]["rows"], "original")
            copy = run(reader, "restore", rule)
            assert copy == src
            restored = store(folder, f"copy{i}", copy)
            assert run(reader, "evaluate", restored) == baseline

            variants = {}
            for stage in VARIANTS:
                action = "state_edit" if stage == "edited" else stage
                edited = run(reader, action, rule)
                assert edited == declaration(stage)
                path = store(folder, f"{stage}{i}", edited)
                assert run(writer, "read", path) == edited
                assert run(reader, "evaluate", path)["error"] == "request_conflict"
                conflicts += 1
                result = run(writer, "evaluate", path, stage)
                assert result["receipt"]["graph"] != baseline["receipt"]["graph"]
                assert run(reader, "evaluate", path, stage) == result
                verify(result["progress"]["rows"], stage)
                variants[stage] = path, result["progress"]

            path, expected = variants["edited"]
            rows = expected["rows"]
            local = run(reader, "evaluate_local", path, "local")
            assert local["progress"]["rows"] == rows
            for stop, n in (("first_judgment", 1), ("first_record", WANT["commands"][0][0])):
                control(service, "hold_stage", service="dag", stage=stop)
                start = run(reader, "simulate", path, stop)
                prefix = start["progress"]
                assert not prefix["complete"] and prefix["rows"] == rows[:n]
                control(service, "crash", service="dag")
                control(service, "start", service="dag")
                final = run(writer, "recover", path, stop)
                assert run(reader, "recover", path, stop) == final
                assert start["receipt"] == final["receipt"]
                progress = final["progress"]
                assert progress["complete"] and not progress["trading"]
                assert progress["rows"] == rows
                assert progress["orders"] == expected["hypothetical"]
                recoveries.append([n, len(rows), len(progress["orders"])])
            assert rule.read_bytes() == before
            assert run(writer, "evaluate", rule) == baseline
    assert recoveries[:2] == recoveries[2:]
    emit(
        stage="state_edit",
        recoveries=recoveries,
        refusals=rejected,
        conflicts=conflicts,
        trade=False,
    )
