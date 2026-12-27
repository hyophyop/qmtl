"""Cross-language declaration edits and recovery at either side of expiry."""

from .event_checks import clients, store
from .reaction_cases import INPUT, WANT, declaration, invalid, observation, tape, verify
from .sdk_conformance import Installed, control, emit, external


def reaction_checks(install: Installed):
    python, rust = clients(install)
    folder = install.root / "reactions"
    folder.mkdir()
    data = store(folder, "recording", tape())
    for cmd in (python, rust):
        for name, code, port in WANT["invalid"]:
            path = store(folder, name, invalid(name))
            before = path.read_bytes()
            assert install.invoke([*cmd, "-", "read", path, "-", "-"]) == dict(
                error=code, port=port
            )
            assert path.read_bytes() == before

    recoveries = []
    for i, (writer, reader) in enumerate(((python, rust), (rust, python))):
        with external(install, f"expiry{i}") as (profile, service):

            def run(cmd, action, source="-", key="request"):
                return install.invoke([*cmd, profile, action, source, data, key])

            authored = run(writer, "reactions")
            assert authored == declaration()
            rule = store(folder, f"writer{i}", authored)
            assert run(reader, "read", rule) == authored
            baseline = run(writer, "evaluate", rule)
            assert run(reader, "evaluate", rule)["receipt"] == baseline["receipt"]
            verify(baseline["progress"]["rows"])
            edited = run(reader, "keep_confirmation", rule)
            expected = declaration()
            expected["decision"]["reset_on_expiry"] = ["cold"]
            assert edited == expected
            changed = store(folder, f"reader{i}", edited)
            assert run(writer, "read", changed) == expected
            check = run(writer, "evaluate", changed, "keep")
            assert check["receipt"]["graph"] != baseline["receipt"]["graph"]
            rows = check["progress"]["rows"]
            assert [observation(r) for r in rows[:6]] == WANT["rows"][:6]
            assert rows[6]["private"]["values"] == dict(armed=True, cold=True, filled=True)
            assert [r["command"] for r in rows[8:10]] == [WANT["rows"][9][-1], None]

            for stop, n in (("first_record", 2), ("first_expiry", INPUT["stop_after"])):
                control(service, "hold_stage", service="dag", stage=stop)
                start = run(reader, "simulate", rule, stop)
                partial = start["progress"]
                assert not partial["complete"] and len(partial["rows"]) == n
                control(service, "crash", service="dag")
                control(service, "start", service="dag")
                restored = run(writer, "recover", rule, stop)
                assert run(reader, "recover", rule, stop) == restored
                assert start["receipt"] == restored["receipt"]
                final = restored["progress"]
                assert final["complete"] and not final["trading"]
                assert partial["rows"] == final["rows"][:n]
                assert final["rows"] == baseline["progress"]["rows"]
                verify(final["rows"])
                assert final["orders"] == baseline["progress"]["hypothetical"]
                recoveries.append([n, len(final["rows"]), len(final["orders"])])
    assert recoveries[:2] == recoveries[2:]
    emit(stage="reactions", recoveries=recoveries, refusals=2 * len(WANT["invalid"]), trade=False)
