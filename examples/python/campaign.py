"""Run B1 through the paper review flow. One user command per line."""

from dataclasses import replace
import json
from pathlib import Path
import sys
import time

from qmtl import (
    Backfill,
    Campaign,
    Execution,
    Failure,
    Load,
    Placement,
    Recording,
    Recovery,
    Session,
)
from strategies import declarations


def candidates(data: Path):
    strategy = declarations()["B1"]
    backfill = Backfill.read((data / "backfill.json").read_bytes())

    def read(slot):
        return Recording.read((data / f"{slot}.json").read_bytes())

    a = Campaign(strategy, read("A"), "desk", "A", backfill)
    return {
        "A": a,
        "warm": replace(a, slot="warm"),
        "B": replace(a, slot="B", recording=read("B"), placement=Placement.WORKER),
        "C": replace(a, slot="C", recording=read("C"), execution=Execution.REPLAY),
        "limit": replace(a, slot="limit", load=Load(budget_us=5000)),
        "host": replace(a, slot="host", load=Load(recovery=Recovery.HOST)),
    }


def emit(value):
    print(json.dumps(value, separators=(",", ":")), flush=True)


def main(args):
    started = time.monotonic_ns()
    authored = time.time_ns()
    match args:
        case ["local", path, control, data]:

            def connect():
                return Session.local(path, control=Path(control))
        case ["connect", profile, data]:

            def connect():
                return Session.connect(profile)
        case _:
            raise SystemExit("Use (local PROJECT CONTROL | connect PROFILE) DATA")

    cases = candidates(Path(data))
    built = (time.monotonic_ns() - started) // 1000
    with connect() as session:
        ready = session.ready()
        emit(
            {
                "ready": ready["campaign"],
                "artifact": ready["artifact"],
                "authored_ns": authored,
                "built_us": built,
                "ready_us": (time.monotonic_ns() - started) // 1000,
            }
        )
        for line in sys.stdin:
            try:
                match line.split():
                    case ["close"]:
                        return
                    case ["submit", slot] if slot in cases:
                        before = time.monotonic_ns()
                        sent = time.time_ns()
                        result = session.submit_campaign(cases[slot], request_id=slot)
                        emit(
                            {
                                **result,
                                "sent_ns": sent,
                                "roundtrip_us": (time.monotonic_ns() - before) // 1000,
                            }
                        )
                    case [action, slot] if action in ("lookup", "resume", "trace"):
                        query = {
                            "lookup": session.lookup,
                            "resume": session.resume,
                            "trace": session.trace,
                        }
                        emit(query[action](slot))
                    case _:
                        raise Failure("invalid_input", stage="example")
            except Failure as exc:
                emit(exc.response())


if __name__ == "__main__":
    main(sys.argv[1:])
