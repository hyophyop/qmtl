"""Measure checked role changes, export and log writes with identical declared markets."""

import argparse
import json
import os
import platform
import sys
import tempfile
from contextlib import ExitStack
from pathlib import Path
from time import perf_counter_ns

import qmtl
from qmtl_runtime.kernel import Kernel
from qmtl_runtime.transport import encode

from .event_output_probe import driver, paired_replay, pairs, rust_read
from .market_role_cases import ROLES, WANT, recording, source, verify
from .wait_deadline_probe import baseline


def python_edit(sdk, log, name, original, expected):
    program = sdk.read_strategy(encode(original))

    def measure():
        start = perf_counter_ns()
        old = program.markets()
        destinations = old[::-1] if name == "pair" else ROLES[name]
        moved = program.with_markets(*destinations)
        packet = moved.export()
        log.write(encode([name, len(packet)]) + b"\n")
        log.flush()
        elapsed = perf_counter_ns() - start
        assert json.loads(packet) == expected and moved.with_markets(*old) == program
        return elapsed

    return measure


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("kernel", type=Path)
    parser.add_argument("before", type=Path, help="Trusted initial python/qmtl directory")
    parser.add_argument("drivers", nargs=2, type=Path, help="Initial and final Rust executables")
    parser.add_argument("--pairs", type=int, default=4096)
    parser.add_argument("--replays", type=int, default=512)
    parser.add_argument("--reverse", action="store_true")
    args = parser.parse_args()
    if not __debug__ or any(n <= 0 or n % 2 for n in (args.pairs, args.replays)):
        parser.error("Keep assertions enabled and use even positive sample counts.")
    baseline(args.before)
    sdks = (sys.modules["prior_sdk"], qmtl)
    with ExitStack() as stack:
        log = stack.enter_context(tempfile.TemporaryFile())
        tools = [stack.enter_context(driver(path, log)) for path in args.drivers]
        kernel = stack.enter_context(Kernel(args.kernel))
        for name in WANT["commands"]:
            raw = source(name)
            moved = qmtl.read_strategy(encode(raw)).with_markets(*ROLES[name]).wire()
            assert [p[0] for p in moved["ports"]] == WANT["ports"][name]
            python = [python_edit(sdk, log, name, raw, moved) for sdk in sdks]
            rust = [rust_read(proc, name, raw, changed=moved) for proc in tools]
            tape = recording(name, rename=name != "pair")

            def check(rows):
                verify(name, rows, swap=name == "pair")

            report = dict(
                kind=name,
                system=platform.platform(),
                python=platform.python_version(),
                load=os.getloadavg(),
                reverse=args.reverse,
                pairs=args.pairs,
                replays=args.replays,
                original_bytes=len(encode(raw)),
                edited_bytes=len(encode(moved)),
                python_edit=pairs(args.pairs, args.reverse, python),
                rust_edit=pairs(args.pairs, args.reverse, rust),
                replay=paired_replay(
                    kernel, log, name, moved, tape, check, args.replays, args.reverse
                ),
            )
            print(json.dumps(report), flush=True)


if __name__ == "__main__":
    main()
