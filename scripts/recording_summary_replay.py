"""Compare campaign summaries on the same paper inputs and a read-only port."""

import argparse
from collections import Counter
import json
from pathlib import Path
import tempfile

from installed_recording_summary import capture, script_for
from installed_run_progress import read_batches
from qmtl import Session
from qmtl_runtime.deployment import Deployment
from qmtl_runtime.owner import kernel_path, profile
from qmtl_runtime.transport import encode
from scripts.recording_summary_cases import bundle


def recorded(spec):
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        with Deployment(root / "project", kernel_path(), mode="distributed", diagnostics=True) as owner:
            path = root / "connect.json"
            path.write_bytes(encode(profile(owner.client(), owner.mode)))
            path.chmod(0o600)
            with Session.connect(path) as session:
                return capture(owner, session.world("paper"), spec)


def classify(results, expected):
    counts = Counter()
    accepted = []
    for (key, good), got in zip(expected, results, strict=True):
        if key is None:
            assert got == good
            counts["normal"] += 1
        elif got == good:
            accepted.append(".".join(key))
            counts["accepted"] += 1
        elif key[0] == "wait" and got == "timeout":
            counts["timeout"] += 1
        else:
            assert got == "invalid_response", (key, got)
            counts[got] += 1
    return dict(outcomes=dict(counts), accepted=accepted)


def compare(reader):
    spec = bundle()
    batches, script, expected = script_for(spec, *recorded(spec))
    with tempfile.TemporaryDirectory() as tmp:
        for report, details in read_batches(Path(tmp), reader, batches, script):
            print(json.dumps(dict(**details, **classify(report, expected))), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("reader", type=Path)
    if not __debug__:
        parser.error("Keep assertions enabled.")
    compare(parser.parse_args().reader.resolve())
