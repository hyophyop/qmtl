"""Compare two release-mode Rust clients on identical, read-only HTTP responses."""

import argparse
import json
import os
import platform
import tempfile
from contextlib import ExitStack
from copy import deepcopy
from pathlib import Path

from .event_output_probe import driver, pairs
from .installed_wait_deadline import peer
from .request_recovery_probe import client
from .run_progress_probe import altered_row, altered_summary, prepare_run


def reader(process, profile, handle, expected):
    process.stdin.write(f"{profile}\n{handle.reference()}\n".encode())
    process.stdin.flush()
    assert json.loads(process.stdout.readline()) == handle.summary()
    if expected:
        process.stdin.write(b"altered\n")
        process.stdin.flush()
        assert process.stdout.readline().decode().strip() == expected

    def read():
        process.stdin.write(b"read\n")
        process.stdin.flush()
        return int(process.stdout.readline())

    return read


def measure(args, profile, channel, handle, name):
    def captured(body):
        return body, dict(ok=True, value=channel.call(body)), 0

    health = captured(dict(op="health"))
    lookup = captured(dict(op="lookup", run=handle.run))
    startup = [health, lookup]
    # Establish that Cargo really selected distinct readers before timing them.
    case = "altered_lots" if args.rows else "altered_price"
    if args.summaries:
        case = "altered_request"
        invalid = altered_summary(lookup[1]["value"])
        startup.append((lookup[0], dict(ok=True, value=invalid), 0))
    elif args.rows:
        if invalid := altered_row(name, lookup[1]["value"]):
            startup.append((lookup[0], dict(ok=True, value=invalid), 0))
    elif name in ("amount", "pair"):
        altered = deepcopy(lookup)
        key = "orders" if name == "amount" else "hypothetical"
        altered[1]["value"]["progress"][key][0][3] += 1
        startup.append(altered)
    witness = len(startup) == 3
    script = startup * 2 + [lookup] * (2 * (args.groups + 12))
    load = os.getloadavg()
    with peer(profile, script) as calls, ExitStack() as stack:

        def connect(path, expected):
            log = stack.enter_context(tempfile.TemporaryFile())
            child = stack.enter_context(driver(path, log))
            return reader(child, profile, handle, expected if witness else None)

        before, after = pairs(
            args.groups,
            args.reverse,
            [connect(args.before, "accepted"), connect(args.checked, "invalid_response")],
        )
    sizes = {(sent, received) for sent, received, _ in calls[2 * len(startup) :]}
    ((request, response),) = sizes
    return dict(
        case=name,
        cpu=platform.machine(),
        system=platform.system(),
        release=platform.release(),
        load=load,
        groups=args.groups,
        reverse=args.reverse,
        request_body=request,
        response_body=response,
        rows=handle.summary()["rows"],
        **{case: ["accepted", "invalid_response"] if witness else None},
        before=before,
        checked=after,
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("tools", type=Path)
    parser.add_argument("before", type=Path)
    parser.add_argument("checked", type=Path)
    check = parser.add_mutually_exclusive_group()
    check.add_argument("--summaries", action="store_true", help="Check requested placement")
    check.add_argument("--rows", action="store_true", help="Check a later invalid bid first")
    parser.add_argument("--groups", type=int, default=384)
    parser.add_argument("--reverse", action="store_true")
    args = parser.parse_args()
    if not __debug__ or args.groups < 2 or args.groups % 2:
        parser.error("Enable assertions and use a positive even sample count.")
    with client(args.tools.resolve()) as session, tempfile.TemporaryDirectory() as folder:
        for name in ("amount", "pair", "window", "review"):
            value = measure(
                args,
                Path(folder) / "reader.json",
                session._target.channel,
                prepare_run(session, name),
                name,
            )
            print(json.dumps(value), flush=True)


if __name__ == "__main__":
    main()
