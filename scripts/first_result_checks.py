"""Cross-check installed sync and async readers before and after a deliberate stop."""

from .event_checks import clients, store
from .first_result_cases import recordings, verify
from .sdk_conformance import Installed, control, emit, external
from .trace_comparison_checks import readers


def first_result_checks(install: Installed):
    directory = install.root / "first_result"
    directory.mkdir()
    writers = clients(install)
    observers = readers(install)
    with external(install, "first_observation") as (profile, service):
        install.invoke([install.tools / "qmtl-observed", profile, "register"])

        def read(key, expected):
            for cmd in observers:
                for mode in ("sync", "async"):
                    report = install.invoke([*cmd, mode, profile, key])
                    assert report == expected, (key, mode, report)

        cases = list(recordings())
        for index, (name, declaration, tape) in enumerate(cases):
            rule = store(directory, name + "_rule", declaration)
            data = store(directory, name + "_tape", tape)
            response = install.invoke([*writers[index % 2], profile, "evaluate", rule, data, name])
            verify(name, response["summary"], response["progress"])
            read(name, response["summary"])

        declaration, tape = next((rule, tape) for name, rule, tape in cases if name == "expired")
        source = store(directory, "rule", declaration)
        data = store(directory, "reactions", tape)
        key = "paused"
        control(service, "hold_stage", service="dag", stage="first_record")
        before = install.invoke([*writers[0], profile, "simulate", source, data, key])
        assert not before["progress"]["complete"] and before["progress"]["next"]
        read(key, before["summary"])
        control(service, "crash", service="dag")
        control(service, "start", service="dag")
        read(key, before["summary"])
        after = install.invoke([*writers[1], profile, "recover", source, data, key])
        assert before["receipt"] == after["receipt"] and after["progress"]["complete"]
        prefix = before["progress"]["rows"]
        assert after["progress"]["rows"][: len(prefix)] == prefix
        verify("expired", after["summary"], after["progress"])
        read(key, after["summary"])
        emit(
            stage="first_result",
            cases=len(cases),
            reads=(len(cases) + 3) * len(observers) * 2,
            rows=[len(prefix), after["summary"]["rows"]],
            orders=after["summary"]["commands"],
            trade=False,
        )
