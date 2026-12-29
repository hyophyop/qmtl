"""Paired checks of the same paper recordings and bounded comparison reports."""

import argparse
from contextlib import ExitStack
from importlib import import_module, util
import json
import os
from pathlib import Path
import platform
import sys
import tempfile
from time import perf_counter_ns

from installed_comparison_state import recorded
from installed_wait_deadline import peer
from qmtl_runtime.transport import encode
from scripts.comparison_state_cases import bundle, edits
from scripts.event_output_probe import driver, pairs
from scripts.request_recovery_probe import client
from scripts.study_probe import traffic
from scripts.trace_comparison_probe import volume


def earlier(directory):
    path = directory.resolve() / "qmtl_runtime/__init__.py"
    spec = util.spec_from_file_location("earlier_runtime", path)
    package = util.module_from_spec(spec)
    sys.modules[spec.name] = package
    spec.loader.exec_module(package)
    return spec.name


def phases(package, runs, report):
    traces = import_module(package + ".trace_comparison")
    replies = import_module(package + ".comparison_reply")
    receipts = [side["receipt"] for side in runs]
    envelope = {k: report[k] for k in ("world", "project", "read_version")}

    def client_read():
        return replies.check(report, *receipts)

    def combined():
        # Compare both full prefixes. The gateway and SDK each check the resulting report.
        result = traces.compare(
            *(traces.Observation.read(run["receipt"], run["progress"]) for run in runs)
        )
        checked = replies.check(dict(result, **envelope), *receipts)
        return replies.check(checked, *receipts)

    return client_read, combined


def timed(call, report, log):
    def measure():
        start = perf_counter_ns()
        value = call()
        assert value["left"]["run"] == report["left"]["run"]
        assert value["right"]["run"] == report["right"]["run"]
        log.write(encode(value["aligned"]) + b"\n")
        log.flush()
        elapsed = perf_counter_ns() - start
        assert value == report
        return elapsed

    return measure


def rust_reader(proc, profile, refs, report, witness):
    proc.stdin.write(f"{profile}\n{refs[0]}\n{refs[1]}\n".encode())
    proc.stdin.flush()
    assert json.loads(proc.stdout.readline()) == report
    if witness:
        proc.stdin.write(b"altered\n")
        proc.stdin.flush()
        assert proc.stdout.readline().decode().strip() == witness

    def read():
        proc.stdin.write(b"read\n")
        proc.stdin.flush()
        return int(proc.stdout.readline())

    return read


def rust_pairs(args, profile, startup, refs, witness):
    query, answer, _ = startup[-1]
    report = answer["value"]
    if witness is not None:
        startup = [*startup, (query, dict(ok=True, value=witness), 0)]
    script = startup * 2 + [(query, answer, 0)] * (2 * (args.groups + 12))
    with peer(profile, script) as calls, ExitStack() as stack:
        def connect(path, expected):
            log = stack.enter_context(tempfile.TemporaryFile())
            proc = stack.enter_context(driver(path, log))
            return rust_reader(proc, profile, refs, report, expected if witness else None)

        result = pairs(args.groups, args.reverse, [
            connect(args.previous, "accepted"), connect(args.reader, "invalid_response")
        ])
    ((sent, received),) = {
        (s, r) for s, r, _ in calls[len(startup) * 2:]
    }
    return sent, received, result


def measure(args, profile, session, prior, log, spec, name):
    world = session.world("paper")
    channel = session._target.channel
    left, right, report = recorded(world, spec, name)

    def captured(request):
        return request, dict(ok=True, value=channel.call(request)), 0

    health = captured(dict(op="health"))
    lookups = [captured(dict(op="lookup", run=h.run)) for h in (left, right)]
    runs = [response["value"] for _, response, _ in lookups]
    compare = dict(op="compare", world="paper", left=left.run, right=right.run)
    with traffic(channel) as (counts, sent):
        assert left.compare(right) == report
    assert len(counts) == 1
    sizes = volume(counts, sent)
    samples = {}
    load = os.getloadavg()
    variants = [phases(p, runs, report) for p in (prior, "qmtl_runtime")]
    for label, calls in zip(("client", "combined"), zip(*variants, strict=True), strict=True):
        samples[label] = pairs(
            args.replays, args.reverse, [timed(call, report, log) for call in calls]
        )
    changes = dict(edits(spec, name, report))
    label = {"late": "seed_convergence", "slot": "ahead", "units": "numeric_seed"}.get(name)
    tx, rx, samples["rust"] = rust_pairs(
        args, profile, [health, *lookups, (compare, dict(ok=True, value=report), 0)],
        (left.reference(), right.reference()), changes.get(label),
    )
    assert (tx, rx) == (sizes["request_body"], sizes["response_body"])
    return dict(
        case=name, rows=report["aligned"], witness=label, traffic=sizes,
        cpu=platform.machine(), system=platform.system(), release=platform.release(),
        python=platform.python_version(), load=load,
        groups=args.groups, replays=args.replays, reverse=args.reverse,
        **samples,
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("tools", type=Path)
    parser.add_argument("before", type=Path, help="Trusted earlier python directory")
    parser.add_argument("previous", type=Path, help="Earlier comparison_state_cost")
    parser.add_argument("reader", type=Path, help="Candidate comparison_state_cost")
    parser.add_argument("--groups", type=int, default=384)
    parser.add_argument("--replays", type=int, default=2048)
    parser.add_argument("--reverse", action="store_true")
    args = parser.parse_args()
    if not __debug__ or any(n <= 0 or n % 2 for n in (args.groups, args.replays)):
        parser.error("Use even positive sample counts with assertions enabled.")
    prior = earlier(args.before)
    spec = bundle()
    with (
        client(args.tools.resolve()) as session,
        tempfile.TemporaryDirectory() as tmp,
        tempfile.TemporaryFile() as log,
    ):
        profile = Path(tmp) / "read.json"
        for name in ("slot", "units", "late", "window"):
            data = measure(args, profile, session, prior, log, spec, name)
            print(json.dumps(data), flush=True)


if __name__ == "__main__":
    main()
