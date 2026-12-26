"""Reconcile the two statement cuts across restarts and custody changes."""

from contextlib import closing
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile

import pytest

from qmtl import Session
from qmtl_runtime.deployment import Deployment
from qmtl_runtime.rehearsal import review
from qmtl_runtime.transport import Failure
from scripts.campaign_cases import submission
from scripts.dispatch_cases import case
from scripts.portfolio_cases import inspect_statement, preview, statement_requests


def test_import_idempotency_corrections_and_independent_historical_cuts(tmp_path, kernel_path):
    data, expected = case("world_book")
    a, b = statement_requests()
    first, second = expected["differences"]
    with Deployment(tmp_path, kernel_path, mode="pseudo-distributed", diagnostics=True) as owner:

        def run(command):
            return owner.operate("world", command)

        with pytest.raises(Failure, match="unauthorized"):
            owner.client().call(a)
        with pytest.raises(Failure, match="not_found"):
            run(inspect_statement())
        with pytest.raises(Failure, match="version_conflict"):
            run(b)
        assert run(preview("contribution"))["result"]["by_owner"] == case("contribution")[1]["by_owner"]
        assert (
            run(preview("rebalance"))["result"]["application"]["rows"] == case("rebalancing")[1]["rows"]
        )
        trial = run(preview("book"))
        assert (
            trial["trial"]
            and not trial["trade"]
            and trial["result"]["ledger"]["world"] == expected["world"]
        )
        with pytest.raises(Failure, match="wrong_domain"):
            run({**a, "input": preview("book")["input"]})
        initial = run(a)
        assert run(a) == initial
        cut = run(inspect_statement())
        assert cut["ledger"]["differences"][0]["delta"] == first
        assert cut["ledger"]["book"][6] == 103
        assert cut["ledger"]["outstanding"] == {"U0": 1}
        assert cut["unique"] == 13 and cut["received"] == 15
        assert cut["receipt"] == initial["receipt"]
        with pytest.raises(Failure, match="request_conflict"):
            run({**b, "id": a["id"]})
        with pytest.raises(Failure, match="different_lineage"):
            run({**b, "input": {**b["input"], "cash": 9000}})
        with pytest.raises(Failure, match="different_lineage"):
            run({**b, "source": "exchange2"})
        bad = {**b, "input": {**b["input"], "events": b["input"]["events"] + [["transfer", "D", 5]]}}
        with pytest.raises(Failure, match="request_conflict"):
            run(bad)
        assert run(inspect_statement()) == cut
        owner.stop("world", crash=True)
        owner.start("world")
        assert run(a) == initial and run(inspect_statement()) == cut
        final = run(b)
        owner.stop("world", crash=True)
        owner.start("world")
        assert run(b) == final and run(a) == initial
        assert final["receipt"]["previous"] == initial["receipt"]["head"]
        corrected = run(inspect_statement())
        assert (
            corrected["current_revision"] == 2
            and corrected["unique"] == 15
            and corrected["received"] == 17
        )
        assert corrected["receipt"]["actor"] == expected["imported"]["collector"]
        assert corrected["input"]["events"] == data["events"] + data["unassigned"]
        assert corrected["input"]["events"][-2][3] == expected["imported"]["correction_author"]
        assert not corrected["trade"] and not corrected["ledger"]["can_reserve"]
        assert corrected["ledger"]["differences"][1]["delta"] == second
        assert corrected["ledger"]["book"][5:7] == [1104, 104]
        assert corrected["ledger"]["world"][-1] == expected["corrected"]["net"]
        assert run(inspect_statement(revision=1)) == {**cut, "current_revision": 2}
        assert owner.client().call(submission("trial"))["progress"]["account"]["summary"][:5] == [
            0,
            0,
            0,
            100000,
            0,
        ]
        assert run(inspect_statement()) == corrected
        owner.stop("world", crash=True)
        with closing(sqlite3.connect(tmp_path / "world/state.sqlite")) as db, db:
            db.execute("delete from statement_batches where revision=2")
        owner.start("world")
        for request in (a, b, inspect_statement()):
            with pytest.raises(Failure, match="recovery_required"):
                run(request)


def test_operator_tool_reads_only_private_instructions(tmp_path, kernel_path, monkeypatch):
    monkeypatch.setenv("QMTL_KERNEL", str(kernel_path))
    with tempfile.TemporaryDirectory(dir="/tmp") as scratch:
        root = Path(scratch)
        path = root / "owner"
        command = root / "request.json"

        def invoke(request, ok=True):
            command.write_text(json.dumps(request))
            proc = subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "qmtl_runtime.owner",
                    "review",
                    "--control",
                    str(path),
                    "--file",
                    str(command),
                ],
                capture_output=True,
                timeout=20,
            )
            assert proc.returncode == (0 if ok else 1), proc.stderr
            value = json.loads(proc.stdout)
            assert value["ok"] is ok
            return value["value"] if ok else value

        with Session.local(tmp_path / "live", control=path):
            assert invoke({"op": "crash", "service": "world"}, False)["error"] == "forbidden"
            assert invoke(inspect_statement(), False)["error"] == "not_found"
            test = invoke(preview("contribution"))
            assert test["trial"] and test["result"]["basis"] == "fixed_offers"
            assert review(path, preview("contribution")) == test
            for row in statement_requests():
                assert invoke(row) == invoke(row)
            latest = invoke(inspect_statement())
            assert latest["unique"] == 15 and not latest["trade"]
            path.chmod(0o666)
            assert invoke(inspect_statement(), False)["error"] == "invalid_configuration"


@pytest.mark.parametrize("name", ["held_fee", "reversal", "partial_funding", "withdrawal"])
def test_import_repairs_preserve_obligations_across_restart(tmp_path, kernel_path, name):
    source, expected = case("world_book")
    batch = next(statement_requests())
    batch["input"].update(source["repairs"][name])
    with Deployment(tmp_path, kernel_path, mode="pseudo-distributed", diagnostics=True) as owner:

        def run(req):
            return owner.operate("world", req)

        if name == "partial_funding":
            # The deposit is new information after the first negative cut.
            prior = {**batch, "input": {**batch["input"], **source["repairs"]["held_fee"]}}
            run(prior)
            assert run(inspect_statement())["ledger"]["cash_available"] == -10
            batch = {
                **batch,
                "id": "partial",
                "revision": 1,
                "input": {**batch["input"], "events": batch["input"]["events"][3:]},
            }
        receipt = run(batch)
        initial = run(inspect_statement())
        ledger = initial["ledger"]
        for key, value in expected["repairs"][name].items():
            assert ledger[key] == value
        assert ledger["differences"][-1]["delta"] == [0] * 5
        assert not ledger["reconciled"] and not ledger["can_reserve"]
        owner.stop("world", crash=True)
        owner.start("world")
        assert run(batch) == receipt
        assert run(inspect_statement()) == initial
