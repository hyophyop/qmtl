"""Reconcile the installed SDK, journal migration, load and guest evidence for M7.

Rechecking retained files is offline. With --compare-source compare the product
and the capture programs in this checkout to the originally measured inputs.
"""

from __future__ import annotations

import argparse
import gzip
from hashlib import sha256
from io import BytesIO
from itertools import product
import json
from pathlib import Path
import subprocess
import tarfile
from typing import NamedTuple

from . import check_guest, load_evidence, product_trial, recording_cost, repeat_cost, study_cost
from .campaign_trial import checksum
from .latency_io import digest, wire
from .latency_report import unpack
from .placement_trial import LOCAL
from .sdk_conformance import ROOT, emit
from .upgrade_trial import BASELINES

REVIEW = ROOT / "verification/m7-product"
REVISION = "2a6bd65b98c34c6dfc2ad8209e11af9447f3781b"
MANIFEST_SHA256 = "f28bf0c73c4eff5ce54dfa001d1cf4937dbd12151913725582633db9558098cb"
TARGET = 7
ROLES = ("world", "events", "dag", "gateway")
SOURCES = (
    "app",
    "core",
    "python",
    "rust",
    "scripts",
    # The verifier pins this manifest. The same exclusion applies to both Git views.
    ":(exclude)scripts/verify_product.py",
    "contracts",
    "examples",
    "qmtl-core.cabal",
    "cabal.project",
    "cabal.project.freeze",
    "pyproject.toml",
    "uv.lock",
    *(
        f"verification/m5-latency/{segment}/manifest.json"
        for segments in load_evidence.VOLUMES.values()
        for segment in segments
    ),
    "verification/market_channels.json",
    "verification/m7-market.json",
    "docs/ko/getting_started.md",
    "docs/en/getting_started.md",
)


def unique_fields(pairs: list[tuple[str, object]]) -> dict[str, object]:
    fields = dict(pairs)
    if len(fields) != len(pairs):
        raise ValueError("Duplicate field in evidence")
    return fields


def read(path: Path):
    return json.loads(path.read_bytes(), object_pairs_hook=unique_fields)


def valid_digest(value: str):
    return len(value) == 64 and all(c in "0123456789abcdef" for c in value)


def source_files(root: Path = ROOT):
    """Read the measured paths as they exist on disk, including new source files."""
    files = (
        subprocess.check_output(
            ["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard", "--", *SOURCES],
            cwd=root,
        )
        .decode()
        .split("\0")
    )
    return {
        p: checksum(root / p)
        for p in files
        if p and (root / p).is_file()
    }


def changed_sources(previous: dict[str, str], current: dict[str, str]) -> list[str]:
    """A measured input may change, appear or disappear."""
    return sorted(k for k in current.keys() | previous.keys() if current.get(k) != previous.get(k))


def measured_files():
    """Resolve the exact measured blob set once from a repository with history."""
    snapshot = subprocess.check_output(
        ["git", "archive", "--format=tar", REVISION, "--", *SOURCES], cwd=ROOT
    )
    with tarfile.open(fileobj=BytesIO(snapshot)) as archive:
        return {
            item.name: sha256(archive.extractfile(item).read()).hexdigest()
            for item in archive
            if item.isfile()
        }


def verify_upgrade(row, stage, version, orders):
    base, schema = BASELINES[stage]
    assert row["origin"] == stage and row["baseline"] == base
    assert (
        row["revision"] == version["commit"] and row["kernel"] == version["sha256"]["qmtl-kernel"]
    )
    assert row["new_artifact"] == version["artifact"]
    assert valid_digest(row["old_artifact"]) and row["old_artifact"] != row["new_artifact"]
    assert valid_digest(row["baseline_kernel"])
    swap = row["kernel_replacement"]
    identical = row["baseline_kernel"] == row["kernel"]
    assert valid_digest(swap["artifact"])
    assert (swap["artifact"] == row["new_artifact"]) is identical
    assert swap["result"] == ("identical" if identical else "refused")
    revoked = dict(read=False, version=2)
    assert row["permission"] == dict(
        revoked=revoked,
        denied="read_revoked",
        repeated=revoked,
        restored=dict(read=True, version=3),
    )
    assert row["before"] == dict.fromkeys(ROLES, schema)
    assert row["partial"] == dict(world=TARGET, events=TARGET, dag=schema, gateway=schema)
    assert row["final"] == dict.fromkeys(ROLES, TARGET)
    assert row["generations"] == [1, 3]
    assert row["mixed_build"] == dict(code="configuration_mismatch", stage="artifact")
    assert row["partial_rollback"] == dict(reason="configuration_mismatch", stage="world")
    assert row["rollback"] == dict(
        reason="configuration_mismatch", stage="world" if schema == 2 else "schema"
    )
    assert row["receipt_matching"] and row["history_matching"] and row["trade"] is False
    assert row["interrupted_after_us"] > 0 and row["restored_us"] > 0
    assert row["applied"] == row["ack"] == 20
    expected = {}
    if schema >= 3:
        expected["simulation"] = dict(
            before_withdrawal="artifact_mismatch",
            post_stop="artifact_mismatch",
            receipt_matching=True,
            orders=1,
            reserved=1,
            extra_commands=0,
        )
    if schema >= 4:
        expected["campaign"] = dict(
            initial="artifact_mismatch",
            proof_matching=True,
            receipt_matching=True,
            after_stop=orders["stopped"],
            after_late_notice=orders["late"],
            extra_commands=0,
        )
        expected["statement"] = dict(
            can_reserve=False, first_batch_matching=True, revision=2, unassigned={"U0": 1}
        )
    if schema >= 5:
        expected["study"] = dict(
            receipts=3, matching_references=True, rate=[2, 3], error=[1, 9], orders=0
        )
    assert row["obligations"] == expected


def execution_cases(cases: dict):
    """One input may fan out. Never pool distinct paths or role denominators."""
    trials = list(cases.values())
    tested = [t for t in trials if t["internal"] is not None]
    recovered = [t["recovered"] for t in trials if t["recovered"] is not None]
    checked = sum(t["commands"] for t in trials)
    assert checked == sum(r["sent"] for t in trials for r in t["roles"].values())
    return dict(
        runs=len(trials),
        inputs=sum(t["inputs"] for t in trials),
        commands=checked,
        internal=dict(
            passed=sum(t["internal"] is True for t in tested),
            failed=sum(t["internal"] is False for t in tested),
            unassessed=len(trials) - len(tested),
        ),
        queue=dict(
            above_limit=sum(t["over"] for t in trials),
            peak=max(t["max_waiting"] for t in trials),
            recovery_passed=sum(recovered),
            recovery_checked=len(recovered),
        ),
    )


def placement_outcomes(manifest: dict, plans: dict, baseline: dict) -> dict:
    """A repeated policy cannot stand in for one missing comparison."""
    for key in (
        "K", "training", "future", "window_inputs", "margin_ns", "residence", "fraction", "rates_ns"
    ):
        if wire(manifest[key]) != wire(baseline[key]):
            raise ValueError(f"Different placement comparison: {key}")
    begin, end = baseline["future"]
    horizons = (end - begin, baseline["residence"])
    ranks = (None, baseline["fraction"])
    remaining = {wire(key) for key in product(baseline["K"], horizons, (0, 1, 2), ranks)}
    choices = dict(hold=0, keep=0, prepare=0)
    positive = late = 0
    for entry in plans["policies"]:
        key = (entry["k"], entry["h"], entry["spikes"], entry["rank"])
        identity = wire(key)
        if identity not in remaining:
            raise ValueError(f"Unexpected or repeated placement policy: {key}")
        remaining.remove(identity)
        outcome = future_outcome(entry, plans["usage"], begin, end)
        choices[entry["selected"]["kind"]] += 1
        if outcome is not None:
            late += outcome.late
            positive += outcome.net_ns > 0
    if remaining:
        raise ValueError("Missing placement policies")
    return dict(**choices, positive=positive, late=late)


class Realized(NamedTuple):
    late: bool
    net_ns: int


def future_outcome(entry: dict, runs: dict, begin: int, end: int) -> Realized | None:
    """Charge only the selected A+B windows. A alone has its own control."""
    search = entry["search_ns"]
    if type(search) is not int or search < 0:
        raise ValueError("Invalid placement search time")
    selected = entry["selected"]
    inputs = {"k", "h", "spikes", "rank", "search_ns", "selected", "refused"}
    reported = {k: v for k, v in entry.items() if k not in inputs}
    if selected["kind"] == "hold":
        expected = dict(switches=0, paired_net_ns=None, violations=None)
        if "layout" in selected or wire(reported) != wire(expected):
            raise ValueError("A held placement has no realized costs or misses")
        return None

    layout = selected["layout"]
    if layout not in LOCAL:
        raise ValueError("No paired measurement for this layout")
    switch = layout != "LL"
    assert selected["kind"] == ("prepare" if switch else "keep")
    stop = begin + entry["h"]
    windows = runs[layout]["windows"][begin:stop]
    control = runs["LL"]["windows"][begin:stop]
    assert len(windows) == len(control) == entry["h"]
    matched = sum(w["cost"] for w in control) - sum(w["cost"] for w in windows)
    setup = runs[layout]["setup"] if switch else 0
    net = matched - setup - search
    misses = {role: sum(w["misses"][role] for w in windows) for role in ("A", "B")}
    waiting = sum(w["queue_misses"] for w in windows)
    departure = None
    if stop < end:
        alone = runs["one"]["windows"][stop:end]
        assert len(alone) == end - stop
        departure = dict(
            remaining=len(alone),
            violations={"A": sum(w["misses"]["A"] for w in alone)},
            reassess="one",
            common_cost_ns=sum(w["cost"] for w in alone),
        )
    expected = dict(
        switches=int(switch),
        extra_setup_ns=setup,
        matched_ns=matched,
        paired_net_ns=net,
        violations=misses,
        queue_misses=waiting,
        exit=departure,
    )
    if wire(reported) != wire(expected):
        raise ValueError("Placement result differs from the measured windows")
    return Realized(bool(waiting or any(misses.values())), net)


def placement_review(folder: Path) -> dict:
    baseline = read(ROOT / "verification/m5-latency/market-placement/manifest.json")
    return {
        order: placement_outcomes(
            read(folder / order / "manifest.json"),
            read(folder / order / "placement.json"),
            baseline,
        )
        for order in ("first", "reverse")
    }


def refusals(raw: dict):
    """A denial can explain this graph only under the recorded plan and load."""
    expected = {
        "limit": ({"budget_us": 5000}, ["unmatched_scope"]),
        "host": ({"failure": "host"}, ["unmatched_scope", "unverified_host"]),
    }
    controls = raw["trials"]
    assert len(controls) == 8
    for trial in controls.values():
        original = trial["reports"]["A"]["binding"]
        assert original["artifact"] == raw["version"]["artifact"]
        assert original["slot"] == "A" and original["placement"] == "local"
        assert original["load"]["failure"] == "process" and original["load"]["budget_us"] is None
        assert trial["held"].keys() == expected.keys()
        seen = {original["run"]}
        for slot, (change, reasons) in expected.items():
            item = trial["held"][slot]
            binding = item["binding"]
            assert binding["run"] not in seen and valid_digest(binding["assessment"])
            seen.add(binding["run"])
            assert binding == {
                **original,
                "slot": slot,
                "run": binding["run"],
                "assessment": binding["assessment"],
                "load": {**original["load"], **change},
            }
            assert item["reasons"] == reasons
    return {slot: reasons for slot, (_, reasons) in expected.items()}


def scoped_ledger(result: dict):
    ledger = result["ledger"]
    return dict(
        first_difference=result["first_difference"],
        cash=ledger["book"][0],
        position=ledger["book"][1],
        marked=ledger["nav"],
        outstanding_statement=result["statement"]["outstanding"],
    )


def scope(product: dict, load: dict, campaign: dict, guest: dict):
    recorded = load["actions"]["actions.json.gz"]["full"]
    pairs = product["pairs"]

    def cases(field: str):
        for key, pair in pairs.items():
            yield key, pair[field]

    assert len({row["next"] for _, trials in cases("startup") for row in trials.values()}) == 1
    return dict(
        rollout="research_and_recording",
        external_orders=product["external_orders"],
        required_latency="unqualified",
        guided_deadline=product["deadline"],
        eligible_live=product["eligible_live"],
        physical_host_loss=product["host_loss_verified"],
        custody_and_service_recovery_ms=product["recovery_ms"],
        withheld_writes=dict(
            recording=len(load["confirmations"]),
            studies={k: len(trials) for k, trials in cases("confirmations")},
            lineage={k: len(trials) for k, trials in cases("lineage")},
            parents={k: len(trials) for k, trials in cases("parents")},
        ),
        startup={
            key: {
                stage: dict(
                    error=trial["error"], service=trial["stage"], receipts=trial["receipts"]
                )
                for stage, trial in trials.items()
            }
            for key, trials in cases("startup")
        },
        responses={
            k: dict(
                operations=p["responses"],
                same_run=p["same_run"],
                applied=len(p["applied"]),
                extra=p["extra"],
            )
            for k, p in cases("responses")
        },
        permissions={
            k: dict(
                first_write_failures=len(p["errors"]),
                later_damage=len(p["damage"]),
                denied=len(p["denied"]),
                states=p["states"],
                older_approval=p["older_approval"],
                recording=p["recording"],
                **p["after_restore"],
            )
            for k, p in cases("permissions")
        },
        receipts={
            k: dict(
                first_write_failures=len(receipts["errors"]),
                later_damage=len(receipts["damage"]),
                first_three=receipts["rows"],
                **receipts["changes"],
            )
            for k, receipts in cases("receipts")
        },
        source_faults={k: len(trials) for k, trials in cases("source_recovery")},
        source_windows={
            k: dict(
                joined=sum(r[1] == "complete" for r in windows["checks"]),
                refused=sum(r[1] == "source_conflict" for r in windows["checks"]),
                score_after_refusal=windows["restored"],
                error_after_refusal=windows["grade"],
            )
            for k, windows in cases("source_windows")
        },
        custody_transfer={
            key: dict(
                zip(
                    ("orders", "fills", "reserved", "cash", "position", "fees", "net", "marked"),
                    values,
                    strict=True,
                )
            )
            for key, values in product["orders"].items()
        },
        campaigns={k: scoped_ledger(v) for k, v in campaign["paired"].items()},
        guest_reconnect_ms={
            r["sdk"]: r["reconnect_ms"] for r in guest["stages"] if r["stage"] == "remote"
        },
        series={k: series["rows"] for k, series in cases("series")},
        installations=product["clocks_ms"],
        kernel={part: execution_cases(trials) for part, trials in load["cases"].items()},
        account_required_ns={sink: groups["required"] for sink, groups in recorded.items()},
        interruption=load["dispatch"],
    )


def paired_cost(cost: dict, version: dict):
    """Pin the measured runtime to the one used by the installed product."""
    newer = cost["candidate"]
    assert newer["revision"] == version["commit"]
    assert newer["kernel"] == version["sha256"]["qmtl-kernel"]
    assert newer["artifact"] == version["artifact"]

    def measured(record, names):
        return {key: record[key] for key in names}

    return {
        build: dict(
            recording=measured(cost[build], ("pipe", "event_ns", "drain_ns", "verified_ns")),
            study=measured(cost["study"][build], ("body", "admissions", "call_ns", "drain_ns")),
        )
        for build in recording_cost.BUILDS
    }


def study_tail(sessions: list[dict], cost: dict, previous: list[dict]) -> dict:
    """Keep the 32 new starts independent of the first pair and the eight reruns."""
    if len(sessions) != 32:
        raise ValueError("expected 32 additional pairs")
    projects = set()
    for sample in (*previous, *sessions):
        current = repeat_cost.session_projects(sample)
        if current & projects:
            raise ValueError("reused project across study samples")
        projects.update(current)

    # Recheck every ABBA cycle and both HTTP links with the original verifier.
    groups = []
    prior = previous[-1]
    for start in range(0, len(sessions), repeat_cost.PAIRS):
        group = sessions[start : start + repeat_cost.PAIRS]
        groups.append(repeat_cost.repeated_studies(group, cost, prior))
        prior = group[-1]

    # Pool physical intervals. Only the counts of lower paired quantiles add up.
    blocks = [block for sample in sessions for block in sample["blocks"]]
    loads = [block["load"][0] for block in blocks]
    pooled = {}
    for build in recording_cost.BUILDS:
        metrics = study_cost.metrics([b["times"] for b in blocks if b["build"] == build])
        pooled[build] = dict(
            call_ns=metrics["call_ns"], drain_ns=metrics["drain_ns"], **metrics["operations"]
        )
    return dict(
        sessions=len(sessions),
        load=[min(loads), max(loads)],
        intervals={
            key: dict(
                base=value,
                candidate=pooled["candidate"][key],
                lower={
                    q: sum(g["intervals"][key]["lower"][q] for g in groups)
                    for q in ("p50", "p99")
                },
            )
            for key, value in pooled["base"].items()
        },
    )


def replay_identity(run: dict) -> bytes:
    """Only relative arrival times and the observable effects must repeat across builds."""
    samples = run["samples"]
    start = samples[0]["schedule"]

    def effects(c):
        return c["consumer"], c["proof_bytes"], [w["bytes"] for w in c["writes"]]

    inputs = [
        (s["i"], s["schedule"] - start, s["input_bytes"], list(map(effects, s["consumers"])))
        for s in samples
    ]
    cost = run["cost"]
    return wire(
        (
            run["definition"], inputs, run["quotes"], run["blocked"],
            run["expected"], run["commands"], run["footer"]["runtime"],
            cost["input_digest"], cost["command_digest"], cost["proof_digest"],
        )
    )


def check_timeline(sample: dict, previous: dict | None) -> None:
    """Two consumers can share a freeze. Their decisions and writes are ordered."""
    stamps = [sample[k] for k in ("schedule", "receipt", "relay", "dequeue", "reading", "decode")]
    if previous and (
        sample["receipt"] < previous["receipt"]
        or sample["relay"] < previous["relay"]
        or sample["dequeue"] < previous["end"]
    ):
        raise ValueError(f"Out of order input {sample['i']}")
    for c in sample["consumers"]:
        if type(c["frozen"]) is not int or not sample["decode"] <= c["frozen"] <= c["decision"]:
            raise ValueError("Invalid input freeze")
        stamps.extend(c[k] for k in ("decision", "reservation", "consume", "encode", "log", "sync"))
        for write in c["writes"]:
            stamps.extend(write[k] for k in ("start", "first", "last"))
        stamps.append(c["end"])
    stamps.append(sample["end"])
    if any(type(t) is not int for t in stamps) or stamps != sorted(stamps):
        raise ValueError(f"Invalid stage order at input {sample['i']}")


def verify_replay(control: dict, run: dict) -> None:
    """Both the observed and expected command can be wrong in the same way."""
    if replay_identity(control) != replay_identity(run):
        raise ValueError("Input or outcome differs from M5")
    head, samples, tail = run["header"], run["samples"], run["footer"]
    bounds = [
        head["start"], head["parsed"], head["ready"], tail["begin"],
        samples[0]["schedule"], samples[-1]["end"], tail["end"],
    ]
    if bounds != sorted(bounds) or bounds[-1] - bounds[0] > run["cost"]["process_ns"]:
        raise ValueError("Invalid replay duration")
    for i, sample in enumerate(samples):
        check_timeline(sample, samples[i - 1] if i else None)
    # These two local streams contain only integer, boolean, null and ASCII fields.
    metrics = (head, *samples, tail)
    for label, rows in (("command", run["commands"]), ("metrics", metrics)):
        stream = b"".join(wire(row) + b"\n" for row in rows)
        if (
            len(stream) != run["cost"][label + "_bytes"]
            or digest(stream) != run["cost"][label + "_digest"]
        ):
            raise ValueError(f"Inconsistent {label} bytes")


def verify_replays(directory: Path, sources: dict[str, str]) -> None:
    for group, parts in load_evidence.VOLUMES.items():
        current = directory / group
        measured = read(current / "manifest.json")["cases"]
        for part in parts:
            prior = ROOT / "verification/m5-latency" / part
            manifest = prior / "manifest.json"
            if checksum(manifest) != sources[str(manifest.relative_to(ROOT))]:
                raise ValueError(f"M5 reference changed: {part}")
            for name, baseline in read(manifest)["cases"].items():
                try:
                    info = measured[name]
                    # Only the compressed timing file should have a new fingerprint.
                    if wire({**baseline, "sha256": info["sha256"]}) != wire(info):
                        raise ValueError("Changed replay definition or final positions")
                    verify_replay(unpack(prior, name, baseline), unpack(current, name, info))
                except ValueError as error:
                    raise ValueError(f"{group}/{name}: {error}") from error


def verify_sources(sources: dict[str, str]) -> None:
    """Pin the source set independently of the index even without Git history."""
    manifest = json.dumps(sources, sort_keys=True, separators=(",", ":")).encode()
    if sha256(manifest).hexdigest() != MANIFEST_SHA256:
        raise ValueError("Source manifest does not match " + REVISION)


def document(directory: Path, sources):
    """Each module checks its own observations. Require one shared identity across them."""
    verify_sources(sources)
    product_trial.verify(directory)
    product = read(directory / "observed.json")
    version = product["version"]
    campaign = read(directory / "campaign/observed.json")
    assert campaign["version"] == version
    raw = json.loads(gzip.decompress((directory / "campaign/raw.json.gz").read_bytes()))
    assert raw["version"] == version
    reasons = refusals(raw)
    assert version["commit"] == REVISION and not version["modified"]
    assert all(
        valid_digest(d)
        for d in (*sources.values(), *version["sha256"].values(), version["artifact"])
    )
    for name in [
        "campaign.json",
        "contribution.json",
        "rebalancing.json",
        "world_book.json",
        "forecast.json",
        "confirmation_failures.json",
        "study_append.json",
        "study_lineage.json",
        "receipt_confirmation.json",
        "read_permission.json",
        "startup.json",
        "response_completion.json",
        "kernel_exchange.json",
    ]:
        assert sources["contracts/fixtures/" + name] == version["sha256"][name]
    for name in ["campaign.py", "forecast.py", "strategies.py", "review_form.py"]:
        assert sources["examples/python/" + name] == version["sha256"][name]
    assert sources["scripts/installed_async.py"] == version["sha256"]["installed_async.py"]
    guest = read(directory / "guest.json")
    check_guest.validate(guest, version)
    assert guest["witness"]["host"] == [version[key] for key in ("system", "release", "arch")]
    clock = guest["witness"]["elapsed_ns"]
    assert len(clock) == 5 and min(clock) > 0
    for stage in BASELINES:
        row = read(directory / "upgrade" / (stage + ".json"))
        verify_upgrade(row, stage, version, product["orders"])
    verify_replays(directory / "load", sources)
    load = load_evidence.verify(directory / "load")
    assert load["version"] == version
    assert {k: len(v) for k, v in load["cases"].items()} == dict(first=36, reverse=17, operation=8)
    cost = recording_cost.verify(directory / "cost")
    paired = paired_cost(cost, version)
    additional = repeat_cost.comparisons(directory / "cost", cost)
    tail = study_tail(
        repeat_cost.read(directory / "cost/tail.json.gz"),
        cost,
        [
            repeat_cost.read(directory / "cost/raw.json.gz")["study"],
            *repeat_cost.read(directory / "cost/repeat.json.gz"),
        ],
    )
    paths = (
        "observed.json",
        "cost/observed.json",
        "cost/repeat.json.gz",
        "cost/dispatch.json.gz",
        "cost/tail.json.gz",
        "campaign/observed.json",
        "guest.json",
        "load/observed.json",
        *(f"upgrade/{name}.json" for name in BASELINES),
    )
    return dict(
        revision=REVISION,
        artifact=version["artifact"],
        sources=sources,
        evidence=dict(
            scope(product, load, campaign, guest),
            withheld=reasons,
            placements=placement_review(directory / "load"),
            paired=paired,
            tail=tail,
            **additional,
        ),
        reports={p: checksum(directory / p) for p in paths},
    )


def compare_index(recorded: dict, expected: dict) -> None:
    # Python container equality equates false, 0 and 0.0.
    if wire(recorded) != wire(expected):
        raise ValueError("Index differs from the verified observations")


def review(directory=REVIEW, *, seal=False, compare_source=False):
    index = directory / "index.json"
    if seal:
        recorded = document(directory, measured_files())
    else:
        recorded = read(index)
        compare_index(recorded, document(directory, recorded["sources"]))
    if compare_source:
        changed = changed_sources(recorded["sources"], source_files())
        if changed:
            raise ValueError("Inputs differ from M7: " + ", ".join(changed))
    if seal:
        product_trial.save(index, recorded)
        compare_index(read(index), recorded)
    return recorded


def at_worktree_root(root: Path) -> bool:
    """An archive may be nested in a different repository with its own ignore rules."""
    try:
        prefix = subprocess.run(
            ["git", "rev-parse", "--show-prefix"], cwd=root, capture_output=True
        )
    except FileNotFoundError:
        return False
    return prefix.returncode == 0 and prefix.stdout == b"\n"


def main():
    if not __debug__:
        raise RuntimeError("Verification requires enabled assertions")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path, nargs="?", default=REVIEW)
    parser.add_argument(
        "--compare-source",
        action="store_true",
        help="Compare product and capture files, including non-ignored additions",
    )
    parser.add_argument(
        "--seal", action="store_true", help="Create a new index using the full Git history"
    )
    parser.add_argument(
        "--summary",
        action="store_true",
        help="Include counts, timing and eligibility per measurement boundary",
    )
    args = parser.parse_args()
    if args.compare_source and not at_worktree_root(ROOT):
        parser.error(
            "--compare-source requires the QMTL Git worktree. "
            "Omit --compare-source to verify the retained M7 evidence in an archive."
        )
    record = review(args.directory, seal=args.seal, compare_source=args.compare_source)
    emit(
        stage="review_verified",
        revision=record["revision"],
        artifact=record["artifact"],
        source_comparison=args.compare_source,
        sources=len(record["sources"]),
        live=False,
    )
    if args.summary:
        print(json.dumps(record["evidence"], indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
