"""Check the recorded installation, four client/mode combinations and custody transfer.

Every derived figure comes from one installation. Evidence for throughput,
kernel portability and historical upgrades has its own observation boundary.
"""

from __future__ import annotations
from collections import Counter
from itertools import product

from . import (
    confirmation_checks,
    forecast_checks,
    forecast_repair,
    forecast_windows,
    permission_checks,
    receipt_checks,
    response_checks,
    startup_checks,
    study_append,
    study_lineage,
)
from .campaign_cases import WANT
from .campaign_trial import SDKS, MODES
from .dispatch_cases import case
from .latency_metrics import distribution
from .mode_checks import EXPECTED
from .product_flow import verify as verify_flow
from .sdk_conformance import D1, SAMPLE, market_plans, market_results


def timeline(record: dict):
    columns = [
        "n",
        "event_ms",
        "accepted_ns",
        "durable_ns",
        "query_ns",
        "delivered_ns",
        "applied_ns",
        "ack_ns",
    ]
    assert record["columns"] == columns and type(record["origin_ns"]) is int
    events = [dict(zip(columns, row, strict=True)) for row in record["relative"]]
    assert [row["n"] for row in events] == D1["applied"]
    assert [row["event_ms"] for row in events] == [q[1] for q in SAMPLE["input"]["quotes"]]
    assert events[0]["accepted_ns"] == 0
    assert all(row[a] <= row[b] for row in events for a, b in EXPECTED["causal_edges"])
    delays = {
        key: distribution([row[key + "_ns"] - row["accepted_ns"] for row in events])
        for key in ["durable", "query", "delivered", "applied", "ack"]
    }

    # Upper bound at equal timestamps. We lack a single cross-service order.
    def backlog(until):
        changes = sorted(
            (r[k], priority, v)
            for r in events
            for k, priority, v in [("accepted_ns", 0, 1), (until, 1, -1)]
        )
        peak = pending = 0
        for _, _, delta in changes:
            pending += delta
            peak = max(peak, pending)
            assert pending >= 0
        assert pending == 0
        return peak

    return dict(
        rows=len(events),
        peak_to_application=backlog("applied_ns"),
        peak_to_ack=backlog("ack_ns"),
        last_ack_ns=max(r["ack_ns"] for r in events),
        latency_ns=delays,
    )


def one(rows, stage, **where):
    (row,) = (r for r in rows if r["stage"] == stage and all(r[k] == v for k, v in where.items()))
    return row


def pair(rows, artifact, sdk, mode):
    def get(stage):
        return one(rows, stage, sdk=sdk, mode=mode)

    submit = get("two_submissions")
    assert submit["last_applied"] == len(D1["applied"])
    assert submit["duplicate"] == D1["duplicates"] and submit["averages"] == 18
    assert submit["first_mean_ms"] > 0 and submit["error_ms"] >= 0
    assert get("operator_checks")["cases"] == dict(D3=25, D4=4, D5=6)
    forecast_checks.verify(get("forecast"), artifact)
    strategy = get("strategy")
    assert strategy["definitions"] == ["A", "B", "B1", "M", "registered"]
    assert strategy["negative"] == 13 and strategy["restart"] == 1
    sequence = get("positions")
    assert sequence["deadline"] == "unspecified"
    normal = get("campaign")
    assert normal["scenario"] == "normal" and normal["summary"] == WANT["normal"]
    assert (
        normal["first_difference"] is None
        and normal["observations"]["A"] == normal["observations"]["B"]
    )
    assert artifact == normal["artifact"] == sequence["artifact"] == strategy["artifact"]
    recovery = get("recovery")
    assert recovery["transport_loss"] and recovery["pinned"] and recovery["ambiguous"]
    assert [
        recovery[k]
        for k in ("history_gap", "conflict", "gap", "withheld_ack", "after", "subscriptions")
    ] == [12, 13, 14, 13, 20, 1]
    assert recovery["restarted"] == ["gateway", "dag", "events"]
    flow = get("continuous")
    info = get("matrix")
    forecast_repair.verify(info["source_recovery"])
    forecast_windows.verify(info["source_windows"])
    confirmation_checks.verify(info["confirmations"])
    study_append.verify(info["lineage"])
    study_lineage.verify(info["parents"])
    receipt_checks.verify(info["receipts"])
    permission_checks.verify(info["permissions"])
    response_checks.verify(info["responses"])
    startup_checks.verify(info["startup"])
    assert info["skipped"] == [] and info["ownership"] == EXPECTED["actions"]
    assert 0 <= flow["initially_published"] <= flow["before_analysis"] <= flow["applied"] == 20
    assert 1 <= flow["boundary"] == info["continuous_boundary"] <= 20
    assert 0 < flow["first_ms"] <= flow["complete_ms"]
    storage = get("continuous_storage")
    assert storage["late"] == storage["stored_after"] == storage["published_after"] == 20
    assert storage["boundary"] == 6 and 8 <= storage["published_before"] <= 20
    return dict(
        boot_ms=sequence["boot_ms"],
        first_mean_ms=submit["first_mean_ms"],
        error_ms=submit["error_ms"],
        reopen_ms=info["reopen_ms"],
        ack_recovery_ms=info["ack_recovery_ms"],
        continuous_ms=flow["complete_ms"],
        boundary=flow["boundary"],
        disk=sequence["disk"],
        series=timeline(sequence),
        source_recovery=info["source_recovery"],
        source_windows=info["source_windows"],
        confirmations=info["confirmations"],
        lineage=info["lineage"],
        parents=info["parents"],
        receipts=info["receipts"],
        permissions=info["permissions"],
        responses=info["responses"],
        startup=info["startup"],
    )


def extended_matrix(rows):
    """Validate each additional installed path against contract inputs, not its peers."""
    _, expected = case("campaign_consistency")
    for sdk, mode in product(SDKS, MODES):
        receipt = one(rows, "valuation", sdk=sdk, mode=mode)
        assert receipt["summary"] == expected["balance"] + expected["net_nav"]["rise"]
        assert receipt["source"] == expected["position"]
        assert receipt["applied"] == expected["applied"]
    observations = market_results(market_plans())
    for sdk, path in [*product(SDKS, ("local", "connect")), ("qmtl-client", "connect")]:
        assert one(rows, "typed_market", sdk=sdk, path=path) == dict(
            stage="typed_market", sdk=sdk, path=path, **observations
        )


def installed(rows, artifact, version):
    assert rows[0]["stage"] == "install" and rows[-1] == {"stage": "passed"}
    required = {
        **dict.fromkeys(["install", "passed", "equivalence", "external_ownership"], 1),
        **dict.fromkeys(["external_errors", "dedicated", "cancel", "guide", "async_cleanup"], 2),
        **dict.fromkeys(
            [
                "operator_checks",
                "strategy",
                "positions",
                "campaign",
                "continuous",
                "continuous_storage",
                "matrix",
                "typed_paper",
                "forecast",
                "typed_forecast",
                "example",
            ],
            4,
        ),
        "two_submissions": 7,
        "recovery": 6,
    }
    assert type(version) is int and version in (1, 2)
    if version == 2:
        required.update(valuation=4, typed_market=5)
    assert Counter(r["stage"] for r in rows) == required
    if version == 2:
        extended_matrix(rows)
    assert rows[0]["dependency_cache"] == "registry_only"
    assert one(rows, "equivalence") == dict(stage="equivalence", deadline="unspecified", pairs=4)
    assert all(
        one(rows, "external_ownership")[key] for key in ("same_application", "unchanged_processes")
    )
    forecast_checks.check_chain(one(rows, "external_ownership")["study"], artifact)
    crossing = one(rows, "two_submissions", purpose="cross_language")
    assert (
        crossing["sdk"] == "qmtl"
        and crossing["mode"] == "distributed"
        and crossing["last_applied"] == 20
    )
    extra = {}
    for sdk in SDKS:
        record = one(rows, "dedicated", sdk=sdk)
        assert record["ownership"] == EXPECTED["actions"] and record["mode"] == "pseudo-distributed"
        assert record["artifact"] == artifact
        previous = one(rows, "two_submissions", sdk=sdk, purpose="dedicated")
        recovery = one(rows, "recovery", sdk=sdk, purpose="dedicated")
        assert recovery["after"] == 20 and recovery["subscriptions"] == 1 and recovery["transport_loss"]
        assert previous["last_applied"] == 20 and previous["duplicate"] == D1["duplicates"]
        extra[sdk] = dict(
            relocate_ms=record["relocate_ms"],
            reopen_ms=record["reopen_ms"],
            series=timeline(record),
        )
    assert set(extra) == set(SDKS)
    for sdk in SDKS:
        lifetime = one(rows, "async_cleanup", sdk=sdk)
        assert lifetime["trade"] is False and lifetime["artifact"] == artifact
        assert lifetime["cancellations"] == (2 if sdk == "qmtl" else 1)
        assert lifetime["implicit"] and lifetime["reopened"]
        guide = one(rows, "guide", sdk=sdk)
        assert guide["operations"] == ["demo", "lookup", "resume", "trace"] and guide["languages"] == [
            "ko",
            "en",
        ]
        lifetime = one(rows, "cancel", sdk=sdk)
        assert lifetime["during_start"] and lifetime["after_ready"]
        rejected = one(rows, "external_errors", sdk=sdk)
        assert rejected["local_owners"] == 0 and rejected["errors"] == [
            "configuration_mismatch",
            "unauthorized",
            "unauthorized",
            "unsupported_capability",
            "connection_failed",
            "connection_failed",
            "invalid_configuration",
        ]
        for path in ["local", "connect"]:
            typed = one(rows, "typed_forecast", sdk=sdk, path=path)
            assert typed["artifact"] == artifact
            forecast_checks.check_chain(typed["chain"], artifact)
            ticks = one(rows, "typed_paper", sdk=sdk, path=path)["elapsed_us"]
            assert len(ticks) == 4 and ticks == sorted(ticks)
    for label in ["python-sync", "python-async", "rust-sync", "rust-async"]:
        assert one(rows, "example", path=label)["applied"] == 20
    main = [row for row in rows if row.get("purpose", "matrix") == "matrix"]
    pairs = {f"{sdk}/{mode}": pair(main, artifact, sdk, mode) for sdk, mode in product(SDKS, MODES)}
    return pairs, extra


def summarize(raw, campaign):
    assert not raw["version"]["modified"]
    assert (
        campaign["version"] == raw["version"] and campaign["raw_sha256"] == raw["campaign_sha256"]
    )
    version = raw["version"]
    assert len(version["commit"]) == 40
    artifact = version["artifact"]
    assert len(artifact) == 64 and len(version["sha256"]["qmtl-kernel"]) == 64
    assert all(len(sha) == 64 for sha in version["sha256"].values())
    # A new capture cannot be relabelled as the historical M7 matrix.
    marks = {"market_data.py", "qmtl-market", "campaign_consistency.json", "market_data.json"}
    assert marks.intersection(version["sha256"]) == (marks if raw["format"] == 2 else set())
    pairs, extra = installed(raw["matrix"], artifact, raw["format"])
    assert len(raw["first"]) == len(SDKS)
    clocks = {}
    for sdk in SDKS:
        clock = one(raw["first"], "installation_clock", sdk=sdk)
        assert clock["artifact"] == artifact and clock["diagnosis"] == ["admit", "forbidden"]
        assert 0 < clock["installed_ms"] < clock["first_mean_ms"] <= clock["first_diagnosis_ms"]
        clocks[sdk] = {k: v for k, v in clock.items() if k.endswith("_ms")}
    flow = raw["flow"]
    assert flow["artifact"] == artifact
    verify_flow(flow)
    return dict(
        version=version,
        clocks_ms=clocks,
        pairs=pairs,
        dedicated=extra,
        recovery_ms={
            **{r["role"]: r["elapsed_ms"] for r in flow["crashes"]},
            "custody": flow["transfer_ms"],
        },
        orders={key: flow["history"][key]["account"] for key in ("recorded", "stopped", "late")},
        campaign_sha256=raw["campaign_sha256"],
        external_orders=0,
        deadline="unspecified",
        eligible_live=False,
        host_loss_verified=False,
    )
