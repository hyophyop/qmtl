"""Check the SDK author contract with clients that do not host a runtime."""

import json
import shutil
import subprocess
from pathlib import Path

from .composition_cases import invalid_declaration
from .event_cases import review_tape
from .event_checks import store
from .first_result_cases import check_summary
from .installed_run_reference import rust_reader
from .sdk_conformance import FIXTURES, ROOT, Installed, control, emit
from .trace_comparison_cases import verify


def refusals(client: Installed, tools: Path, profile: Path, want):
    folder = client.root
    case = json.loads((FIXTURES / "composition.json").read_bytes())
    positions = case["expected"]["invalid_at"]
    assert positions[:6] == want["invalid"][:-1]
    python = [client.tools / "python", "-I"]
    example = ROOT / "examples" / "python"
    clients = [
        [*python, shutil.copy2(example / "event_rules.py", folder)],
        [tools / "qmtl-event-rules"],
    ]

    def refuse(path, expected, *args):
        code, port = expected
        before = path.read_bytes()
        for cmd in clients:
            answer = client.invoke([*cmd, *args])
            assert answer == {"error": code, "port": port}, (path.name, answer)
            assert path.read_bytes() == before

    for i, refusal in enumerate(positions):
        path = store(folder, f"invalid{i}", invalid_declaration(case["input"], i))
        refuse(path, refusal, "-", "read", path, "-", "-")

    # A valid declaration still needs an operation installed on the receiving world.
    operations = shutil.copy2(example / "operations.py", folder)
    assert client.invoke([*python, operations, "-", "write", folder, "-"]) == {"saved": 4}
    path = folder / "third"
    tape = store(folder, "pair", review_tape())
    refuse(path, want["invalid"][-1], profile, "evaluate", path, tape, "unbuilt")
    return len(clients) * (len(positions) + 1)


def portable_authoring(client: Installed, tools: Path, profile: Path, path: Path):
    want = json.loads((FIXTURES / "strategy_authoring.json").read_bytes())["expected"]
    count = refusals(client, tools, profile, want)
    folder = client.root
    assert client.invoke([tools / "qmtl-composition", "-", "write", folder, "-"]) == {"saved": 3}
    probe = shutil.copy2(ROOT / "scripts/installed_portable.py", folder)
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
    assert rust_reader(profile, rust, calls, asynchronous=True) == expected

    reply = subprocess.run(
        [*command, "inspect"],
        cwd=folder,
        input=json.dumps(saved).encode(),
        env=client.env,
        stdout=subprocess.PIPE,
        timeout=60,
        check=True,
    )
    report = json.loads(reply.stdout)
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
    emit(
        stage="portable_authoring",
        aligned=comparison["aligned"],
        valid=report["day"]["valid_decisions"],
        gap=report["gap"]["first_input_hold"]["missing_end_ms"],
        commands=report["commands"],
        refusals=count,
        trade=False,
    )
