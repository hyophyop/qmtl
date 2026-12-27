"""Read immutable requests across installed SDKs, including a stopped simulation."""

import shutil

from . import bar_age_cases, reaction_cases, state_edit_cases
from .event_checks import clients, store
from .sdk_conformance import ROOT, Installed, control, emit, external
from .trace_comparison_cases import DATA, WANT, summary, verify


def readers(install: Installed):
    shutil.copy2(ROOT / "examples/python/compare_recordings.py", install.root / "compare.py")
    return ([install.tools / "python", "compare.py"], [install.tools / "qmtl-compare"])


def trace_comparison_checks(install: Installed):
    folder = install.root / "comparison"
    folder.mkdir()
    py, rs = clients(install)
    observers = readers(install)
    comparisons = 0
    with external(install, "comparison") as (profile, control_path):

        def read(a, b):
            return [
                install.invoke([*cmd, mode, profile, a, b])
                for cmd in observers
                for mode in ("sync", "async")
            ]

        def check(a, b):
            nonlocal comparisons
            reports = read(a, b)
            assert all(report == reports[0] for report in reports)
            comparisons += len(reports)
            return reports[0]

        def run(writer, key, mode, declaration, tape):
            source = store(folder, key + "-strategy", declaration)
            data = store(folder, key + "-input", tape)
            return install.invoke([*writer, profile, mode, source, data, key])

        tape = state_edit_cases.tape()
        edited = state_edit_cases.declaration()
        for i, variant in enumerate(("original", *state_edit_cases.VARIANTS)):
            run(
                (py, rs)[i % 2],
                variant,
                "evaluate_local" if i % 2 else "evaluate",
                state_edit_cases.declaration(variant),
                tape,
            )
        for case in ("state_only", "state_guard", "both"):
            _, left, right = DATA["cases"][case]
            verify(check(left, right), case)

        control(control_path, "hold_stage", service="dag", stage="first_judgment")
        start = run(rs, "edited_simulation", "simulate", edited, tape)
        assert not start["progress"]["complete"]
        for _ in range(2):
            report = check("original", "edited_simulation")
            assert summary(report) == WANT["prefixes"][1]
            assert report["right"]["rows"] == len(start["progress"]["rows"])
        control(control_path, "crash", service="dag")
        control(control_path, "start", service="dag")
        assert check("original", "edited_simulation") == report
        finish = run(py, "edited_simulation", "recover", edited, tape)
        assert start["receipt"] == finish["receipt"] and finish["progress"]["complete"]
        state_edit_cases.verify(finish["progress"]["rows"])
        verify(check("edited", "edited_simulation"), "recovered")

        for i, key in enumerate(("strict", "permitted")):
            run(
                (rs, py)[i],
                key,
                "evaluate",
                bar_age_cases.declaration(strict=not i),
                bar_age_cases.tape(),
            )
        verify(check("strict", "permitted"), "hold")

        for i, key in enumerate(("expiry", "delayed")):
            raw = reaction_cases.declaration()
            if i:
                raw["decision"]["ttl_ms"] = DATA["late_ttl_ms"]
            run((py, rs)[i], key, "evaluate", raw, reaction_cases.late())
        verify(check("expiry", "delayed"), "clock")
        verify(check("expiry", "edited"), "source")
        control(control_path, "permission", read=False)
        assert check("edited", "edited_simulation") == dict(error="read_revoked")
        control(control_path, "permission", read=True)
        verify(check("edited", "edited_simulation"), "recovered")
    emit(
        stage="trace_comparison",
        paths=4,
        comparisons=comparisons,
        paused=1,
        recovered=len(finish["progress"]["rows"]),
        trade=False,
    )
