"""Compare identical event reconnections, then replay the new declaration in both modes."""

import argparse
import json
import os
import platform
import subprocess
import sys
import tempfile
from contextlib import ExitStack, contextmanager
from pathlib import Path
from time import perf_counter_ns

import qmtl
from qmtl_runtime.kernel import Kernel
from qmtl_runtime.transport import encode

from .event_output_cases import expected, recording, source, verify
from .trace_comparison_probe import describe
from .wait_deadline_probe import baseline
from .world_planning import Meter


def pairs(count, reverse, variants):
    samples = [[], []]
    for i in range(-12, count):
        first = (i % 2) ^ reverse
        for j in (first, 1 - first):
            elapsed = variants[j]()
            if i >= 0:
                samples[j].append(elapsed)
    return [describe(values) for values in samples]


@contextmanager
def driver(path, log):
    proc = subprocess.Popen([path], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=log)
    try:
        yield proc
    finally:
        proc.stdin.close()
        try:
            code = proc.wait(timeout=20)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait()
            raise
        finally:
            proc.stdout.close()
        if code:
            raise RuntimeError(f"{path} returned {code}")


def rust_read(proc, kind, wire, *, changed=None):
    query = kind.encode() + b" " + encode(wire) + b"\n"

    def measure():
        proc.stdin.write(query)
        proc.stdin.flush()
        ns, payload = proc.stdout.readline().split(b" ", 1)
        assert json.loads(payload) == (wire if changed is None else changed)
        return int(ns)

    return measure


def python_edit(sdk, log, kind, wire):
    program = sdk.read_strategy(encode(source(kind)))

    def measure():
        start = perf_counter_ns()
        if kind == "target":
            bar, prior = program.closed_target()
            output = bar.target(sdk.choose(bar.close >= sdk.ticks(10), sdk.lots(3), prior))
        else:
            rule, prior = program.either_change()
            x, y = rule.primary, rule.peer
            bid = sdk.partial_bid("buy", x.bid, sdk.lots(1))
            changed = sdk.choose(x.ask - y.ask >= sdk.ticks(2), bid, prior)
            output = sdk.on_either(x, y, ttl_ms=51).emit(changed)
        payload = output.export()
        log.write(encode([kind, len(payload)]) + b"\n")
        log.flush()
        elapsed = perf_counter_ns() - start
        assert json.loads(payload) == wire
        return elapsed

    return measure


def replay(kernel, log, kind, wire, count, reverse):
    def check(rows):
        verify(kind, rows, "with_quote" if kind == "target" else "edited")

    return paired_replay(kernel, log, kind, wire, recording(kind), check, count, reverse)


def paired_replay(kernel, log, kind, wire, data, check, count, reverse):
    def run(receiver, mode):
        return receiver("strategyReplay", strategy=wire, recording=data, evaluation=mode)

    reference = run(kernel, "reference")
    check(reference["rows"])

    def sample(mode):
        meter = Meter(kernel, False)
        probe = run(meter, mode)
        assert probe == reference and meter.calls == 1
        sizes = dict(request=meter.sent, response=meter.received)

        def measure():
            target = Meter(kernel, False)
            start = perf_counter_ns()
            result = run(target, mode)
            log.write(encode([kind, mode, target.calls, target.sent, target.received]) + b"\n")
            log.flush()
            elapsed = perf_counter_ns() - start
            assert result == reference
            assert (target.sent, target.received) == (sizes["request"], sizes["response"])
            return elapsed

        return sizes, measure

    modes = ["reference", "incremental"]
    sizes, methods = zip(*(sample(mode) for mode in modes), strict=True)
    costs = pairs(count, reverse, methods)
    return {
        mode: dict(**size, **cost) for mode, size, cost in zip(modes, sizes, costs, strict=True)
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("kernel", type=Path)
    parser.add_argument("before", type=Path, help="Trusted initial python/qmtl directory")
    parser.add_argument("drivers", nargs=2, type=Path, help="Initial and final Rust cost drivers")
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
        for kind in ("target", "pair"):
            wire = expected(kind)
            python = [python_edit(sdk, log, kind, wire) for sdk in sdks]
            rust = [rust_read(proc, kind, wire) for proc in tools]
            report = dict(
                kind=kind,
                system=platform.platform(),
                python=platform.python_version(),
                load=os.getloadavg(),
                reverse=args.reverse,
                pairs=args.pairs,
                replays=args.replays,
                original_bytes=len(encode(source(kind))),
                edited_bytes=len(encode(wire)),
                python_edit=pairs(args.pairs, args.reverse, python),
                rust_reconnect=pairs(args.pairs, args.reverse, rust),
                replay=replay(kernel, log, kind, wire, args.replays, args.reverse),
            )
            print(json.dumps(report), flush=True)


if __name__ == "__main__":
    main()
