import gzip
import json
import subprocess

import pytest

from scripts.market_observations import FIXTURE, REPORT, check, compile_reader, verified


def test_sealed_controls_and_interruption_counter():
    report = json.loads(REPORT.read_text())
    fixture = json.loads(FIXTURE.read_text())
    check(report, fixture)
    report["series"]["12.book_ticker"]["last"]["after_break"][4] += 1
    with pytest.raises(ValueError, match="12.book_ticker.last"):
        check(report, fixture)


def test_collector_pair_and_capture(tmp_path):
    tests = tmp_path / "tests"
    compile_reader(tests, tests=True)
    subprocess.run([tests], check=True)
    reader = tmp_path / "reader"
    compile_reader(reader)
    paths = [tmp_path / "a.gz", tmp_path / "b.gz"]
    for path, venue, rows in zip(
        paths,
        ["binance-futures", "bybit"],
        [["100,1,100,99,1", "100,1,102,99,1"], ["100,1,102,101,1", "150,1,99,98,1"]],
        strict=True,
    ):
        with gzip.open(path, "wt") as out:
            out.write(
                "exchange,symbol,timestamp,local_timestamp,ask_amount,ask_price,bid_price,bid_amount\n"
            )
            for row in rows:
                out.write(f"{venue},BTCUSDT,12,{row}\n")
    with pytest.raises(ValueError, match="source mismatch"):
        verified(paths[0], "0" * 64, False)
    prefix = tmp_path / "raw"
    result = json.loads(subprocess.check_output([reader, *paths, "100", "150", prefix]))
    assert result["venues"][0]["repriced"] == 1
    assert [row.split()[:2] for row in (tmp_path / "raw.0").read_text().splitlines()] == [
        ["1", "100"],
        ["2", "100"],
    ]
    assert len((tmp_path / "raw.1").read_text().splitlines()) == 1
    assert result["first"]["buy_by_venue"][0] == 1
    assert result["last"]["buy_by_venue"][0] == 0
    assert result["first"]["equal"][0] == 1
