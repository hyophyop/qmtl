"""Check the SDK author contract with clients that do not host a runtime."""

import json
import shutil
import sqlite3
from contextlib import closing
from pathlib import Path

from .composition_cases import invalid_declaration
from .event_cases import review_tape
from .event_checks import store
from .first_result_cases import check_summary
from .sdk_conformance import FIXTURES, ROOT, Installed, control, emit
from .trace_comparison_cases import verify


def effects(project):
    def counts(role, sql):
        uri = (project / role / "state.sqlite").as_uri() + "?mode=ro"
        with closing(sqlite3.connect(uri, uri=True)) as connection:
            return connection.execute(sql).fetchone()

    return counts("gateway", "select count(*) from receipts") + counts(
        "dag",
        "select (select count(*) from paper_jobs), (select count(*) from paper_frames),"
        " (select count(*) from paper_commands)",
    )


def refusals(client: Installed, tools: Path, profile: Path, probe: Path, want):
    folder = client.root
    case = json.loads((FIXTURES / "composition.json").read_bytes())
    positions = case["expected"]["invalid_at"]
    assert positions[:6] == want["invalid"][:-1]
    python = [client.tools / "python", "-I"]
    example = ROOT / "examples" / "python"
    reader = tools / "qmtl-event-rules"
    paths = [
        store(folder, f"invalid{i}", invalid_declaration(case["input"], i))
        for i in range(len(positions))
    ]
    original = [path.read_bytes() for path in paths]
    assert client.invoke([*python, probe, "reject", *paths]) == positions
    assert original == [path.read_bytes() for path in paths]
    for path, payload, (code, port) in zip(paths, original, positions, strict=True):
        error = client.invoke([reader, "-", "read", path, "-", "-"])
        assert error == {"error": code, "port": port}, (path.name, error)
        assert path.read_bytes() == payload

    # A valid declaration still needs an operation installed on the receiving world.
    operations = shutil.copy2(example / "operations.py", folder)
    assert client.invoke([*python, operations, "-", "write", folder, "-"]) == {"saved": 4}
    path = folder / "third"
    tape = store(folder, "pair", review_tape())
    clients = [[*python, shutil.copy2(example / "event_rules.py", folder)], [reader]]
    for cmd in clients:
        error = client.invoke([*cmd, profile, "evaluate", path, tape, "unbuilt"])
        assert [error["error"], error["port"]] == want["invalid"][-1]
    return len(clients) * (len(positions) + 1)


def portable_authoring(client: Installed, tools: Path, profile: Path, path: Path, project: Path):
    want = json.loads((FIXTURES / "strategy_authoring.json").read_bytes())["expected"]
    folder = client.root
    probe = shutil.copy2(ROOT / "scripts/installed_portable.py", folder)
    before = effects(project)
    count = refusals(client, tools, profile, probe, want)
    assert effects(project) == before
    assert client.invoke([tools / "qmtl-composition", "-", "write", folder, "-"]) == {"saved": 3}
    command = [client.tools / "python", "-I", probe, profile, folder]
    control(path, "hold_stage", service="gateway", stage="accepted")
    try:
        saved = client.invoke([*command, "start"])
    finally:
        control(path, "hold_stage", service="gateway", stage=None)

    token, request = saved["reference"], saved["request"]
    calls = [{"lookup": request}, {"reopen": token}, {"resume": token}, {"reopen": token}]
    expected = [[token, stage] for stage in ("accepted", "accepted", "reconciled", "reconciled")]
    rust = tools / "qmtl-world-check"
    assert client.invoke([rust, profile, "references_async", "batch"], stdin=calls) == expected
    report = client.invoke([*command, "inspect"], stdin=saved)
    for key in ("day", "gap"):
        check_summary(key, report[key])
    assert report["decisions"] == want["confirmed_results"]
    assert report["commands"] == len(want["restored_bids"])
    comparison = report["comparison"]
    verify(comparison, "modes")
    assert (
        client.invoke([tools / "qmtl-compare", "sync", profile, report["baseline"], request])
        == comparison
    )
    delta = [end - start for start, end in zip(before, effects(project), strict=True)]
    assert delta == [4, 4, 24, 2], delta
    emit(
        ledger=delta,
        stage="portable_authoring",
        aligned=comparison["aligned"],
        valid=report["day"]["valid_decisions"],
        gap=report["gap"]["first_input_hold"]["missing_end_ms"],
        commands=report["commands"],
        refusals=count,
        trade=False,
    )
