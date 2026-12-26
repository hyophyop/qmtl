"""Declare once, then replay the same saved inputs locally or through an operator profile."""

from dataclasses import replace
import json
from pathlib import Path
import sys
import time

from qmtl import (
    Cross,
    Expression,
    Placement,
    Quotes,
    Recording,
    Registration,
    Session,
    Target,
    Trial,
    TrialKind,
)


def declarations():
    b = Quotes("X", minimum=5, maximum=12, ceiling=2, lots=1)
    b1 = replace(b, ttl_ms=100)
    penalty = Expression("max", (Expression("signal"), Expression("constant", 0)))
    edge = Expression("subtract", (Expression("spread"), penalty))
    return {
        "A": Target("X", threshold=9, lots=8),
        "B": b,
        "B1": b1,
        "M": Cross("X", "Y", minimum=2, lots=1, ttl_ms=100),
        "registered": replace(b1, operation=Registration("netEdge", 1, edge)),
    }


def main(args):
    start = time.monotonic_ns()
    strategies = declarations()
    if args == ["declare"]:
        return {name: strategy.wire() for name, strategy in strategies.items()}
    if len(args) != 5 or args[0] not in ("local", "connect"):
        raise SystemExit("Use declare or (local PROJECT | connect PROFILE) INPUT.json NAME ID")
    mode, path, filename, name, request_id = args
    recording = Recording.read(Path(filename).read_bytes())
    trial = Trial(strategies[name], recording)
    built = time.monotonic_ns()
    with Session.local(path) if mode == "local" else Session.connect(path) as session:
        ready = time.monotonic_ns()
        history = session.run_strategy(
            replace(trial, kind=TrialKind.EVALUATE), request_id=request_id + "-eval"
        )
        evaluated = time.monotonic_ns()
        local = session.run_strategy(trial, request_id=request_id)
        simulated = time.monotonic_ns()
        worker = session.run_strategy(
            replace(trial, placement=Placement.WORKER), request_id=request_id + "-worker"
        )
        resumed = session.resume(request_id)
        stopped = session.withdraw(local["receipt"]["run"], request_id=request_id + "-stop")
        return {
            "definition": trial.strategy.wire(),
            "evaluation": history,
            "local": local,
            "worker": worker,
            "resumed": resumed,
            "withdrawal": stopped,
            "after": session.lookup(request_id),
            "elapsed_us": [(t - start) // 1000 for t in (built, ready, evaluated, simulated)],
        }


if __name__ == "__main__":
    print(json.dumps(main(sys.argv[1:]), separators=(",", ":")))
