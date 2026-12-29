"""Feed summaries from trusted historical sources to current campaign handles."""

import argparse
import json
from pathlib import Path
import tempfile

from installed_recording_summary import edit
from installed_run_progress import read_batches
from recording_summary_replay import classify
from summary_observation_cases import EXTENSION
from summary_observation_history import reports


def replay(data, source, reader):
    health, observations = data
    batches, expected = [], []
    script = [(dict(op="health"), dict(ok=True, value=health), 0)]
    originals = [reply for token, reply in observations.values()]
    summaries = reports(source, originals)
    recorded = 0
    for (case, (token, reply)), report in zip(observations.items(), summaries, strict=True):
        assert EXTENSION.isdisjoint(report)
        old = dict(reply, summary=report)
        status = reply["progress"]
        run = reply["receipt"]["run"]
        result = [run, status["state"], status["stage"], status["complete"]]
        recorded += "recording" in report
        if "recording" in report:
            bad = edit(old, "summary.recording.venue_responses", [1])
        elif case == "evaluation":
            bad = edit(old, "summary.recording", [{}])
        else:
            bad = edit(old, "summary.recording", [None])
        batches.append([token, 1])
        for body in (old, old, bad, bad, old):
            script.append((dict(op="lookup", run=run), dict(ok=True, value=body), 0))
        expected.extend([
            (None, result), (("historical", case), result),
            (("wait", case), result), (None, result),
        ])
    with tempfile.TemporaryDirectory() as tmp:
        for rows, details in read_batches(Path(tmp), reader, batches, script):
            result = classify(rows, expected)
            assert result["outcomes"] == dict(
                normal=2 * len(observations), invalid_response=2 * len(observations)
            )
            print(json.dumps(dict(**details, **result, recording=recorded)), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("sample", type=Path)
    parser.add_argument("source", type=Path)
    parser.add_argument("reader", type=Path)
    args = parser.parse_args()
    if not __debug__:
        parser.error("Keep assertions enabled.")
    replay(json.loads(args.sample.read_bytes()), args.source.resolve(), args.reader.resolve())
