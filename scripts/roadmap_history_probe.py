"""Compare integration-history checks on a fixed tracker response and checkout."""

import argparse
import json
import os
from pathlib import Path
import platform
import runpy
import subprocess
import tempfile
from time import perf_counter_ns
from unittest.mock import patch

from . import roadmap_history as current

TRACKER = Path(__file__).resolve().parents[1] / "verification/m40-roadmap-history/tracker.json"


def measure(check, render, root, tracker, log):
    sizes = []
    run = subprocess.run

    def counted(*args, **kwargs):
        result = run(*args, **kwargs)
        result.check_returncode()
        sizes.append(len(result.stdout))
        return result

    with patch.object(subprocess, "run", counted):
        start = perf_counter_ns()
        report = check(root, tracker)
        text = ("\n".join(render(report)) + "\n").encode()
        payload = (json.dumps(report, indent=2) + "\n").encode()
        log.write(text + payload)
        log.flush()
        elapsed = perf_counter_ns() - start
    metrics = dict(
        git_calls=len(sizes), git_bytes=sum(sizes), text_bytes=len(text), json_bytes=len(payload)
    )
    return (text, payload), metrics, elapsed


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("before", type=Path, help="Trusted initial scripts/roadmap_history.py")
    parser.add_argument("checkout", type=Path, help="Clean, full Git worktree to inspect")
    parser.add_argument("--pairs", type=int, default=128)
    parser.add_argument("--reverse", action="store_true")
    args = parser.parse_args()
    if not __debug__ or args.pairs <= 0 or args.pairs % 2:
        parser.error("Keep assertions enabled and use an even positive sample count.")
    tracker = json.loads(TRACKER.read_bytes())
    before = runpy.run_path(str(args.before))
    checks = [
        (before["history"], before["history_lines"]),
        (current.history, current.history_lines),
    ]
    totals = [dict(elapsed_ns=[]) for _ in checks]
    with tempfile.TemporaryFile() as log:
        expected = None
        for index in range(args.pairs + 1):
            for side in (1, 0) if (index % 2 == 0) ^ args.reverse else (0, 1):
                output, sizes, elapsed = measure(*checks[side], args.checkout, tracker, log)
                if expected is None:
                    expected = output
                assert output == expected
                if index == 0:
                    totals[side].update(sizes)
                else:
                    assert all(totals[side][k] == v for k, v in sizes.items())
                    totals[side]["elapsed_ns"].append(elapsed)
    print(
        json.dumps(
            dict(
                system=platform.platform(),
                python=platform.python_version(),
                load=os.getloadavg(),
                git=subprocess.check_output(["git", "--version"], text=True).strip(),
                reverse=args.reverse,
                pairs=args.pairs,
                head=json.loads(expected[1])["head"],
                lines=expected[0].decode().splitlines(),
                before=totals[0],
                after=totals[1],
            )
        )
    )


if __name__ == "__main__":
    main()
