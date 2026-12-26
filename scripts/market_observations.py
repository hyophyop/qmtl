"""Rebuild both collector-day projections or inspect previously sealed aggregates."""

import argparse
import hashlib
import json
import subprocess
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = ROOT / "contracts/fixtures/market_channels.json"
REPORT = ROOT / "verification/market_channels.json"


def digest(path: Path) -> str:
    with path.open("rb") as source:
        return hashlib.file_digest(source, "sha256").hexdigest()


def verified(path: Path, expected: str, fetch: bool) -> Path:
    if not path.exists() and fetch:
        month, venue, channel, _ = path.name.split(".")
        url = f"https://datasets.tardis.dev/v1/{venue}/{channel}/2026/{month}/01/BTCUSDT.csv.gz"
        with tempfile.TemporaryDirectory(dir=path.parent) as work:
            partial = Path(work) / "download"
            subprocess.run(
                ["curl", "--fail", "--location", "--show-error", "--retry", "2", url, "-o", partial],
                check=True,
            )
            if digest(partial) != expected:
                raise ValueError(f"unexpected source digest for {url}")
            path.hardlink_to(partial)
    if digest(path) != expected:
        raise ValueError(f"source mismatch for {path}")
    return path


def check(report, fixture):
    inputs, expected = fixture["input"], fixture["expected"]
    if report["sha256"] != inputs["sha256"] or set(report["series"]) != set(expected["rows"]):
        raise ValueError("source or coverage changed")
    for key, series in report["series"].items():
        for metric in ("rows", "peak_utc_ms"):
            if [x[metric] for x in series["venues"]] != expected[metric][key]:
                raise ValueError(f"{key} {metric}")
        if series["delay_us"] != inputs["delay_us"]:
            raise ValueError("lag set changed")
        for mode in ("last", "first"):
            projection = series[mode]
            total = sum(projection["buy_by_venue"])
            for alive, equal, seen, again in zip(
                *(projection[k] for k in ("continuous", "equal", "endpoint", "after_break")),
                strict=True,
            ):
                if not (
                    0 <= alive <= total - equal
                    and 0 <= again <= seen <= total
                    and seen - again <= alive
                ):
                    raise ValueError(f"inconsistent lag {key}.{mode}")
            name = f"{key}.{mode}"
            if name in expected:
                actual = [
                    total,
                    projection["continuous"][2],
                    projection["continuous"][4],
                    projection["endpoint"][4],
                    projection["after_break"][4],
                ]
                if name == "07.book_ticker.last":
                    strict = projection["continuous"][0]
                    actual = {
                        "windows": total,
                        "strict_50us": strict,
                        "inclusive_50us": strict + projection["equal"][0],
                        "reappeared_50us": projection["after_break"][0],
                    }
                if actual != expected[name]:
                    raise ValueError(f"diverged at {name}: {actual} vs {expected[name]}")


def compile_reader(out: Path, tests=False):
    args = ["rustc", "--edition", "2021", "-Dwarnings", "--test" if tests else "-O"]
    subprocess.run([*args, ROOT / "rust/observations/main.rs", "-o", out], check=True)


def collect(inputs, folder, binary, fetch=False, capture=None):
    folder.mkdir(parents=True, exist_ok=True)
    sources = {k: verified(folder / k, v, fetch) for k, v in inputs["sha256"].items()}
    result = {}
    for day in inputs["days"]:
        month = day[5:7]
        for channel in inputs["channels"]:
            pair = [sources[f"{month}.{venue}.{channel}.gz"] for venue in inputs["venue"]]
            args = [binary, *pair]
            if capture and month == capture[0]:
                args.extend([*capture[1:3], folder / f"{capture[3]}.{channel}"])
            result[f"{month}.{channel}"] = json.loads(subprocess.check_output(args))
    return {"sha256": inputs["sha256"], "series": result}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--fetch", action="store_true", help="download missing public samples")
    parser.add_argument("--capture", nargs=4, metavar=("MM", "START_US", "STOP_US", "NAME"))
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    if args.capture and (not args.capture[-1].isalnum() or args.capture[0] not in ("07", "12")):
        parser.error("choose an observed month and an alphanumeric capture name")
    fixture = json.loads(FIXTURE.read_text())
    with tempfile.TemporaryDirectory() as work:
        binary = Path(work) / "observations"
        compile_reader(binary)
        report = collect(fixture["input"], args.folder, binary, args.fetch, args.capture)
    check(report, fixture)
    if args.out:
        with args.out.open("x") as destination:
            destination.write(json.dumps(report, indent=2) + "\n")
    elif report != json.loads(REPORT.read_text()):
        raise SystemExit("verified controls but aggregate report changed")
    print(sum(v["rows"] for series in report["series"].values() for v in series["venues"]), "rows")


if __name__ == "__main__":
    main()
