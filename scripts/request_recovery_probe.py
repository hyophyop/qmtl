"""Compare recovery and subsequent reads of an existing handle on two paper servers."""

import argparse
import json
import os
import platform
import tempfile
from contextlib import ExitStack, contextmanager
from itertools import permutations
from pathlib import Path
from time import perf_counter_ns

from qmtl import Quotes, Recording, Session, read_strategy
from qmtl.world import _run
from qmtl_runtime.transport import encode

from .composition_probe import age_sample
from .sdk_conformance import Installed, external
from .study_probe import traffic
from .trace_comparison_probe import describe, volume


@contextmanager
def client(tools):
    """Use each installed server's own interpreter, kernel and project."""
    env = {
        k: v
        for k, v in os.environ.items()
        if k
        not in {
            "PYTHONHOME",
            "PYTHONPATH",
            "QMTL_KERNEL",
            "QMTL_QUESTDB_JAR",
            "UV_PROJECT_ENVIRONMENT",
            "VIRTUAL_ENV",
        }
    }
    env.update(PATH=str(tools) + os.pathsep + env["PATH"], PYTHONNOUSERSITE="1")
    with tempfile.TemporaryDirectory() as tmp:
        install = Installed(Path(tmp), env, tools)
        with external(install, "paper") as (profile, _), Session.connect(profile) as session:
            yield session


def prepare(session, name):
    world = session.world("paper")
    if name == "q7":
        program, data = Quotes("X", 5, 12, 2, 1), "day1"
    else:
        declaration, tape, check = age_sample(512)
        program, data = read_strategy(encode(declaration)), Recording(tape)
    original = world.submit(program, data=data, request_id=name).wait()
    if name == "window":
        check(original.result()["rows"])
    report = original.summary()
    assert report["complete"] and report["live"] is False
    filename = name.encode().hex() + ".qref"
    (path,) = session._references.glob(".qmtl-requests-*/" + filename)
    return world, report, path.stat().st_size


def recoveries(previous, current, name, old, new):
    assert "reference_scope" not in previous.lookup(name)
    assert "reference_scope" in current.lookup(name)

    def unchecked():
        # The former read path still checked the grant and the returned receipt.
        return _run(old, previous._call(dict(op="lookup", request_id=name)))

    return {
        "original": (previous, unchecked),
        "fallback": (previous, lambda: old.lookup(name)),
        "scoped": (current, lambda: new.lookup(name)),
    }


def refreshes(previous, current, name, old, new):
    prior = old.lookup(name)
    latest = new.lookup(name)
    assert "reference_scope" in previous.lookup(run=prior.run)
    assert "reference_scope" not in current.lookup(run=latest.run)

    def by_request():
        receipt = prior.receipt
        reply = previous._call(dict(op="lookup", request_id=name))
        assert reply["receipt"] == receipt
        return _run(old, reply)

    return {
        "request": (previous, by_request),
        "pinned": (previous, prior._refresh),
        "direct": (current, latest._refresh),
    }


def timed(variants, groups, reverse, log):
    times = {key: [] for key in variants}
    orders = tuple(permutations(variants))
    if reverse:
        orders = orders[::-1]
    for n in range(-12, groups):
        for key in orders[n % len(orders)]:
            run_id, call = variants[key]
            start = perf_counter_ns()
            run = call()
            assert run.run == run_id
            log.write(encode([n, key, run.run]) + b"\n")
            log.flush()
            elapsed = perf_counter_ns() - start
            if n >= 0:
                times[key].append(elapsed)
    return {key: describe(samples) for key, samples in times.items()}


def validation(world, name, groups, reverse, log):
    """Hold transport and decoded response fixed. Include the former receipt parse."""
    held = world.lookup(name)
    response = world._session.lookup(run=held.run)

    def recheck():
        assert response["receipt"] == held.receipt
        return _run(world, response)

    def reuse():
        return _run(world, response, expected=held._accepted)

    assert recheck().summary() == reuse().summary() == held.summary()
    checks = {"recheck": (held.run, recheck), "reuse": (held.run, reuse)}
    return timed(checks, groups, reverse, log)


def measure(previous, current, name, groups, reverse, log, methods):
    old, baseline, size = prepare(previous, name)
    new, expected, current_size = prepare(current, name)
    assert size == current_size
    assert {k: v for k, v in baseline.items() if k != "run"} == {
        k: v for k, v in expected.items() if k != "run"
    }
    variants = methods(previous, current, name, old, new)
    stats, requests = {}, {}
    for key, (session, call) in variants.items():
        with traffic(session._target.channel) as (counts, sent):
            report = expected if session is current else baseline
            assert call().summary() == report
            requests[key] = (report["run"], call)
        stats[key] = volume(counts, sent)
        assert len(counts) == (2 if key == "fallback" else 1)
    for key, percentiles in timed(requests, groups, reverse, log).items():
        stats[key].update(percentiles)
    if methods is refreshes:
        stats["validation"] = validation(new, name, groups, reverse, log)
    return dict(case=name, rows=expected["rows"], reference_bytes=size, **stats)


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    for option in ("--previous", "--current"):
        cli.add_argument(option, type=Path, required=True, help="Installed runtime bin directory")
    cli.add_argument("--groups", type=int, default=510)
    cli.add_argument("--reverse", action="store_true")
    cli.add_argument("--handles", action="store_true", help="Refresh a receipted handle")
    args = cli.parse_args()
    if not __debug__ or args.groups < 6 or args.groups % 6:
        cli.error("Keep assertions enabled and choose a positive multiple of six.")
    with ExitStack() as stack:
        previous, current = [
            stack.enter_context(client(path.resolve())) for path in (args.previous, args.current)
        ]
        log = stack.enter_context(tempfile.TemporaryFile())
        for name in ("q7", "window"):
            result = measure(
                previous,
                current,
                name,
                args.groups,
                args.reverse,
                log,
                refreshes if args.handles else recoveries,
            )
            result.update(
                groups=args.groups,
                reverse=args.reverse,
                system=platform.system(),
                cpu=platform.machine(),
                python=platform.python_version(),
                load=os.getloadavg(),
            )
            print(json.dumps(result), flush=True)


if __name__ == "__main__":
    main()
