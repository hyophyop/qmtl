"""Four required D1 combinations. Keep measured times and raw source positions."""

from __future__ import annotations
from contextlib import contextmanager
import json
from pathlib import Path
import socket
import subprocess
import time

from . import (
    confirmation_checks,
    forecast_checks,
    forecast_repair,
    forecast_windows,
    order_checks,
    permission_checks,
    receipt_checks,
    response_checks,
    startup_checks,
    study_append,
    study_lineage,
)
from .private_ca import issuer
from .lifecycle_checks import lifecycle_checks
from .campaign_checks import validate_campaign, validate_valuation
from .paper_checks import verify_paper, typed_client
from .sdk_conformance import (
    D1,
    FIXTURES,
    SAMPLE,
    Client,
    Installed,
    check_output,
    elapsed,
    emit,
    external,
    graph,
    launch,
    now,
    recover,
    single,
    control,
    continuous_cases,
    market_example,
)

TRIAL = json.loads((FIXTURES / "storage_handoff.json").read_bytes())
INPUT = TRIAL["input"]
EXPECTED = TRIAL["expected"]


def disk(*roots: Path):
    sizes = []
    for root in roots:
        for p in root.rglob("*"):
            try:
                if p.is_file():
                    sizes.append(p.stat())
            except FileNotFoundError:
                # A temporary writer file may disappear during the scan.
                continue
    return {"bytes": sum(p.st_size for p in sizes), "allocated": sum(p.st_blocks * 512 for p in sizes)}


def trace(client: Client, name: str, *, complete=False):
    deadline = time.monotonic() + 15
    while True:
        reply = client.call("trace", request_id=name)
        evidence = reply["progress"]["trace"]
        if not complete or evidence["complete_evidence"]:
            return evidence
        assert time.monotonic() < deadline, (name, evidence["timestamps"], evidence["ack"])
        time.sleep(0.03)


def check_trace(client: Client, expected_run: str, mode: str, *, complete=True):
    t = trace(client, "analyze", complete=complete)
    assert t["source_key"][:3] == ["demo", expected_run, 1]
    assert t["subscription"]["feed"] == expected_run and t["subscription"]["ack"] == 20
    assert t["applied"] == t["ack"] == 20
    rows = t["events"]
    assert [e["row"] for e in rows] == SAMPLE["input"]["quotes"]
    assert [e["n"] for e in rows] == D1["applied"]
    assert [e["effect"][1] for e in rows] == D1["spread_ticks"]
    assert [e["effect"][2] for e in rows] == D1["mean_numerators"]
    assert [e["effect"][0] for e in rows] == D1["applied"]
    assert all(e["generation"] > 0 for e in rows)
    assert all(r["generation"] <= s["generation"] for r, s in zip(rows, rows[1:]))
    if complete:
        for e in rows:
            for a, b in EXPECTED["causal_edges"]:
                assert e[a] <= e[b], (client.sdk, mode, e["n"], a, b)
    return rows


def report_times(rows):
    # Preserve order and intervals, including delays in storage visibility.
    origin = rows[0]["accepted_ns"]
    names = ["accepted_ns", "durable_ns", "query_ns", "delivered_ns", "applied_ns", "ack_ns"]
    return {
        "origin_ns": origin,
        "columns": ["n", "event_ms", *names],
        "relative": [[e["n"], e["row"][1], *(e[k] - origin for k in names)] for e in rows],
    }


@contextmanager
def run_client(install, sdk, label, mode, pki, feed="guided"):
    if mode == "pseudo-distributed":
        with launch(install, sdk, label, feed=feed) as c:
            yield c
            status = c.operate("status")
        for port in status["ports"].values():
            with socket.socket() as sock:
                assert sock.connect_ex(("127.0.0.1", port)) != 0
    elif mode == "distributed":
        with external(install, label, feed=feed, options=pki.args()) as (profile, path):
            with launch(install, sdk, label, profile=profile, control_path=path) as c:
                yield c
                status = c.operate("status")
            assert control(path, "status") == status
    else:
        raise AssertionError(mode)


def negative_profiles(install: Installed, sdk: str, profile: Path, other_ca: Path):
    original = json.loads(profile.read_text())
    with socket.socket() as unused:
        unused.bind(("127.0.0.1", 0))
        bad_url = "https://127.0.0.1:" + str(unused.getsockname()[1])
        variants = [
            ({"mode": "pseudo-distributed"}, "configuration_mismatch"),
            ({"project": "wrong-project"}, "unauthorized"),
            ({"token": "unknown-" + "Z" * 32}, "unauthorized"),
            ({"requires": ["unavailable@1"]}, "unsupported_capability"),
            ({"gateway": bad_url}, "connection_failed"),
            ({"ca_pem": other_ca.read_text()}, "connection_failed"),
            ({"gateway": "http://192.0.2.1:443"}, "invalid_configuration"),
        ]
        scratch = install.root / (sdk + "-client-errors")
        scratch.mkdir(mode=0o700)
        wrong = scratch / "profile.json"
        for changes, reason in variants:
            wrong.write_text(json.dumps({**original, **changes}))
            wrong.chmod(0o600)
            response = subprocess.run(
                [install.tools / sdk, "ready", "--profile", wrong],
                cwd=scratch,
                capture_output=True,
                env=install.env,
                timeout=30,
            )
            assert response.returncode != 0
            value = json.loads(response.stdout)
            assert not value["ok"] and value["error"] == reason and value["next"], (
                reason,
                value["error"],
            )
            assert original["token"].encode() not in response.stdout + response.stderr
            assert list(scratch.iterdir()) == [wrong]
        wrong.unlink()
        emit(sdk=sdk, stage="external_errors", errors=[v[1] for v in variants], local_owners=0)


def handoff(client: Client):
    pub = client.call("submit", request_id="handoff", dag=graph("publish", ["fenced"]))
    feed = pub["receipt"]["run"]
    decisions = []
    for i, (op, *args) in enumerate(INPUT["writes"]):
        want = EXPECTED["actions"][i]
        if op == "restart":
            client.operate("crash", service="events")
            client.operate("start", service="events")
            outcome = "restarted"
        else:
            params = {"feed": feed, "generation": args[0]}
            if op == "append":
                params.update(n=args[1], offset=args[2])
            if want in ("conflict", "gap", "ownership_lost"):
                outcome = client.operate(op, expect=want, **params)["error"]
            else:
                outcome = client.operate(op, **params)["decision"]
        evidence = trace(client, "handoff")
        assert outcome == want
        assert evidence["generation"] == EXPECTED["generations"][i]
        assert evidence["published"] == EXPECTED["published"][i]
        decisions.append(outcome)
    assert [e["row"] for e in evidence["events"]] == SAMPLE["input"]["quotes"][:14]
    assert [e["generation"] for e in evidence["events"]] == [1] * 13 + [3]
    return decisions


def interrupted(client: Client):
    first = client.call("submit", request_id="hold-feed", dag=graph("publish", ["hold"]))
    client.operate("pause_ack", paused=True)
    start = client.call("submit", request_id="hold-ack", dag=graph("analyze", ["hold"]))
    assert start["progress"]["state"] == "pending_ack"
    before = trace(client, "hold-ack")
    assert (before["applied"], before["ack"]) == (13, 0)
    t = now()
    client.operate("crash", service="dag")
    client.operate("start", service="dag")
    after = trace(client, "hold-ack", complete=True)
    latency = elapsed(t)
    assert after["source_key"][1] == first["receipt"]["run"]
    assert after["subscription"]["run"] == start["receipt"]["run"]
    assert [r["applied_ns"] for r in before["events"][:13]] == [
        r["applied_ns"] for r in after["events"][:13]
    ]
    assert after["applied"] == after["ack"] == 20
    assert len({row["effect"][0] for row in after["events"]}) == 20
    check_output(client.call("wait", request_id="hold-ack")["progress"])
    return latency


def durable(install: Installed, sdk: str):
    """Reuse the full guided and fault cases with explicitly placed owner storage."""
    mode = "pseudo-distributed"
    label = sdk + "-dedicated"
    root = install.root / label
    volume = install.root / (label + "-volume")
    snapshot = install.root / (label + "-backup")
    final = label + "-relocated"
    program = install.tools / "qmtl-runtime"

    def operator(command, *args):
        return install.invoke([program, command, "--project", root, *args])["value"]

    start = now()
    created = operator("provision", "--data", volume)
    setup = elapsed(start)
    start = now()
    with launch(install, sdk, label) as c:
        ready = c.call("ready")
        boot = elapsed(start)
        inventory = json.loads((root / "inventory.json").read_bytes())
        assert created["project"] == inventory["project"] == ready["project"]
        assert inventory["order"] == ["questdb", "world", "events", "dag", "gateway"]
        assert inventory["artifact"]["service"] == ready["artifact"]
        assert Path(inventory["artifact"]["kernel"]).is_relative_to(volume.resolve())
        assert all(Path(p).is_relative_to(volume.resolve()) for p in inventory["storage"].values())
        assert {k: int(v.rsplit(":", 1)[1]) for k, v in inventory["endpoints"].items()} == c.operate(
            "status"
        )["ports"]
        cost = {}
        first, second = single(
            c, mode, purpose="dedicated", sampled=lambda: cost.update(disk(root, volume))
        )
        rows = check_trace(c, first["run"], mode)
        positions = report_times(rows)
    start = now()
    with launch(install, sdk, label) as c:
        assert c.call("lookup", request_id="analyze")["receipt"] == second
        assert check_trace(c, first["run"], mode) == rows
        reopen = elapsed(start)
        choices = handoff(c)
        recovery = interrupted(c)
    start = now()
    manifest = operator("backup", "--to", snapshot)
    assert manifest["project"] == created["project"]
    receipt = operator("relocate", "--snapshot", snapshot, "--to", install.root / final)
    assert receipt["prior"] == "retired" and not receipt["trade"]
    with launch(install, sdk, final) as c:
        assert c.call("lookup", request_id="analyze")["receipt"] == second
        assert check_trace(c, first["run"], mode) == rows
    relocated = elapsed(start)
    faults = label + "-faults"
    install.invoke(
        [
            program,
            "provision",
            "--project",
            install.root / faults,
            "--data",
            install.root / (faults + "-data"),
        ]
    )
    with launch(install, sdk, faults) as c:
        pub, _ = recover(c, mode, purpose="dedicated")
        check_trace(c, pub["run"], mode)
    emit(
        stage="dedicated",
        artifact=ready["artifact"],
        sdk=sdk,
        mode=mode,
        provision_ms=setup,
        boot_ms=boot,
        disk=cost,
        reopen_ms=reopen,
        ack_recovery_ms=recovery,
        ownership=choices,
        relocate_ms=relocated,
        **positions,
    )


def matrix(install: Installed):
    trust = issuer(install.root / "certs")
    lifecycle_checks(install, trust)
    alternate = issuer(install.root / "bad-ca")
    completed = {}
    for sdk in INPUT["sdk"]:
        for mode in INPUT["modes"]:
            label = f"{sdk}-{mode}"
            start = now()
            with run_client(install, sdk, label, mode, trust) as c:
                ready = c.call("ready")
                boot = elapsed(start)
                assert ready["protocol"] == 2 and "trace@1" in ready["features"]
                assert len(ready["artifact"]) == 64
                assert len(c.operate("status")["children"]) == 5
                if mode == "distributed":
                    status = c.operate("status")
                    negative_profiles(install, sdk, install.root / (label + ".json"), alternate.ca)
                    assert c.operate("status") == status
                cost = {}
                first, second = single(c, mode, sampled=lambda: cost.update(disk(install.root / label)))
                rows = check_trace(c, first["run"], mode)
                application = c.call("lookup", run=second["run"])["progress"]
                assert application["binding"]["stream"] == first["run"]
                # Compare logical results and their times. Execution-specific
                # addresses and opaque identities are already checked above.
                functional = {
                    k: application[k]
                    for k in (
                        "applied",
                        "inputs",
                        "results",
                        "boundary",
                        "history",
                        "live",
                        "duplicates",
                        "warmup",
                        "ack",
                    )
                }
                functional.update(
                    publish=first["graph"],
                    analyze=second["graph"],
                    world=second["world"],
                    version=application["binding"]["version"],
                )
                functional["paper"] = verify_paper(install, c, mode)
                functional["preview"] = order_checks.exercise(c, ready)
                study = forecast_checks.exercise(c, ready)
                completed[sdk, mode] = functional
                emit(
                    stage="positions",
                    sdk=sdk,
                    mode=mode,
                    artifact=ready["artifact"],
                    boot_ms=boot,
                    disk=cost,
                    deadline="unspecified",
                    **report_times(rows),
                )
                if mode == "distributed":
                    before = c.operate("status")
                    with launch(
                        install,
                        sdk,
                        label,
                        profile=install.root / (label + ".json"),
                        control_path=c.control_path,
                    ) as other:
                        assert other.submit("analyze")["receipt"] == second
                    typed_client(install, sdk, "connect", install.root / (label + ".json"))
                    forecast_checks.typed(install, sdk, "connect", install.root / (label + ".json"))
                    market_example(install, sdk, "connect", install.root / (label + ".json"))
                    assert c.operate("status") == before
            startup = dict(retained=startup_checks.early_exit(install, sdk, mode, label, retained=True))
            start = now()
            with run_client(install, sdk, label, mode, trust) as c:
                assert c.call("lookup", request_id="publish")["receipt"] == first
                assert (
                    c.call("lookup", request_id="B1-local")["progress"]["rows"] == functional["paper"]
                )
                stored = c.call("lookup", run=second["run"])
                assert stored["receipt"] == second
                check_output(stored["progress"])
                assert check_trace(c, first["run"], mode) == rows
                reboot = elapsed(start)
                functional["forecast"] = forecast_checks.restarted(c, mode, ready["artifact"], study)
                repairs = [
                    forecast_repair.exercise(c, c.operate, install.root / label, fault)
                    for fault in forecast_repair.DAMAGE["faults"]
                ]
                forecast_repair.verify(repairs)
                windows = forecast_windows.exercise(c, c.operate, install.root / label)
                forecast_windows.verify(windows)
                confirmations = confirmation_checks.exercise(c, c.operate, install.root / label)
                lineage = study_append.exercise(c, c.operate, install.root / label)
                parents = study_lineage.exercise(c, c.operate, install.root / label)
                choices = handoff(c)
                recovery = interrupted(c)
            receiving = label + "-receipts"
            startup["fresh"] = startup_checks.early_exit(install, sdk, mode, receiving, retained=False)
            startup_checks.verify(startup)
            with run_client(install, sdk, receiving, mode, trust) as c:
                receipt_project = install.root / receiving
                receipt_evidence = receipt_checks.exercise(c, c.operate, receipt_project)
                permissions = permission_checks.exercise(c, receipt_project)
                responses = response_checks.exercise(c, receipt_project)
            reviewed = validate_campaign(install, sdk, mode, trust)
            validate_valuation(install, sdk, mode, trust)
            completed[sdk, mode]["campaign"] = {
                "observations": {k: r["observations"] for k, r in reviewed["reports"].items()},
                "summary": reviewed["world"]["summary"],
                "statement": reviewed["portfolios"]["intake"][-1]["ledger"],
                "marginal": reviewed["portfolios"]["fixed_offers"]["by_owner"],
            }
            with run_client(install, sdk, label + "-errors", mode, trust) as c:
                pub, second = recover(c, mode)
                check_trace(c, pub["run"], mode)
                assert len(c.operate("inspect")["bindings"]) == 2
            with run_client(install, sdk, label + "-stream", mode, trust, "continuous") as c:
                boundary = continuous_cases(c, mode)
                assert trace(c, "flow", complete=True)["contiguous"] == 20
                assert trace(c, "reader", complete=True)["ack"] == 20
                publish = c.call("lookup", request_id="publish")["receipt"]["run"]
                check_trace(c, publish, mode)
            emit(
                stage="matrix",
                sdk=sdk,
                mode=mode,
                reopen_ms=reboot,
                ack_recovery_ms=recovery,
                continuous_boundary=boundary,
                ownership=choices,
                source_recovery=repairs,
                source_windows=windows,
                confirmations=confirmations,
                lineage=lineage,
                parents=parents,
                receipts=receipt_evidence,
                permissions=permissions,
                responses=responses,
                startup=startup,
                skipped=[],
            )
        typed_client(install, sdk, "local", install.root / (sdk + "-typed"))
        forecast_checks.typed(install, sdk, "local", install.root / (sdk + "-typed"))
        market_example(install, sdk, "local", install.root / (sdk + "-typed"))
        durable(install, sdk)
    assert len(completed) == EXPECTED["pairs"]
    assert all(f == next(iter(completed.values())) for f in completed.values())
    emit(stage="equivalence", pairs=len(completed), deadline="unspecified")
