"""Compare two trusted local assessment builds on identical recorded input.

Use 'git show REV:python/qmtl_runtime/assessment.py' for --before. Neither
operator decisions nor transport to a venue are involved. Each sample includes
the clocks, kernel messages, deterministic evidence check and flushed cost log.
"""

import argparse
import json
import platform
import tempfile
from collections import Counter
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
from statistics import median
from time import perf_counter_ns
from types import SimpleNamespace

from qmtl_runtime.assessment import evaluate
from qmtl_runtime.kernel import Kernel
from qmtl_runtime.recording import parse
from qmtl_runtime.transport import encode

from .campaign_cases import body
from .latency_io import digest
from .latency_metrics import distribution
from .market_cases import DATA, message, sample


def cases():
    yield "B1", body()
    current = {**body(), **sample(), "slot": DATA["slot"], "account": DATA["account"]}
    yield "pair", current
    for name, n in (("delayed", 32), ("missing", 64)):
        events = [message(["X", 41 + i, i, 4, 9]) for i in range(n)]
        events.extend(message(["Y", 501 + i, n + i, 100, 103]) for i in range(64 - n))
        yield name, {**current, "recording": {**current["recording"], "events": events}}


def run(assess, kernel, campaign):
    costs = Counter()

    def exchange(operation, **kwargs):
        reply = kernel.exchange(operation, **kwargs)
        costs["calls"] += 1
        costs["request"] += reply.request_bytes + 1
        costs["response"] += reply.response_bytes
        return reply.value

    settings = SimpleNamespace(artifact="fixed", mode="standalone", project="fixed")
    proof = assess(settings, exchange, "author", "run", 1, campaign, 1, True)
    clock = proof.pop("timing")
    first = clock["first_judgment_ns"]
    return encode(proof), dict(costs), first - clock["started_ns"] if first else None


def paired(variants, draft, pairs, log):
    inputs = [parse(draft, kernel) for _, kernel in variants]
    reference = None
    observed = [{}, {}]
    times = [[], []]
    first = [[], []]
    for i in range(-3, pairs):
        for index in (i % 2, 1 - i % 2):
            start = perf_counter_ns()
            proof, costs, elapsed = run(*variants[index], inputs[index])
            if reference is None:
                reference = proof
                held = json.loads(proof)
                assert held["report"]["simulation"] is not None
                assert held["report"]["first_difference"] is None
            if not observed[index]:
                observed[index] = costs
            if proof != reference or costs != observed[index]:
                raise ValueError(f"changed result or cost at pair {i}, side {index}")
            print(i, index, elapsed, costs, perf_counter_ns() - start, file=log, flush=True)
            if i >= 0:
                times[index].append(perf_counter_ns() - start)
                if elapsed is not None:
                    first[index].append(elapsed)
    assert len(first[0]) == len(first[1]) == (pairs if held["simulation"]["quotes"] else 0)

    def side(index):
        return dict(
            per_run=observed[index],
            first_ns=distribution(first[index]),
            elapsed_ns=distribution(times[index]),
            total_ns=sum(times[index]),
        )

    return dict(
        input_digest=digest(encode(draft)),
        proof_digest=digest(reference),
        events=len(draft["recording"]["events"]),
        outcome=held["report"]["outcome"],
        before=side(0),
        after=side(1),
        paired_median_ns=median(b - a for a, b in zip(*times, strict=True)),
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("kernel", type=Path)
    parser.add_argument("--before", type=Path, required=True)
    parser.add_argument("--before-kernel", type=Path, required=True)
    parser.add_argument("--pairs", type=int, default=128)
    args = parser.parse_args()
    if args.pairs < 1:
        parser.error("positive pairs required")
    spec = spec_from_file_location("qmtl_runtime.old_assessment", args.before)
    old = module_from_spec(spec)
    spec.loader.exec_module(old)
    with (
        Kernel(args.before_kernel) as initial,
        Kernel(args.kernel) as improved,
        tempfile.TemporaryFile(mode="w+") as log,
    ):
        variants = ((old.evaluate, initial), (evaluate, improved))
        results = {k: paired(variants, v, args.pairs, log) for k, v in cases()}
    print(
        json.dumps(
            dict(
                host=platform.platform(),
                python=platform.python_version(),
                warmups=3,
                pairs=args.pairs,
                kernels=[digest(k.read_bytes()) for k in (args.before_kernel, args.kernel)],
                results=results,
            ),
            sort_keys=True,
        )
    )


if __name__ == "__main__":
    main()
