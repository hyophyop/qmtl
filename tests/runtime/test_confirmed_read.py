"""Repeated reads must retain the original checks on grants, inputs and results."""

from contextlib import closing
from types import SimpleNamespace

import sqlite3
import pytest

from qmtl_runtime import forecast, gateway, permissions
from qmtl_runtime.kernel import Kernel
from qmtl_runtime.transport import Failure
from qmtl_runtime.world import World
from scripts.forecast_cases import training


def test_authorize_reuses_only_the_same_live_rule_not_a_grant(kernel_path):
    settings = SimpleNamespace(diagnostics=False, custody="C")
    with closing(sqlite3.connect(":memory:")) as db, Kernel(kernel_path) as kernel:
        permissions.initialize(db, migrating=False)
        owner = World(settings, db, kernel)
        call = dict(op="admit", subject="reader", world="research", action="lookup")

        def request(**changes):
            return owner.handle("internal", {**call, **changes}, False)

        def change(read):
            owner.handle("operator", dict(op="permission", subject="reader", read=read), True)

        assert request()["version"] == 1
        change(False)
        with pytest.raises(Failure, match="read_revoked"):
            request()
        assert request(subject="guest")["version"] == 1
        change(True)
        assert request()["version"] == 3
        with pytest.raises(Failure, match="forbidden"):
            request(action="order")
        with pytest.raises(Failure, match="unknown_world"):
            request(world="other")
        with pytest.raises(Failure, match="forbidden"):
            request(world="paper", action="fit")
        kernel.close()
        with pytest.raises(Failure, match="kernel_unavailable"):
            request()


def test_only_a_jointly_confirmed_result_may_use_a_reference(kernel_path):
    settings = SimpleNamespace(project="P", artifact="a" * 64)
    with (
        closing(sqlite3.connect(":memory:")) as dag,
        closing(sqlite3.connect(":memory:")) as gw,
        Kernel(kernel_path) as kernel,
    ):
        dag.row_factory = sqlite3.Row
        gw.executescript(gateway.DDL)
        studies = forecast.Studies(settings, dag, kernel)
        dag_input = training()
        submission = dict(
            subject="A",
            world="research",
            run="r1",
            artifact=settings.artifact,
            plan=forecast.prepare(kernel, dag_input),
            dag=dag_input,
        )
        seen = []

        def call(request):
            seen.append(request)
            return studies.handle(request)

        def run(op="run", **changes):
            return forecast.recover_or_run(
                gw,
                SimpleNamespace(call=call, project=settings.project),
                {**submission, **changes},
                operation=op,
            )

        assert run("lookup")["state"] == "accepted"
        assert "dag" in seen[-1]
        original = run()
        assert original["complete"] and "dag" in seen[-1]
        assert run() == original
        known = seen[-1]
        assert set(known) == {"op", "operation", "world", "subject", "run", "expected"}
        assert known["operation"] == "confirm"
        confirmed = call(known)
        assert confirmed == {"result": original["result"]}

        for bad in ({"result": {}}, {**confirmed, "orders": []}, {"complete": True}):
            with pytest.raises(Failure, match="recovery_required"):
                forecast.recover_or_run(
                    gw, SimpleNamespace(call=lambda request: bad, project=settings.project),
                    submission, operation="lookup",
                )
        traced = run("trace")
        assert traced["trace"]["input"] == dag_input
        assert traced["trace"]["binding"] == {
            **{k: v for k, v in submission.items() if k != "dag"},
            "project": settings.project,
        }
        assert known == seen[-1]
        # Both owners independently withhold stale or misdirected references.
        for changed in (dict(dag=training(True)), dict(artifact="b" * 64), dict(subject="B")):
            with pytest.raises(Failure, match="recovery_required"):
                run(**changed)
        for changed in (dict(expected="f" * 64), dict(subject="B"), dict(run="r2")):
            with pytest.raises(Failure, match="recovery_required"):
                call({**known, **changed})
        for op in ("run", "submit", "resume"):
            with pytest.raises(Failure, match="invalid_input"):
                call({**known, "operation": op})
        with pytest.raises(Failure, match="invalid_input"):
            call({**known, "dag": dag_input})
        with dag:
            dag.execute("delete from research_runs")
        with pytest.raises(Failure, match="recovery_required"):
            run()
        assert dag.execute("select count(*) from research_runs").fetchone()[0] == 0
