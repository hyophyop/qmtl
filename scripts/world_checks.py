"""Cross-language recovery on installed packages. The control socket stays here."""

from __future__ import annotations

import json
import shutil
import subprocess

from .first_result_cases import check_summary
from .market_cases import sample
from . import (
    aligned_output_cases,
    comparison_state_cases,
    recording_summary_cases,
    run_command_cases,
    run_row_cases,
    summary_observation_cases,
)
from .sdk_conformance import (
    FIXTURES,
    ROOT,
    Installed,
    control,
    emit,
    external,
    read_json,
)

CONTRACT = json.loads((FIXTURES / "world_submission.json").read_text())
WANT = CONTRACT["expected"]


def observed(label, result):
    check_summary("day" if label == "first" else label, result)
    expected = WANT[label]
    assert {k: result[k] for k in expected} == expected
    assert result["request_id"] and result["run"] and result["complete"]
    assert result["input_ready"] == (label == "first") and result["next"]


def lose(install, cmd, profile, path, label, action="lose"):
    with subprocess.Popen(
        [*cmd, profile, action, label],
        env=install.env,
        cwd=install.root,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
    ) as client:
        try:
            key = read_json(client)["key"]
            assert key == label if label != "auto" else len(key) == 32
            control(
                path, "lose_response", request_id=key, fault={"operation": "submit", "missing": 1}
            )
            output, _ = client.communicate(b"armed\n", timeout=60)
            assert client.returncode == 0 and json.loads(output) == {"lost": key}
        finally:
            if client.poll() is None:
                client.kill()
    return key


def clients(install: Installed):
    shutil.copy2(ROOT / "scripts/installed_world.py", install.root / "installed_world.py")
    return [install.tools / "python", "installed_world.py"], [install.tools / "qmtl-world-check"]


def accepted_run_checks(install: Installed):
    probe = shutil.copy2(ROOT / "scripts/installed_accepted_run.py", install.root)
    fixture = shutil.copy2(FIXTURES / "accepted_run.json", install.root)
    shutil.copy2(ROOT / "scripts/installed_run_reference.py", install.root)
    shutil.copy2(ROOT / "scripts/installed_output_receipts.py", install.root)
    (install.root / "output_receipts.json").write_text(json.dumps({
        **aligned_output_cases.CASE, "tape": aligned_output_cases.tape(),
        "invalid": list(aligned_output_cases.invalid_receipts()),
    }))
    shutil.copy2(ROOT / "scripts/installed_wait_deadline.py", install.root)
    shutil.copy2(ROOT / "scripts/installed_run_progress.py", install.root)
    shutil.copy2(FIXTURES / "run_progress.json", install.root)
    shutil.copy2(ROOT / "scripts/installed_rechecked_commands.py", install.root)
    shutil.copy2(ROOT / "scripts/rechecked_command_cases.py", install.root)
    cases = json.loads((FIXTURES / "rechecked_commands.json").read_bytes())
    (install.root / "rechecked_commands.json").write_text(
        json.dumps({**cases, "recording": sample()["recording"]})
    )
    shutil.copy2(ROOT / "scripts/installed_run_commands.py", install.root)
    for name, cases in (("command", run_command_cases), ("row", run_row_cases)):
        shutil.copy2(ROOT / f"scripts/run_{name}_cases.py", install.root)
        (install.root / f"run_{name}s.json").write_text(json.dumps(cases.bundle()))
    shutil.copy2(ROOT / "scripts/summary_observation_cases.py", install.root)
    (install.root / "summary_observations.json").write_text(
        json.dumps(summary_observation_cases.bundle())
    )
    shutil.copy2(ROOT / "scripts/installed_recording_summary.py", install.root)
    shutil.copy2(ROOT / "scripts/installed_recording_restarts.py", install.root)
    shutil.copy2(ROOT / "scripts/invalid_review_cases.py", install.root)
    shutil.copy2(FIXTURES / "world_lifecycle.json", install.root)
    (install.root / "recording_summary.json").write_text(
        json.dumps(recording_summary_cases.bundle(lifecycle=True))
    )
    for name in ("comparison_state_cases", "installed_comparison_state"):
        shutil.copy2(ROOT / f"scripts/{name}.py", install.root)
    (install.root / "comparison_state.json").write_text(json.dumps(comparison_state_cases.bundle()))
    references = shutil.copy2(FIXTURES / "run_reference.json", install.root)
    install.run(
        [install.tools / "python", probe, install.tools / "qmtl-world-check", fixture, references]
    )


def world_checks(install: Installed):
    base = install.root
    py, rs = clients(install)
    for cmd in [
        [py[0], "-c", "from world import first;import json;print(json.dumps(first('world-py')))"],
        [install.tools / "qmtl-world", "world-rs"],
    ]:
        observed("first", install.invoke(cmd, timeout=210))

    def example(command, path, mode):
        data = install.invoke([*command, path, mode, "initial"], timeout=210)
        for key in ["first", "gap"]:
            observed(key, data[key])
        return data["graph"]

    graphs = {example(py, "async-py", "local"), example(rs, "async-rs", "local")}
    existing = set(base.glob(".qmtl-requests-*"))
    with external(install, "world-author") as (profile, path):
        graphs.update((example(py, profile, "connect"), example(rs, profile, "connect")))
        assert len(graphs) == 1
        graph = next(iter(graphs))
        for send, read, label in [
            (py, rs, "from_python"),
            (rs, py, "from_rust"),
            (rs, py, "auto"),
            (py, rs, "auto"),
        ]:
            control(path, "hold_stage", service="gateway", stage="accepted")
            key = lose(install, send, profile, path, label)
            assert control(path, "lose_response", fault="finish") == {"matches": 1}
            control(path, "hold_stage", service="gateway", stage=None)
            control(path, "crash", service="gateway")
            control(path, "start", service="gateway")
            answer = install.invoke([*read, profile, "recover", key])
            receipt = answer["receipt"]
            assert (
                receipt["request_id"] == key
                and receipt["action"] == "simulate"
                and receipt["graph"] == graph
            )
            assert (
                receipt["plan"]["placement"] == "worker" and receipt["binding"]["data"] == "day1@7"
            )
            stop = answer["withdraw"]
            assert stop["action"] == "withdraw" and stop["complete"] and stop["request_id"] != key
        (directory,) = set(base.glob(".qmtl-requests-*")) - existing
        directory.chmod(0o755)
        try:
            assert install.invoke([*rs, profile, "blocked", "blocked"]) == {"blocked": True}
        finally:
            directory.chmod(0o700)
        control(path, "permission", read=False)
        assert install.invoke([*rs, profile, "denied", "from_python"]) == {"denied": True}
    emit(stage="world_authoring", graph=graph, recovered=4, resends=0, real_orders=0)
