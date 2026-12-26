"""A stopped owner may be retried, including before the first successful opening."""

from __future__ import annotations

import json
from pathlib import Path
import subprocess
from time import monotonic_ns

from .dispatch_cases import case
from .forecast_repair import connect

INPUT, EXPECTED = case("startup")


def runs(project: Path):
    journal = project / "gateway/state.sqlite"
    if not journal.exists():
        return []
    with connect(journal) as db:
        return db.execute("select request_id,run from receipts order by subject,request_id").fetchall()


def early_exit(install, sdk, mode, label, *, retained):
    root = install.root / label
    profile = install.root / (label + ".json")
    if mode == "pseudo-distributed":
        command = [install.tools / sdk, "ready"]
    else:
        assert mode == "distributed"
        command = [install.tools / "qmtl-runtime", "serve", "--profile", profile]
    identity = root / "identity.json"
    assert identity.exists() == retained and not profile.exists()
    before = identity.read_bytes() if retained else None
    original = runs(root)
    assert bool(original) == retained
    # Only the disposable owner's storage child exits. Keep its diagnostics private.
    start = monotonic_ns()
    process = subprocess.run(
        [*command, "--project", root],
        cwd=install.root,
        env={**install.env, "QMTL_JAVA": "/usr/bin/false"},
        stdout=subprocess.PIPE,
        timeout=120,
    )
    elapsed = monotonic_ns() - start
    assert process.returncode == 1
    response = json.loads(process.stdout)
    assert response["ok"] is False and response["next"] and not response.get("context")
    assert str(root) not in response["next"] and "token" not in response
    assert not profile.exists() and identity.is_file()
    assert before is None or identity.read_bytes() == before
    after = runs(root)
    assert after == original
    return dict(
        stage=response["stage"],
        error=response["error"],
        next=response["next"],
        receipts=[len(original), len(after)],
        elapsed_ns=elapsed,
    )


def verify(evidence):
    assert set(evidence) == set(INPUT["projects"])
    expected = {
        decision
        for (stage, _, state, cancelled), decision in zip(
            INPUT["observations"], EXPECTED["decisions"], strict=True
        )
        if stage == "questdb" and state == "exited" and not cancelled
    }
    for key, row in evidence.items():
        assert row["stage"] == "questdb" and expected == {row["error"]} and row["next"]
        before, after = row["receipts"]
        assert before >= 0 and (before > 0) == (key == "retained")
        assert after - before == EXPECTED["restart"]["new_runs"]
        assert row["elapsed_ns"] > 0
