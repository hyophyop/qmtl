"""Prepare review inputs, archive the installed trials or recheck their evidence."""

from __future__ import annotations

import argparse
import gzip
from hashlib import sha256
import json
import platform
from pathlib import Path
import subprocess

from .build_identity import compiler_metadata
from .campaign_checks import digest, prepare, validate_campaign
from .campaign_cases import WANT, body
from .dispatch_cases import case
from .private_ca import issuer
from .sdk_conformance import Installed, ROOT, RUST, emit

SDKS = ("qmtl", "qmtl-rs")
MODES = ("pseudo-distributed", "distributed")


def checksum(path: Path):
    return sha256(path.read_bytes()).hexdigest()


def version(install: Installed):
    def read(*args):
        return subprocess.check_output(args, cwd=ROOT, text=True).strip()

    (module,) = list((install.root / "env/lib").glob("python*/site-packages/qmtl_runtime"))
    (wheel,) = list((install.root / "artifacts").glob("*.whl"))
    crate = RUST / "target/package/qmtl-sdk-0.1.0.crate"
    kernel = module / "_bin/qmtl-kernel"
    build = install.invoke(
        [
            install.tools / "python",
            "-c",
            "from qmtl_runtime.artifact import artifact;from qmtl_runtime.owner import kernel_path;import json;print(json.dumps(artifact(kernel_path())))",
        ]
    )
    names = (
        wheel,
        crate,
        kernel,
        module / "_bin/questdb.jar",
        install.tools / "qmtl-campaign",
        install.tools / "qmtl-market",
        install.root / "market_data.py",
        ROOT / "contracts/fixtures/campaign_consistency.json",
        ROOT / "contracts/fixtures/market_data.json",
        install.root / "campaign.py",
        install.root / "strategies.py",
        ROOT / "contracts/fixtures/campaign.json",
        ROOT / "contracts/fixtures/world_book.json",
        ROOT / "contracts/fixtures/rebalancing.json",
        ROOT / "contracts/fixtures/contribution.json",
        ROOT / "contracts/fixtures/forecast.json",
        ROOT / "contracts/fixtures/confirmation_failures.json",
        ROOT / "contracts/fixtures/study_append.json",
        ROOT / "contracts/fixtures/study_lineage.json",
        ROOT / "contracts/fixtures/receipt_confirmation.json",
        ROOT / "contracts/fixtures/read_permission.json",
        ROOT / "contracts/fixtures/startup.json",
        ROOT / "contracts/fixtures/response_completion.json",
        ROOT / "contracts/fixtures/kernel_exchange.json",
        install.root / "forecast.py",
        install.tools / "qmtl-forecast",
        install.tools / "qmtl-strategies",
        install.tools / "qmtl-cleanup",
        ROOT / "scripts/installed_async.py",
        install.tools / "qmtl-rs",
        install.root / "review_form.py",
    )
    return kernel, dict(
        commit=read("git", "rev-parse", "HEAD"),
        modified=read(
            "git",
            "status",
            "--porcelain",
            "--",
            "app",
            "core",
            "python",
            "rust",
            "scripts",
            "examples",
            "contracts",
            "qmtl-core.cabal",
            "cabal.project",
            "cabal.project.freeze",
            "pyproject.toml",
            "uv.lock",
            "verification/m7-market.json",
            "docs/ko/getting_started.md",
            "docs/en/getting_started.md",
        ),
        artifact=build,
        system=platform.system(),
        release=platform.release(),
        arch=platform.machine(),
        python=platform.python_version(),
        **compiler_metadata(kernel),
        rust=read("rustc", "--version"),
        sha256={p.name: checksum(p) for p in names},
    )


def controls(kernel: Path):
    campaign = body()
    original = campaign["recording"]
    recording = {**original, "history": original["history"] + campaign["backfill"]}
    commands = [
        {
            "op": "comparePair",
            "layout": layout,
            "evaluation": "incremental",
            "details": True,
            "strategy": campaign["strategy"],
            "recording": recording,
            "other": recording["config"],
        }
        for layout in ("LL", "II")
    ]
    payload = "".join(json.dumps(cmd) + "\n" for cmd in commands)
    proc = subprocess.run(
        [kernel], input=payload, text=True, stdout=subprocess.PIPE, check=True, timeout=15
    )
    outputs = {}
    for command, line in zip(commands, proc.stdout.splitlines(), strict=True):
        answer = json.loads(line)
        assert answer["ok"], answer
        result = answer["value"]
        a, b = result.pop("A"), result.pop("B")
        assert a == b and result["first_difference"] == [None, None]
        outputs[command["layout"]] = {**result, "observations": digest(a)}
    return outputs


def compare(trials, layouts):
    assert set(trials) == {
        f"{sdk}/{mode}/{scenario}"
        for sdk in SDKS
        for mode in MODES
        for scenario in ("normal", "incident")
    }
    _, effect = case("contribution")
    _, book = case("world_book")
    summaries = {}
    graphs = set()
    for label, output in trials.items():
        scenario = label.split("/")[-1]
        incident = scenario == "incident"
        first, second, historical = (output["reports"][name] for name in ("A", "B", "C"))
        graphs.update(r["binding"]["graph"] for r in (first, second, historical))
        ledger = output["world"]
        assert ledger["summary"] == WANT[scenario]
        assert [m["run"] for m in ledger["members"]] == [first["run"], second["run"]]
        assert all(link["run"] == output["reports"][link["slot"]]["run"] for link in ledger["links"])
        assert len(ledger["links"]) == 2 * ledger["summary"][0]
        for member in ledger["members"]:
            assert member["proof"] == output["reports"][member["slot"]]["proof"]
        for name, record in output["reports"].items():
            assert record["proof"] == digest(record["binding"])
            assert record["observations"] == digest(record["rows"])
            assert record["judgments"] == len(record["rows"])
            timing = dict(output["timings"][name])
            timing.pop("roundtrip_us")
            assert timing.pop("sent_ns") <= timing["accepted_ns"]
            assert timing == record["trace"]["timing"]
            assert all(
                timing[k] <= timing[v]
                for k, v in (
                    ("accepted_ns", "started_ns"),
                    ("started_ns", "data_ready_ns"),
                    ("data_ready_ns", "executable_ns"),
                    ("executable_ns", "first_judgment_ns"),
                    ("first_judgment_ns", "assessed_ns"),
                )
            )
            assert record["binding"]["run"] == record["run"]
            assert not record["decision"]["trade"]
            assert record["binding"]["slot"] == name
            assert record["binding"]["artifact"] == output["launch"]["artifact"]
            sample = body(name, past=name == "C", incident=incident and name == "B")
            assert record["binding"]["input"] == digest(
                [digest(sample["recording"]), digest(sample["backfill"])]
            )
            # The graph digest is canonical by named port. Reordering
            # inputs never reorders the caller's observation history.
            program = sample["strategy"]
            assert record["binding"]["graph"] == digest({**program, "ports": sorted(program["ports"])})
            if name != "C":
                assert record["simulation"] == WANT["simulation"]
        assert historical["state"] == "replay_only" and historical["orders"] == []
        differing = next(
            (i for i, (x, y) in enumerate(zip(first["rows"], second["rows"]), 1) if x != y), None
        )
        assert differing == output["divergence"] == (22 if incident else None)
        assert len(first["rows"]) == 23 and len(second["rows"]) == 23 + int(incident)
        expected_difference = [first["rows"][21], second["rows"][21]] if incident else None
        assert output["divergence_rows"] == expected_difference
        assert first["observations"] == layouts["LL"]["observations"] == layouts["II"]["observations"]
        if incident:
            assert second["orders"] == [] and second["state"] == "withdrawn"
            x, y = output["divergence_rows"]
            assert x["event"]["seq"] == 60 and y["event"]["id"] == 59 and y["automatic"]
        else:
            assert second["observations"] == first["observations"]
        account = output["portfolios"]
        assert account["fixed_offers"]["by_owner"] == effect["by_owner"]
        assert account["recording"]["world"] == book["world"]
        assert account["intake"][1]["receipt"]["previous"] == account["intake"][0]["head"]
        assert account["intake"][1]["ledger"]["world"][-1] == book["corrected"]["net"]
        assert output["comparison"]["B"]["calculation"]["eligible"] is (not incident)
        assert not output["comparison"]["C"]["calculation"]["eligible"]
        assert set(output["held"]) == {"limit", "host"}
        assert "unverified_host" in output["held"]["host"]["reasons"]
        assert (
            output["timings"]["warm"]["reused_kernel"] and not output["timings"]["A"]["reused_kernel"]
        )
        normalized = dict(
            frames=[r["observations"] for r in (first, second, historical)],
            ledger=ledger["ledger"],
            allocation=ledger["allocation"],
            statement=account["intake"][1]["ledger"],
            first_difference=output["divergence"],
        )
        assert normalized == summaries.setdefault(scenario, normalized)
    assert len(graphs) == 1
    return summaries


def summarize(raw: dict):
    assert all(
        run["launch"]["artifact"] == raw["version"]["artifact"] for run in raw["trials"].values()
    )
    controls = raw["controls"]
    samples = compare(raw["trials"], controls)
    summary = {}
    for label, output in raw["trials"].items():
        first = output["timings"]["A"]
        launch = output["launch"]
        summary[label] = dict(
            declare_us=launch["built_us"],
            ready_us=launch["ready_us"],
            first_us=(first["first_judgment_ns"] - launch["authored_ns"]) // 1000,
            submit_to_judgment_us={
                name: (row["first_judgment_ns"] - row["sent_ns"]) // 1000
                for name, row in output["timings"].items()
            },
        )
    return {
        "version": raw["version"],
        "controls": controls,
        "paired": samples,
        "timing": summary,
        "deadline": "unspecified",
        "external_orders": 0,
        "host_loss_verified": False,
    }


def verify(directory: Path):
    path = directory / "raw.json.gz"
    raw = json.loads(gzip.decompress(path.read_bytes()))
    report = summarize(raw)
    assert {**report, "raw_sha256": checksum(path)} == json.loads(
        (directory / "observed.json").read_bytes()
    )
    emit(stage="campaign-verified", build=report["version"]["artifact"], pairs=len(report["timing"]))


def capture(install: Installed, directory: Path):
    directory.mkdir(mode=0o700, parents=True)
    kernel, build = version(install)
    pki = issuer(install.root / "campaign-ca")
    raw = {"version": build, "controls": controls(kernel), "trials": {}}
    for sdk in SDKS:
        for mode in MODES:
            for scenario in ("normal", "incident"):
                key = f"{sdk}/{mode}/{scenario}"
                trial = validate_campaign(
                    install,
                    sdk,
                    mode,
                    pki,
                    incident=scenario == "incident",
                    label=f"case-{len(raw['trials'])}",
                )
                raw["trials"][key] = trial
    report = summarize(raw)
    archive = directory / "raw.json.gz"
    archive.write_bytes(
        gzip.compress(json.dumps(raw, sort_keys=True, separators=(",", ":")).encode(), mtime=0)
    )
    observed = {**report, "raw_sha256": checksum(archive)}
    (directory / "observed.json").write_text(json.dumps(observed, sort_keys=True, indent=2) + "\n")
    verify(directory)


def main():
    if not __debug__:
        raise RuntimeError("Contract assertions are required")
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="operation", required=True)
    gen = sub.add_parser("prepare")
    gen.add_argument("directory", type=Path)
    gen.add_argument("--incident", action="store_true")
    check = sub.add_parser("verify")
    check.add_argument("directory", type=Path)
    args = parser.parse_args()
    if args.operation == "prepare":
        prepare(args.directory, args.incident)
    else:
        verify(args.directory)


if __name__ == "__main__":
    main()
