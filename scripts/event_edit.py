"""Exercise three public read/edit/export paths without a service."""

import argparse
import json
import time
from dataclasses import replace
from pathlib import Path

from qmtl import Expression, lots, read_strategy, ticks
from qmtl_runtime.transport import encode

from examples.python.event_rules import edit

from .event_cases import FORMS, INPUT, original


def materialize(directory):
    for name, raw in {**FORMS, "registered": original("registered")}.items():
        source = encode(raw)
        (directory / name).write_bytes(source)
        changed = edit(read_strategy(source)).export()
        (directory / (name + ".edited")).write_bytes(changed)


def revise(source, index):
    rule = read_strategy(source)
    if index == 0:
        changed = rule.with_target_fallback(lots(1))
    elif index == 1:
        changed = rule.offset_bids(ticks(1))
    else:
        changed = replace(
            rule, operation=replace(rule.operation, ticks=Expression.read(INPUT["filter"]["edit"]))
        )
    return changed.export()


def report(directory):
    for language in ("py", "rs"):
        for build in ("original", "candidate"):
            times = []
            sizes = []
            for k in range(1, 5):
                log = (directory / f"{language}-{build}-{k}").read_text().splitlines()
                if len(log) != 2 * 2112:
                    raise ValueError("incomplete log")
                for j in range(2112):
                    i, size, before = map(int, log[2 * j].split())
                    elapsed = int(log[2 * j + 1])
                    if i != j or size != 2306 or not 0 < before <= elapsed:
                        raise ValueError("bad sample")
                    if i >= 64:
                        times.append(elapsed)
                        sizes.append(size)
            times.sort()
            print(
                json.dumps(
                    dict(
                        language=language,
                        build=build,
                        n=len(times),
                        total_ns=sum(times),
                        bytes=sum(sizes),
                        **{
                            f"p{q}_ns": times[(q * len(times) + 99) // 100 - 1]
                            for q in (50, 95, 99, 100)
                        },
                    )
                )
            )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("rounds", type=int, nargs="?")
    parser.add_argument("--report", action="store_true")
    args = parser.parse_args()
    if args.report:
        return report(args.folder)
    if args.rounds is None or args.rounds < 0:
        parser.error("pass the number of rounds or --report")
    if args.rounds == 0:
        materialize(args.folder)
        return
    cases = [
        ((args.folder / name).read_bytes(), (args.folder / (name + ".edited")).read_bytes())
        for name in ("A", "M", "registered")
    ]
    for i in range(args.rounds):
        start = time.perf_counter_ns()
        size = 0
        for index, (source, expected) in enumerate(cases):
            output = revise(source, index)
            if output != expected:
                raise ValueError(index)
            size += len(source) + len(output)
        print(i, size, time.perf_counter_ns() - start, flush=True)
        print(time.perf_counter_ns() - start)


if __name__ == "__main__":
    main()
