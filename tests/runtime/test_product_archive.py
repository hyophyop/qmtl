"""The M7 evidence must fail on mismatched identity, order or accounting."""

from __future__ import annotations

import gzip
import json
from copy import deepcopy

import pytest

from scripts import check_guest, load_evidence, product_evidence, product_flow
from scripts.latency_io import digest, wire
from scripts.latency_report import unpack
from scripts.placement_trial import controller, table
from scripts.verify_product import (
    BASELINES,
    REVIEW,
    REVISION,
    changed_sources,
    compare_index,
    execution_cases,
    future_outcome,
    placement_outcomes,
    read,
    refusals,
    review,
    verify_replay,
    verify_sources,
    verify_upgrade,
)
from qmtl_runtime.kernel import Kernel


@pytest.fixture(scope="module")
def archive():
    return json.loads(gzip.decompress((REVIEW / "raw.json.gz").read_bytes()))


def check_matrix(archive, rows):
    product_evidence.installed(rows, archive["version"]["artifact"], archive["format"])


def test_compare_source_needs_its_own_checkout(tmp_path, monkeypatch, capsys):
    from subprocess import run
    import sys
    from scripts import verify_product

    nested = tmp_path / "archive"
    nested.mkdir()
    monkeypatch.setattr(verify_product, "ROOT", nested)
    monkeypatch.setattr(sys, "argv", ["verify_product", "--compare-source", "--summary"])
    run(["git", "init", "--quiet", tmp_path], check=True)
    assert verify_product.at_worktree_root(tmp_path)
    with pytest.raises(SystemExit) as exit_code:
        verify_product.main()
    assert exit_code.value.code == 2
    assert "Omit --compare-source" in capsys.readouterr().err
    monkeypatch.setenv("PATH", "")
    assert not verify_product.at_worktree_root(nested)


def test_compare_source_reads_the_worktree_and_additions_even_in_a_shallow_clone(tmp_path):
    from subprocess import run
    from scripts.verify_product import source_files

    run(["git", "init", "--quiet", tmp_path], check=True)
    code = tmp_path / "python/qmtl"
    code.mkdir(parents=True)
    original = code / "study.py"
    original.write_text("revision = 1")
    (tmp_path / ".gitignore").write_text("*.pyc\n")
    run(["git", "add", "python/qmtl/study.py"], check=True, cwd=tmp_path)
    measured = source_files(tmp_path)
    assert set(measured) == {"python/qmtl/study.py"}
    original.write_text("revision = 2")
    (code / "study.pyc").write_bytes(b"generated")
    (tmp_path / "unrelated").write_text("note")
    scripts = tmp_path / "scripts"
    scripts.mkdir()
    (scripts / "verify_product.py").write_text("verification only")
    (code / "new.py").write_text("new input")
    current = source_files(tmp_path)
    assert set(current) == {"python/qmtl/study.py", "python/qmtl/new.py"}
    assert current["python/qmtl/study.py"] != measured["python/qmtl/study.py"]
    assert changed_sources(measured, current) == ["python/qmtl/new.py", "python/qmtl/study.py"]
    original.unlink()
    assert set(source_files(tmp_path)) == {"python/qmtl/new.py"}
    assert changed_sources(current, source_files(tmp_path)) == ["python/qmtl/study.py"]


def test_extracting_the_market_and_checking_the_aggregate_are_measured_inputs(tmp_path):
    from subprocess import run
    from scripts.verify_product import source_files

    run(["git", "init", "--quiet", tmp_path], check=True)
    reader = tmp_path / "rust/observations/windows.rs"
    aggregate = tmp_path / "verification/market_channels.json"
    for path in reader, aggregate:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"original")
    run(["git", "add", "rust", "verification"], check=True, cwd=tmp_path)
    measured = source_files(tmp_path)
    assert set(measured) == {"rust/observations/windows.rs", "verification/market_channels.json"}
    assert not changed_sources(measured, source_files(tmp_path))
    reader.write_bytes(b"changed window")
    aggregate.unlink()
    (reader.parent / "extra.rs").write_text("new projection")
    assert changed_sources(measured, source_files(tmp_path)) == [
        "rust/observations/extra.rs",
        "rust/observations/windows.rs",
        "verification/market_channels.json",
    ]


@pytest.mark.parametrize(
    "change",
    [
        "quantity", "gap", "decision", "digest", "reorder", "version",
        "bytes", "owner", "write", "flag", "overlap", "elapsed",
    ],
)
def test_the_two_sides_of_a_replay_cannot_move_together(change):
    prior = REVIEW.parent / "m5-latency/synthetic"
    current = REVIEW / "load/first"
    key = "normal-direct"
    control, run = [
        unpack(folder, key, read(folder / "manifest.json")["cases"][key])
        for folder in (prior, current)
    ]
    verify_replay(control, run)
    match change:
        case "quantity" | "flag":
            qty = 2 if change == "quantity" else True
            run["commands"][0]["command"][-1] = qty
            run["expected"][0][1][-1] = qty
        case "write":
            run["samples"][0]["consumers"][0]["writes"][0]["bytes"] -= 1
        case "gap":
            run["samples"][11]["i"] = 0
        case "decision":
            event = run["samples"][0]
            event["consumers"][0]["decision"] = event["receipt"] - 1
        case "digest":
            run["cost"]["command_digest"] = "0" * 64
        case "reorder":
            run["quotes"].reverse()
        case "version":
            run["footer"]["runtime"]["ledger"] += 1
        case "bytes":
            run["cost"]["metrics_bytes"] -= 1
        case "overlap":
            run["samples"][0]["end"] = run["samples"][1]["dequeue"] + 1
        case "elapsed":
            run["cost"]["process_ns"] = 1
        case "owner":
            run["samples"][-1]["consumers"][0]["consumer"] = "B"
    # A self-consistent replacement must still fail the independent checks.
    if change not in ("bytes", "digest"):
        for label, rows in (
            ("command", run["commands"]),
            ("metrics", [run["header"], *run["samples"], run["footer"]]),
        ):
            stream = b"".join(wire(row) + b"\n" for row in rows)
            run["cost"][label + "_bytes"] = len(stream)
            run["cost"][label + "_digest"] = digest(stream)
    with pytest.raises(ValueError):
        verify_replay(control, run)


@pytest.mark.parametrize(
    "fields",
    [
        '"eligible_live": 0, "external_orders": 0',
        '"eligible_live": true, "eligible_live": false, "external_orders": 0',
        '"eligible_live": false, "external_orders": false',
        '"eligible_live": false, "external_orders": 0.0',
    ],
)
def test_index_preserves_unique_fields_and_json_types(tmp_path, fields):
    expected = {"evidence": {"external_orders": 0, "eligible_live": False}}
    index = tmp_path / "index.json"
    index.write_text('{"evidence": {' + fields + '}}')
    assert json.loads(index.read_bytes()) == expected
    with pytest.raises(ValueError, match="Duplicate field|Index differs"):
        compare_index(read(index), expected)


def test_index_cannot_replace_the_measured_sources_even_without_git_history():
    sources = read(REVIEW / "index.json")["sources"]
    verify_sources(dict(reversed(sources.items())))
    path = "core/Qmtl/Forecast/Decision.hs"
    with pytest.raises(ValueError, match=REVISION):
        verify_sources({**sources, path: "b" * 64})
    without = {key: value for key, value in sources.items() if key != path}
    with pytest.raises(ValueError, match=REVISION):
        verify_sources(without)
    with pytest.raises(ValueError, match=REVISION):
        verify_sources({**sources, "extra.py": sources[path]})


@pytest.fixture(scope="module")
def checked():
    return review()


@pytest.fixture(scope="module")
def summary(checked):
    return checked["evidence"]


def test_review_restores_all_results_without_packages_or_private_inputs(checked):
    assert checked["revision"] == REVISION
    assert len(checked["reports"]) == 8 + len(BASELINES)
    assert {
        "cost/observed.json", "cost/repeat.json.gz", "cost/dispatch.json.gz", "cost/tail.json.gz"
    } <= set(checked["reports"])
    measured = {
        "contracts/fixtures/campaign.json",
        "contracts/fixtures/confirmation_failures.json",
        "contracts/fixtures/read_permission.json",
        "contracts/fixtures/receipt_confirmation.json",
        "contracts/fixtures/startup.json",
        "contracts/fixtures/study_append.json",
        "contracts/fixtures/study_lineage.json",
        "contracts/fixtures/response_completion.json",
        "core/Qmtl/Forecast/Decision.hs",
        "python/qmtl_runtime/forecast_history.py",
        "python/qmtl_runtime/gateway.py",
        "python/qmtl_runtime/permissions.py",
        "python/qmtl_runtime/receipts.py",
        "python/qmtl_runtime/study_reports.py",
        "python/qmtl_runtime/admission.py",
        "rust/qmtl-sdk/src/session.rs",
        "rust/qmtl-sdk/src/session/handshake.rs",
        "scripts/forecast_windows.py",
        "scripts/permission_checks.py",
        "scripts/repeat_cost.py",
        "scripts/study_append.py",
        "scripts/study_lineage.py",
        "scripts/study_probe.py",
        "scripts/study_cost.py",
        "verification/market_channels.json",
    }
    assert measured <= set(checked["sources"])
    for segment in ("synthetic", "market-placement", "reverse", "operation"):
        assert f"verification/m5-latency/{segment}/manifest.json" in checked["sources"]
    for name in ("main", "source", "windows"):
        assert f"rust/observations/{name}.rs" in checked["sources"]


def test_measured_scope_separates_guided_runs_and_live_eligibility(summary):
    assert summary["required_latency"] == "unqualified" and summary["external_orders"] == 0
    assert list(summary["series"].values()) == [20] * 4
    assert sum(s["runs"] for s in summary["kernel"].values()) == 61
    assert summary["guided_deadline"] == "unspecified" and not summary["eligible_live"]
    assert not summary["physical_host_loss"] and len(summary["guest_reconnect_ms"]) == 2


def test_placement_outcomes_exclude_holds_from_the_future_deadline_check(summary):
    assert summary["placements"] == {
        "first": dict(keep=24, prepare=0, hold=12, positive=0, late=0),
        "reverse": dict(keep=36, prepare=0, hold=0, positive=0, late=0),
    }


@pytest.mark.parametrize("change", ["duplicate", "missing", "split", "miss", "queue", "exit"])
def test_placement_must_cover_every_policy_and_reconcile_later_windows(change):
    folder = REVIEW / "load/first"
    meta = read(folder / "manifest.json")
    controls = deepcopy(meta)
    plans = read(folder / "placement.json")
    policies = plans["policies"]
    chosen = next(p for p in policies if p.get("exit"))
    match change:
        case "duplicate":
            policies[1] = policies[0]
        case "missing":
            policies.pop()
        case "split":
            meta["future"][0] -= 1
        case "miss":
            chosen["violations"]["B"] += 1
        case "queue":
            chosen["queue_misses"] += 1
        case "exit":
            chosen["exit"]["common_cost_ns"] += 1
    with pytest.raises((AssertionError, ValueError)):
        placement_outcomes(meta, plans, controls)


@pytest.mark.parametrize(
    "change", ["negative", "boolean", "matched", "net", "held_wait", "held_exit", "false_spike"]
)
def test_placement_cannot_invent_savings_or_future_observations(change):
    folder = REVIEW / "load/first"
    meta = read(folder / "manifest.json")
    plans = read(folder / "placement.json")
    policies = plans["policies"]
    kept = next(p for p in policies if p["selected"]["kind"] == "keep")
    held = next(p for p in policies if p["selected"]["kind"] == "hold")
    match change:
        case "negative":
            kept.update(search_ns=-1, paired_net_ns=1)
        case "boolean":
            kept.update(search_ns=True, paired_net_ns=-1)
        case "matched":
            kept["matched_ns"] += 1
        case "net":
            kept["paired_net_ns"] += 1
        case "held_wait":
            held["queue_misses"] = 19
        case "held_exit":
            held["exit"] = None
        case "false_spike":
            next(p for p in policies if p["spikes"] == 0)["spikes"] = False
    with pytest.raises(ValueError):
        placement_outcomes(meta, plans, meta)


@pytest.mark.parametrize("waiting", [0, 1])
def test_switch_pays_for_setup_and_search_but_does_not_own_the_exit_window(waiting):
    runs = {
        "LL": {"windows": [dict(cost=80), dict(cost=70)]},
        "II": {
            "setup": 20,
            "windows": [
                dict(cost=50, misses=dict(A=0, B=0), queue_misses=waiting),
                dict(cost=50, misses=dict(A=0, B=0), queue_misses=0),
            ],
        },
        "one": {"windows": [None, None, dict(cost=90, misses={"A": 1})]},
    }
    entry = dict(
        h=2,
        selected=dict(kind="prepare", layout="II", gain=12),
        switches=1,
        search_ns=7,
        matched_ns=50,
        extra_setup_ns=20,
        paired_net_ns=23,
        violations=dict(A=0, B=0),
        queue_misses=waiting,
        exit=dict(remaining=1, violations={"A": 1}, reassess="one", common_cost_ns=90),
    )
    outcome = future_outcome(entry, runs, 0, 3)
    assert outcome is not None and outcome.net_ns == 23
    assert outcome.late is bool(waiting)


def test_a_late_fill_changes_the_open_obligation(summary):
    assert summary["campaigns"]["incident"]["first_difference"] == 22
    assert summary["campaigns"]["normal"]["first_difference"] is None
    assert summary["custody_transfer"]["stopped"]["reserved"] == 1
    assert summary["custody_transfer"]["late"]["reserved"] == 0
    assert {"socket", "record"} == summary["account_required_ns"].keys()


def test_unconfirmed_observations_do_not_change_established_windows(summary):
    assert summary["source_faults"] == dict.fromkeys(summary["series"], 3)
    assert summary["source_windows"] == dict.fromkeys(
        summary["series"],
        dict(joined=3, refused=6, score_after_refusal=[2, 3], error_after_refusal=[1, 9]),
    )
    assert summary["withheld_writes"] == dict(
        recording=4,
        studies=dict.fromkeys(summary["series"], 6),
        lineage=dict.fromkeys(summary["series"], 12),
        parents=dict.fromkeys(summary["series"], 21),
    )


def test_failed_starts_and_damaged_receipts_preserve_existing_submissions(summary):
    assert summary["startup"].keys() == summary["series"].keys()
    for cases in summary["startup"].values():
        assert cases["fresh"] == dict(error="startup_exited", service="questdb", receipts=[0, 0])
        before, after = cases["retained"]["receipts"]
        assert before == after > 0
    assert summary["receipts"] == dict.fromkeys(
        summary["series"],
        dict(
            first_write_failures=7,
            later_damage=3,
            first_three=[[1, 1, None], [2, 2, None], [3, 3, 6]],
            extra_runs=0,
            additional_effects=0,
        ),
    )


def test_interrupted_exchanges_require_explicit_recovery(summary):
    assert summary["responses"] == dict.fromkeys(
        summary["series"],
        dict(
            operations={
                **dict.fromkeys(
                    ("ready", "lookup", "trace"),
                    dict(attempts=1, stage="transport", error="connection_failed"),
                ),
                **dict.fromkeys(
                    ("submit", "resume"),
                    dict(attempts=1, stage="gateway", error="outcome_unknown"),
                ),
            },
            same_run=True,
            applied=20,
            extra=dict(retries=0, receipts=0, applications=0, commands=0),
        ),
    )


def test_restoring_read_access_does_not_restore_approval(summary):
    assert summary["permissions"] == dict.fromkeys(
        summary["series"],
        dict(
            first_write_failures=5,
            later_damage=6,
            denied=5,
            states=[[True, 1], [False, 2], [False, 2], [True, 3], [True, 3]],
            older_approval=False,
            recording=dict(
                grant_revision=1,
                current_revision=3,
                state="recovery_required",
                domain="recording",
                trade=False,
                orders=[],
            ),
            extra_receipts=0,
            extra_runs=0,
            extra_commands=0,
            external_orders=0,
        ),
    )


def test_extra_cost_trials_retain_all_original_denominators(summary):
    dispatch = summary["dispatch"]
    assert dispatch["sessions"] == 8
    for name in ("base", "candidate"):
        assert dispatch["intervals"]["drain_ns"][name]["n"] == 1024
        assert dispatch["intervals"]["event_ns"][name]["n"] == 20224
        assert sum(r["denominator"] for r in dispatch["required"][name].values()) == 2816
    for key, count in [("followup", 8), ("tail", 32)]:
        assert summary[key]["sessions"] == count
        for name, measurement in summary[key]["intervals"].items():
            n = count * {"call_ns": 144, "drain_ns": 16}.get(name, 48)
            assert measurement["candidate"]["n"] == measurement["base"]["n"] == n


def test_smaller_messages_preserve_every_permission_check(summary):
    for name, opens, links in (("base", 36, 9), ("candidate", 2, 1)):
        counters = summary["paired"][name]["study"]["admissions"]
        assert counters["connections"] == opens
        assert counters["requests"] == counters["overflow_connections"] == 36
        assert counters["total"] == counters["sent"] + counters["received"]
        body = summary["paired"][name]["study"]["body"]
        http = body["http"]
        assert http["requests"] == body["requests"] == http["overflow_connections"] == 9
        assert http["connections"] == links
        assert http["total"] == http["sent"] + http["received"] > body["total"]
    version = read(REVIEW / "observed.json")["version"]["python"]
    header = f"Server: BaseHTTP/0.6 Python/{version}\r\n".encode()
    old, new = (summary["paired"][k]["study"]["admissions"] for k in ("base", "candidate"))
    assert new["sent"] == old["sent"]
    assert old["received"] - new["received"] == old["requests"] * len(header)
    old, new = (summary["paired"][k]["study"]["body"]["http"] for k in ("base", "candidate"))
    assert new["total"] < old["total"]
    for group, key in [("recording", "pipe"), ("study", "body")]:
        old, new = (summary["paired"][k][group][key] for k in ("base", "candidate"))
        assert new["total"] < old["total"]


@pytest.mark.parametrize("stage", list(BASELINES))
def test_migration_rejects_a_different_target_or_lost_obligation(stage):
    row = read(REVIEW / "upgrade" / (stage + ".json"))
    results = read(REVIEW / "observed.json")
    for field, value in [
        ("revision", row["baseline"]),
        ("kernel", "wrong"),
        ("old_artifact", row["new_artifact"]),
        ("permission", {**row["permission"], "denied": "current"}),
        ("kernel_replacement", {**row["kernel_replacement"], "result": "unchecked"}),
        ("kernel_replacement", {**row["kernel_replacement"], "artifact": "unknown"}),
        ("mixed_build", {"code": "configuration_mismatch", "stage": "journal"}),
        ("new_artifact", row["old_artifact"]),
        ("partial", row["final"]),
        ("ack", 19),
        ("history_matching", False),
        ("rollback", {}),
        ("obligations", {"simulation": {}}),
    ]:
        with pytest.raises(AssertionError):
            verify_upgrade({**row, field: value}, stage, results["version"], results["orders"])


def test_guest_must_keep_consumption_and_reject_the_old_sender():
    guest = read(REVIEW / "guest.json")
    version = guest["version"]
    for phase, name, value in [
        ("after_loss", "resends", 1),
        ("before_loss", "consumed", False),
        ("after_loss", "available", 10),
        ("after_loss", "epoch", 1),
    ]:
        changed = deepcopy(guest)
        changed["witness"][phase][name] = value
        with pytest.raises(AssertionError):
            check_guest.validate(changed, version)
    with pytest.raises(AssertionError):
        check_guest.validate(guest, {**version, "commit": "1" * 40})


@pytest.mark.parametrize(
    "field,changed", [("unchanged", False), ("new_rows", 1), ("withheld", 3), ("orders", ["O"])]
)
def test_damaged_sources_never_publish_partial_work(archive, field, changed):
    rows = deepcopy(archive["matrix"])
    matrix = next(r for r in rows if r["stage"] == "matrix")
    row = matrix["source_recovery"][0]
    assert row[field] != changed
    row[field] = changed
    with pytest.raises(AssertionError):
        check_matrix(archive, rows)


@pytest.mark.parametrize(
    "defect", ["extra_row", "admitted", "missing_case", "changed_rate", "order"]
)
def test_disjoint_history_must_refuse_the_clock_before_pinning_a_row(archive, defect):
    rows = deepcopy(archive["matrix"])
    matrix = next(r for r in rows if r["stage"] == "matrix")
    history = matrix["source_windows"]
    conflict = next(r for r in history["checks"] if r[1] == "source_conflict")
    match defect:
        case "extra_row":
            conflict[2] += 1
        case "admitted":
            conflict[1] = "complete"
        case "missing_case":
            history["checks"].pop()
        case "changed_rate":
            history["restored"] = [1, 3]
        case "order":
            history["orders"].append("O")
    with pytest.raises(AssertionError):
        check_matrix(archive, rows)


def test_moving_one_ack_or_a_forecast_input_invalidates_installed_results(archive):
    rows = archive["matrix"]
    copied = deepcopy(next(r for r in rows if r["stage"] == "positions"))
    copied["relative"][2][-1] = -1
    with pytest.raises(AssertionError):
        product_evidence.timeline(copied)
    replaced = deepcopy(rows)
    forecast = next(r for r in replaced if r["stage"] == "forecast")
    forecast["chain"]["fit"]["progress"]["trace"]["input"]["quotes"][-1][3] += 1
    with pytest.raises(AssertionError):
        check_matrix(archive, replaced)


@pytest.mark.parametrize(
    "path,value",
    [
        (("data", 12, "n"), 12),
        (("history", "transferred_resume", "allowed"), True),
        (("history", "stopped", "account", 2), 0),
        (("crashes", 0, "off", "allowed"), True),
        (("after", "ledger", "can_reserve"), True),
        (("after", "ledger", "outstanding"), {}),
        (("final_account", "links", 1, "late"), False),
        (("final_account", "ledger", "by_owner", "A", 1), -400),
    ],
)
def test_transfer_rejects_lost_reservations_or_spurious_permissions(archive, path, value):
    flow = deepcopy(archive["flow"])
    node = flow
    for field in path[:-1]:
        node = node[field]
    assert node[path[-1]] != value
    node[path[-1]] = value
    with pytest.raises(AssertionError):
        product_flow.verify(flow)


def test_all_interruption_points_and_no_resends_are_required():
    lost = read(REVIEW / "load/process.json")
    with pytest.raises(AssertionError):
        load_evidence.interrupt({**lost, "process": lost["process"][:-1]})
    lost["process"][1]["resends"] = 1
    with pytest.raises(AssertionError):
        load_evidence.interrupt(lost)


@pytest.mark.parametrize("order", ["first", "reverse"])
def test_replay_the_retained_prices_with_the_current_planner(order, kernel_path):
    folder = REVIEW / "load" / order
    meta = read(folder / "manifest.json")
    observed = read(folder / "placement.json")
    with Kernel(kernel_path) as kernel:
        for entry in observed["policies"]:
            k = entry["k"]
            prices = table(observed["usage"], meta, k, entry["spikes"])
            command = controller(
                prices, k=k, h=entry["h"], margin=meta["margin_ns"], rank=entry["rank"]
            )
            decision = kernel("selectPlan", **command)
            assert decision["selected"] == entry["selected"]
            assert decision["refused"] == entry["refused"]


def test_a_missing_measurement_does_not_qualify_or_count_as_a_miss():
    trial = dict(
        inputs=20, commands=1, over=0, max_waiting=3, roles=dict(A=dict(sent=1)), recovered=None
    )
    cases = {
        "other": dict(trial, internal=None),
        "slow": dict(trial, internal=False, recovered=True),
        "fast": dict(trial, internal=True),
    }
    summary = execution_cases(cases)
    assert summary["internal"] == dict(passed=1, failed=1, unassessed=1)
    assert summary["queue"] == dict(above_limit=0, peak=3, recovery_checked=1, recovery_passed=1)
    cases["fast"]["commands"] = 2
    with pytest.raises(AssertionError):
        execution_cases(cases)


@pytest.mark.parametrize(
    "change",
    [
        "other_graph",
        "relaxed_budget",
        "other_project",
        "missing_reason",
        "host_granted",
        "same_run",
    ],
)
def test_holds_require_the_same_graph_and_the_requested_scope(change):
    raw = json.loads(gzip.decompress((REVIEW / "campaign/raw.json.gz").read_bytes()))
    assert refusals(raw)["limit"] == ["unmatched_scope"]
    holder = next(iter(raw["trials"].values()))["held"]
    binding = holder["limit"]["binding"]
    match change:
        case "other_graph":
            binding["graph"] = "0" * 64
        case "relaxed_budget":
            binding["load"]["budget_us"] = None
        case "other_project":
            binding["project"] = "another"
        case "missing_reason":
            holder["limit"]["reasons"] = []
        case "host_granted":
            holder["host"]["reasons"] = []
        case "same_run":
            binding["run"] = holder["host"]["binding"]["run"]
    with pytest.raises(AssertionError):
        refusals(raw)


@pytest.mark.parametrize(
    "change", ["release", "lost_receipt", "changed_run", "stale_result", "lost_point", "restart"]
)
def test_a_failed_write_and_each_recovery_are_observable(archive, change):
    rows = deepcopy(archive["matrix"])
    observations = next(r for r in rows if r["stage"] == "matrix")["confirmations"]
    match change:
        case "release":
            observations["skip_point"][0]["state"] = "complete"
        case "lost_receipt":
            observations["skip_result"][0]["receipt_count"] = 0
        case "changed_run":
            observations["skip_confirmation"][1]["run"] = "new-run"
        case "stale_result":
            observations["change_confirmation"][0]["reference"]["digest"] = "0" * 64
        case "lost_point":
            observations["change_point"][2]["points"] -= 1
        case "restart":
            observations["change_outcome"].pop()
    with pytest.raises((AssertionError, ValueError)):
        check_matrix(archive, rows)


@pytest.mark.parametrize(
    "change", ["parent", "point", "restarted", "commit", "receipt", "order", "reason", "revision"]
)
def test_a_failed_append_preserves_the_parent_and_prior_commits(archive, change):
    rows = deepcopy(archive["matrix"])
    trials = next(r for r in rows if r["stage"] == "matrix")["lineage"]
    forecast = trials["forecast/change_parent"]
    grade = trials["grade/lose_prior_confirmation"]["rows"]
    match change:
        case "parent":
            forecast["rows"][0]["previous_unchanged"] = False
        case "point":
            trials["grade/change_prior_point"]["rows"][0]["points"] -= 1
        case "restarted":
            grade.pop()
        case "commit":
            grade[0]["reference"] = None
        case "receipt":
            grade[2]["run"] = forecast["rows"][0]["run"]
        case "order":
            grade[-1]["orders"] = 1
        case "reason":
            forecast["rows"][0]["held_stage"] = "accepted"
        case "revision":
            forecast["other_revision"] = "recovery_required"
    with pytest.raises((AssertionError, ValueError)):
        check_matrix(archive, rows)


@pytest.mark.parametrize("matrix", range(4))
@pytest.mark.parametrize("change", ["parent", "rejected", "accepted", "identity", "order", "writes"])
def test_existing_and_new_receipts_wait_for_the_same_ancestors(archive, matrix, change):
    rows = deepcopy(archive["matrix"])
    tests = [r["parents"] for r in rows if r["stage"] == "matrix"][matrix]
    trial = tests["fit/grade/replace_result"]
    match change:
        case "parent":
            tests.pop("forecast/grade/lose_binding")
        case "rejected":
            trial["fresh"][0] = "prediction_not_allowed"
        case "accepted":
            trial["existing"][-1] = "complete"
        case "identity":
            trial["restored"][-1]["reference"]["run"] = trial["original"]
        case "order":
            trial["restored"][0]["orders"] += 1
        case "writes":
            trial["held_writes"]["reports"] += 1
    with pytest.raises((AssertionError, ValueError)):
        check_matrix(archive, rows)


@pytest.mark.parametrize(
    "change", ["admitted", "stage", "second_run", "effect", "ports", "time", "missing"]
)
def test_sealed_receipts_precede_both_installed_dags(archive, change):
    rows = deepcopy(archive["matrix"])
    record = next(r for r in rows if r["stage"] == "matrix")["receipts"]
    trial = record["trials"]["analyze"]
    match change:
        case "admitted":
            trial["counts"]["runs"][0] = 1
        case "stage":
            record["errors"]["skip_acceptance"]["stage"] = "execute"
        case "second_run":
            trial["counts"]["receipts"][-1] = 2
        case "effect":
            record["changes"]["additional_effects"] = 1
        case "ports":
            record["rows"][0][1] *= -1
        case "time":
            trial["durable_ns"] = 0
        case "missing":
            record["damage"].pop("lose_binding")
    with pytest.raises(AssertionError):
        check_matrix(archive, rows)


@pytest.mark.parametrize(
    "field,value",
    [("stage", "gateway"), ("error", "startup_failed"), ("receipts", [0, 1]), ("next", "")],
)
def test_startup_observations_bind_the_failed_service_and_its_existing_receipts(
    archive, field, value
):
    rows = deepcopy(archive["matrix"])
    record = next(row for row in rows if row["stage"] == "matrix")
    record["startup"]["retained"][field] = value
    with pytest.raises(AssertionError):
        check_matrix(archive, rows)


@pytest.mark.parametrize(
    "fault",
    ["lost", "old_grant", "bad_revision", "wrong_type", "disclosed", "trading", "extra_command"],
)
def test_read_grants_require_confirmation_and_never_restore_old_approval(archive, fault):
    rows = deepcopy(archive["matrix"])
    observed = next(row for row in rows if row["stage"] == "matrix")["permissions"]
    match fault:
        case "lost":
            observed["damage"].pop("lose_decision")
        case "old_grant":
            observed["older_approval"] = True
        case "bad_revision":
            observed["states"][2][1] = 3
        case "wrong_type":
            observed["initial"][1] = True
        case "disclosed":
            observed["denied"]["record"] = "ok"
        case "trading":
            observed["recording"]["trade"] = True
        case "extra_command":
            observed["after_restore"]["extra_commands"] = 1
    with pytest.raises(AssertionError):
        check_matrix(archive, rows)


@pytest.mark.parametrize(
    "change", ["retry", "missing", "error", "stage", "run", "prefix", "extra", "type"]
)
def test_interrupted_reply_is_not_an_answer_or_a_second_attempt(archive, change):
    rows = deepcopy(archive["matrix"])
    trial = next(r for r in rows if r["stage"] == "matrix")["responses"]
    calls = trial["responses"]
    match change:
        case "retry":
            calls["lookup"]["attempts"] = 2
        case "missing":
            del calls["ready"]
        case "error":
            calls["submit"]["error"] = "connection_failed"
        case "stage":
            calls["resume"]["stage"] = "transport"
        case "run":
            trial["recovered"] += "-new"
        case "prefix":
            trial["applied"].pop()
        case "extra":
            trial["extra"]["commands"] += 1
        case "type":
            calls["trace"]["attempts"] = True
    with pytest.raises(AssertionError):
        check_matrix(archive, rows)
