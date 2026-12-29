"""Replay the same boundary values against a comparison reader. Keep no run identifiers."""

import argparse
from hashlib import sha256
import json
from pathlib import Path

from installed_comparison_state import recorded
from qmtl import Failure
from qmtl_runtime.comparison_reply import check
from qmtl_runtime.trace_comparison import Observation, compare
from scripts.comparison_state_cases import bundle
from scripts.request_recovery_probe import client
from scripts.run_row_sweep import changes, variants


def differences(item):
    yield item
    yield None
    if item is None:
        yield {}
        return
    yield from changes(item)
    for side in ("left", "right"):
        state = item[side]
        if state is None:
            yield {**item, side: {"values": {}, "version": 0}}
            continue
        for edit in changes(state):
            yield {**item, side: edit}
        for values in changes(state["values"]):
            yield {**item, side: dict(state, values=values)}


def observe(call, original):
    try:
        return 1 if call() == original else 2
    except Failure as error:
        assert error.code == "invalid_response"
        return 0


def summary(outcomes):
    data = bytes(outcomes)
    return dict(
        observations=len(data), unchanged=data.count(1), different=data.count(2),
        invalid_response=data.count(0), digest=sha256(data).hexdigest(),
    )


def run(spec, session, name):
    left, right, report = recorded(session.world("paper"), spec, name)
    histories = [session._target.channel.call(dict(op="lookup", run=h.run)) for h in (left, right)]
    receipts = [run["receipt"] for run in histories]
    progress = [run["progress"] for run in histories]
    originals = [Observation.read(*args) for args in zip(receipts, progress, strict=True)]
    expected = compare(*originals)
    assert all(report[key] == value for key, value in expected.items())
    item = report["first"]["private"]

    def reports():
        for edit in differences(item):
            candidate = dict(report, first=dict(report["first"], private=edit))
            yield observe(lambda: check(candidate, *receipts), report)

    def recorded_rows():
        for i, status in enumerate(progress):
            source = status["rows"]
            rows = source.copy()
            new = dict(status, rows=rows)
            observations = originals.copy()

            def read():
                observations[i] = Observation.read(receipts[i], new)
                return compare(*observations)

            for n in sorted({0, len(rows) - 1, item["row"] - 1 if item else 0}):
                for candidate in variants(source[n]):
                    rows[n] = candidate
                    yield observe(read, expected)
                rows[n] = source[n]

    return dict(case=name, reports=summary(reports()), histories=summary(recorded_rows()))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("tools", type=Path)
    args = parser.parse_args()
    if not __debug__:
        parser.error("Keep assertions enabled.")
    spec = bundle()
    with client(args.tools.resolve()) as session:
        for name in spec["input"]["cases"]:
            print(json.dumps(run(spec, session, name)), flush=True)


if __name__ == "__main__":
    main()
