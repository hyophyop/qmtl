"""Reproduce one archived reader's decisions and one server's history checks."""

import argparse
import json
import tempfile
from collections import Counter
from pathlib import Path

from installed_comparison_state import replay, responses
from qmtl import Failure
from qmtl_runtime.trace_comparison import Observation
from scripts.comparison_state_cases import bundle, history
from scripts.request_recovery_probe import client


def histories(spec, script):
    # Run the server's read checks on copies of the same observed runs.
    runs = (reply["value"] for body, reply, _ in script if body["op"] == "lookup")
    decisions = Counter()
    for name in spec["input"]["cases"]:
        for side in ("left", "right"):
            run = next(runs)
            receipt, progress = run["receipt"], run["progress"]
            assert Observation.read(receipt, progress).complete
            for _, changed in history(spec, name, side, progress):
                try:
                    Observation.read(receipt, changed)
                except Failure as error:
                    decisions[error.code] += 1
                else:
                    decisions["accepted"] += 1
    assert next(runs, None) is None
    assert sum(decisions.values()) == len(spec["input"]["histories"])
    return dict(sorted(decisions.items()))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("tools", type=Path)
    parser.add_argument("reader", type=Path)
    args = parser.parse_args()
    if not __debug__:
        parser.error("Keep assertions enabled.")
    spec = bundle()
    with client(args.tools.resolve()) as session:
        batches, script, expected = responses(spec, session._target.channel, session.world("paper"))
    print(json.dumps(dict(history=histories(spec, script))), flush=True)
    with tempfile.TemporaryDirectory() as tmp:
        for result in replay(Path(tmp), args.reader.resolve(), batches, script, expected):
            print(json.dumps(result), flush=True)


if __name__ == "__main__":
    main()
