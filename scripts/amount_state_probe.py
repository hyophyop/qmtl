"""Pair the same local paper run across two trusted recorder revisions."""

import argparse
import json
import platform
import time
from pathlib import Path

from qmtl_runtime.kernel import Kernel
from qmtl_runtime.paper import Paper

from examples.python.event_rules import amount_state

from .amount_state_cases import state, tape, verify
from .operation_probe import baseline, compare, prepare


def quotes():
    source = tape()
    source["events"] = [
        dict(source["events"][0], seq=41 + n, at=[n] * 3, bid=4 + n % 2, ask=9 + n % 2)
        for n in range(96)
    ]
    return source


def verify_quotes(rows):
    for i, row in enumerate(rows):
        old = 4 + (i - 1) % 2 if i else 0
        assert row["private"] == state([i + 1, True, 2, 0, 4 + i % 2, old])
        if not i:
            assert row["command"] is None
        elif i == 1:
            assert row["command"] == ["O8", "new", "X", old, 2]
        else:
            assert row["command"] == [f"M{i + 7}", "amend", "O8", old]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("kernel", type=Path)
    parser.add_argument("before", type=Path)
    parser.add_argument("--pairs", type=int, default=512)
    parser.add_argument("--reverse", action="store_true")
    parser.add_argument("--clock", choices=("elapsed", "python_cpu"), default="elapsed")
    args = parser.parse_args()
    if args.pairs < 1:
        parser.error("pairs must be positive")
    original = baseline(args.before)
    rule = amount_state()
    with Kernel(args.kernel) as kernel:
        for case, recording, check in (
            ("mixed", tape(), verify),
            ("quotes", quotes(), verify_quotes),
        ):
            query = prepare(kernel, recording, rule)
            report = compare(
                (original, kernel, query),
                (Paper, kernel, query),
                args.pairs,
                check=check,
                reverse=args.reverse,
                clock=time.process_time_ns if args.clock == "python_cpu" else time.perf_counter_ns,
            )
            print(
                json.dumps(
                    dict(
                        case=case,
                        clock=args.clock,
                        system=platform.system(),
                        release=platform.release(),
                        architecture=platform.machine(),
                        python=platform.python_version(),
                        reverse=args.reverse,
                        **report,
                    ),
                    sort_keys=True,
                ),
                flush=True,
            )


if __name__ == "__main__":
    main()
