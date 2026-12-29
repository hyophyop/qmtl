"""Replay M15 and M27 summaries on modern receipts without loading old code into the SDK."""

import argparse
import json
import subprocess
import sys
import tempfile
from pathlib import Path

from installed_run_progress import read_batches
from run_row_replay import recordings
from scripts.request_recovery_probe import client
from scripts.summary_observation_cases import EXTENSION, bundle, cases
from summary_observation_replay import summarize


def reports(source, payloads):
    # Run only a trusted source archive. No project or server is open in this process.
    code = """
import json, sys
from pathlib import Path
from qmtl_runtime import authoring
assert Path(authoring.__file__).resolve() == Path('qmtl_runtime/authoring.py').resolve()
json.dump([authoring.summary(p['receipt'], p['progress']) for p in json.load(sys.stdin)], sys.stdout)
"""
    child = subprocess.run(
        [sys.executable, "-B", "-S", "-c", code],
        input=json.dumps(payloads), text=True, cwd=source, env={},
        stdout=subprocess.PIPE, check=True, timeout=30,
    )
    return json.loads(child.stdout)


def inputs(spec, health, examples, source):
    script = [(dict(op="health"), dict(ok=True, value=health), 0)]
    batches, checks, groups = [], [], []
    for name, token, lookup, actual in examples:
        good, _, _ = cases(spec, name, actual["receipt"]["action"], actual)
        parts = [actual, *(p for p in good if "first_decision" in p["summary"])]
        batches.append([token, 2 * len(parts)])
        groups.append((lookup, parts))
    summaries = iter(reports(source, [view for _, group in groups for view in group]))
    differences = 0
    for lookup, parts in groups:
        state = [lookup["run"], "complete", "reconciled", True]
        old = []
        for view in parts:
            report = next(summaries)
            assert EXTENSION.isdisjoint(report)
            differences += report["input_ready"] != view["summary"]["input_ready"]
            old.append(dict(view, summary=report))
        entry = (lookup, dict(ok=True, value=old[0]), 0)
        script.extend([entry, entry])
        checks.append((None, state))
        for view in old:
            progress = view["progress"]
            observed = [lookup["run"], progress["state"], progress["stage"], progress["complete"]]
            assert view["summary"]["interval_ms"] != [-1, -1]
            bad = dict(view, summary=dict(view["summary"], interval_ms=[-1, -1]))
            script.extend((lookup, dict(ok=True, value=body), 0) for body in (view, bad))
            checks.extend([(None, observed), (("earlier", "interval"), observed)])
        script.extend([entry, entry])
        checks.extend([(None, state), (None, state)])
    assert next(summaries, None) is None
    return batches, script, checks, differences


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("tools", type=Path)
    parser.add_argument("reader", type=Path)
    parser.add_argument("source", type=Path, help="Trusted historical python/ directory")
    args = parser.parse_args()
    if not __debug__:
        parser.error("Keep assertions enabled.")
    spec = bundle()
    with client(args.tools.resolve()) as session:
        health = session._target.channel.call(dict(op="health"))
        examples = list(recordings(session, spec))
    batches, script, checks, changed = inputs(spec, health, examples, args.source)
    with tempfile.TemporaryDirectory() as tmp:
        for values, info in read_batches(Path(tmp), args.reader.resolve(), batches, script):
            outcome = summarize(checks, values)
            assert not outcome["accepted_by_field"]
            print(json.dumps(dict(**info, **outcome, different_ready=changed)), flush=True)


if __name__ == "__main__":
    main()
