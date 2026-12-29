"""Replay the independent row edits against a selected checkout and Rust reader."""

import argparse
import json
import tempfile
from collections import Counter
from pathlib import Path

from installed_run_progress import read_batches
from run_row_sweep import sweep
from qmtl import Recording, evaluate, read_strategy, simulate
from qmtl_runtime.transport import encode
from scripts.request_recovery_probe import client
from scripts.run_row_cases import altered, bundle, verify_rows


def recordings(session, spec):
    channel = session._target.channel
    world = session.world("paper")
    for action in (evaluate, simulate):
        for name, (program, tape) in spec["recordings"].items():
            handle = world.submit(
                read_strategy(encode(program)), data=Recording(tape), action=action
            ).wait()
            lookup = dict(op="lookup", run=handle.run)
            actual = channel.call(lookup)
            progress = actual["progress"]
            assert progress["complete"]
            yield name, str(handle.reference()), lookup, actual


def inputs(spec, health, examples):
    script = [(dict(op="health"), dict(ok=True, value=health), 0)]
    batches, labels = [], []
    for name, token, lookup, actual in examples:
        progress = actual["progress"]
        changes = list(altered(spec, name, progress["rows"]))
        batches.append([token, len(changes)])
        good = (lookup, dict(ok=True, value=actual), 0)
        # Each batch reopens twice. Only the first reopen produces a report.
        script.extend([good, good])
        labels.append(None)
        for label, _, rows in changes:
            changed = dict(actual, progress=dict(progress, rows=rows))
            script.append((lookup, dict(ok=True, value=changed), 0))
            labels.append(label)
        script.extend([good, good])
        labels.extend([None, None])
    assert sorted(filter(None, labels)) == sorted(list(spec["input"]["edits"]) * 2)
    return batches, script, labels


def summarize(results, labels):
    counts = Counter()
    for label, response in zip(labels, results, strict=True):
        if label is None:
            assert isinstance(response, list) and response[1:] == ["complete", "reconciled", True]
        elif isinstance(response, list):
            counts["accepted"] += 1
        else:
            counts[response] += 1
    return dict(sorted(counts.items()))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("tools", type=Path)
    choice = parser.add_mutually_exclusive_group(required=True)
    choice.add_argument("--reader", type=Path, help="Rust verify_world binary")
    choice.add_argument("--sweep", action="store_true", help="Compare Python field checks")
    args = parser.parse_args()
    if not __debug__:
        parser.error("Keep assertions enabled.")
    spec = bundle()
    with client(args.tools.resolve()) as session:
        health = session._target.channel.call(dict(op="health"))
        examples = list(recordings(session, spec))
    for name, _, _, actual in examples:
        verify_rows(spec, name, actual["progress"]["rows"])
    # The original project is closed before any altered response is served.
    if args.sweep:
        for name, _, request, reply in examples:
            print(json.dumps(sweep(name, request, reply)), flush=True)
        return
    batches, script, labels = inputs(spec, health, examples)
    with tempfile.TemporaryDirectory() as tmp:
        for results, details in read_batches(
            Path(tmp), args.reader.resolve(), batches, script, allow_prior=True
        ):
            print(json.dumps(dict(**details, altered=summarize(results, labels))), flush=True)


if __name__ == "__main__":
    main()
