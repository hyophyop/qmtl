"""Declaration identity, expiry and causal recovery across installed SDKs."""

from .bar_age_cases import DATA, declaration, invalid, tape, verify
from .event_checks import clients, store
from .sdk_conformance import Installed, control, emit, external


def bar_age_checks(install: Installed):
    python, rust = clients(install)
    folder = install.root / "bar_age"
    folder.mkdir()
    data = store(folder, "recording", tape())
    failures = 0
    for i, (raw, (code, port)) in enumerate(invalid()):
        path = store(folder, f"bad{i}", raw)
        before = path.read_bytes()
        for cmd in (python, rust):
            assert install.invoke([*cmd, "-", "read", path, "-", "-"]) == dict(
                error=code, port=port
            )
            assert path.read_bytes() == before
            failures += 1

    recoveries = []
    for i, (writer, reader) in enumerate(((python, rust), (rust, python))):
        with external(install, f"barage{i}") as (profile, service):

            def run(cmd, action, source="-", key="request"):
                return install.invoke([*cmd, profile, action, source, data, key])

            authored = run(writer, "bar_age")
            assert authored == declaration()
            rule = store(folder, f"writer{i}", authored)
            assert run(reader, "read", rule) == authored
            baseline = run(writer, "evaluate", rule)
            assert run(reader, "evaluate", rule)["receipt"] == baseline["receipt"]
            rows = baseline["progress"]["rows"]
            verify(rows)
            local = run(reader, "evaluate_local", rule, "local")
            assert local["progress"]["rows"] == rows
            strict = run(reader, "strict")
            assert strict == declaration(strict=True)
            required = store(folder, f"strict{i}", strict)
            assert run(reader, "evaluate", required)["error"] == "request_conflict"
            verify(run(writer, "evaluate", required, "strict")["progress"]["rows"], "strict")
            edited = run(reader, "one_bar", rule)
            assert edited == declaration(count=1)
            changed = store(folder, f"reader{i}", edited)
            assert run(writer, "read", changed) == edited
            assert run(writer, "evaluate", changed)["error"] == "request_conflict"
            single = run(reader, "evaluate", changed, "single")
            assert single["receipt"]["graph"] != baseline["receipt"]["graph"]
            first, *_ = single["progress"]["rows"]
            (window,) = first["bar_windows"]
            assert (window["count"], window["max_age_ms"], window["width"]) == (
                1,
                DATA["max_age_ms"],
                7,
            )

            for stop, n in (("first_judgment", 1), ("first_record", 2)):
                control(service, "hold_stage", service="dag", stage=stop)
                start = run(reader, "simulate", rule, stop)
                partial = start["progress"]
                assert not partial["complete"] and partial["rows"] == rows[:n]
                control(service, "crash", service="dag")
                control(service, "start", service="dag")
                restored = run(writer, "recover", rule, stop)
                assert run(reader, "recover", rule, stop) == restored
                assert start["receipt"] == restored["receipt"]
                final = restored["progress"]
                assert final["complete"] and not final["trading"]
                assert (
                    final["rows"] == rows
                    and final["orders"] == baseline["progress"]["hypothetical"]
                )
                recoveries.append([n, len(rows), len(final["orders"])])
    assert recoveries[:2] == recoveries[2:]
    emit(stage="bar_age", recoveries=recoveries, refusals=failures, conflicts=4, trade=False)
