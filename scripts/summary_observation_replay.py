"""Replay the same summary edits through the selected Python and Rust packages."""

import argparse
import json
import tempfile
from collections import Counter
from hashlib import sha256
from pathlib import Path

from installed_run_progress import read_batches
from qmtl import Failure
from qmtl.session import _validated_run
from qmtl.world import _run
from run_row_replay import recordings
from run_row_sweep import BOUNDARIES, changes, variants as row_edits
from scripts.request_recovery_probe import client
from scripts.summary_observation_cases import bundle, cases, legacy


def inputs(spec, health, examples):
    script = [(dict(op="health"), dict(ok=True, value=health), 0)]
    batches, expected = [], []
    for name, token, lookup, actual in examples:
        action = actual["receipt"]["action"]
        good, bad, labels = cases(spec, name, action, actual)
        batches.append([token, len(good) + len(bad)])
        checks = [(version, key) for key in labels for version in ("current", "earlier")]
        for payload, edit in zip(
            [actual, actual, *good, *bad, actual, actual],
            [None, "handle", *([None] * len(good)), *checks, None, None],
            strict=True,
        ):
            script.append((lookup, dict(ok=True, value=payload), 0))
            if edit != "handle":
                status = payload["progress"]
                observation = [lookup["run"], status["state"], status["stage"], status["complete"]]
                expected.append((edit, observation))
    return batches, script, expected


def summarize(expected, results):
    accepted = Counter()
    totals = Counter()
    for (edit, good), result in zip(expected, results, strict=True):
        if edit is None:
            assert result == good
            totals["original_or_prefix"] += 1
        elif result == good:
            version, key = edit
            accepted[f"{version}.{key}"] += 1
            totals["accepted"] += 1
        else:
            assert result == "invalid_response"
            totals[result] += 1
    return dict(altered=dict(totals), accepted_by_field=dict(sorted(accepted.items())))


def variants(actual):
    claim = actual["summary"]
    fields = ("requested", "placement", "seq", "intent", "width_ticks", "interval_ms")
    keep = {k: v for k, v in claim.items() if k not in fields}
    for edit in changes({k: claim[k] for k in fields}):
        yield dict(actual, summary={**keep, **edit})
    rows = actual["progress"]["rows"]
    points = {0, len(rows) - 1}
    for key in ("first_decision", "first_input_hold", "first_command_hold"):
        if claim[key] and claim[key]["row"]:
            points.add(claim[key]["row"] - 1)
    for index in sorted(points):
        for candidate in row_edits(rows[index]):
            altered = list(rows)
            altered[index] = candidate
            yield dict(actual, progress=dict(actual["progress"], rows=altered))

    for index, row in enumerate(rows):
        if row.get("reason") != "alignment":
            continue
        for value in BOUNDARIES + ((1 << 64) - 1,):
            for points in (value, [value], [["X", value]], [[value, 1]]):
                altered = list(rows)
                altered[index] = dict(row, positions=points)
                yield dict(actual, progress=dict(actual["progress"], rows=altered))


def sweep(name, lookup, actual):
    owner = actual["receipt"]["project"]
    outcomes = bytearray()
    for changed in variants(actual):
        for payload in (changed, legacy(changed)):
            try:
                _run(None, _validated_run(payload, lookup, owner))
            except Failure as error:
                assert error.code == "invalid_response"
                outcomes.append(0)
            else:
                outcomes.append(1)
    return dict(
        case=name,
        action=actual["receipt"]["action"],
        observations=len(outcomes),
        accepted=sum(outcomes),
        digest=sha256(outcomes).hexdigest(),
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("tools", type=Path)
    choice = parser.add_mutually_exclusive_group(required=True)
    choice.add_argument("--reader", type=Path)
    choice.add_argument("--sweep", action="store_true")
    args = parser.parse_args()
    if not __debug__:
        parser.error("Keep assertions enabled.")
    spec = bundle()
    with client(args.tools.resolve()) as session:
        health = session._target.channel.call(dict(op="health"))
        examples = list(recordings(session, spec))
    if args.sweep:
        for name, _, request, reply in examples:
            print(json.dumps(sweep(name, request, reply)), flush=True)
        return
    batches, script, checks = inputs(spec, health, examples)
    with tempfile.TemporaryDirectory() as tmp:
        for values, info in read_batches(
            Path(tmp), args.reader.resolve(), batches, script, allow_prior=True
        ):
            print(json.dumps(dict(**info, **summarize(checks, values))), flush=True)


if __name__ == "__main__":
    main()
