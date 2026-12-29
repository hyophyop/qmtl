"""Paired campaign reads on a private copy of a generated paper response."""

import argparse
from contextlib import ExitStack
from copy import deepcopy
from importlib import util
import json
import os
from pathlib import Path
import platform
import sys
import tempfile

from qmtl import Failure, Session
from qmtl_runtime.transport import encode

from scripts.event_output_probe import driver, pairs
from scripts.installed_wait_deadline import peer
from scripts.request_recovery_probe import timed
from scripts.wait_deadline_probe import baseline


def measurements(args, name, data):
    health, observations = data
    token, actual = observations[name]
    request = dict(op="lookup", run=actual["receipt"]["run"])
    altered = deepcopy(actual)
    altered["summary"]["recording"]["recorded_fills"] += 1
    startup = [
        (dict(op="health"), dict(ok=True, value=health), 0),
        (request, dict(ok=True, value=actual), 0),
        (request, dict(ok=True, value=altered), 0),
    ]
    script = startup * 2 + [startup[1]] * (2 * (args.groups + 12))
    load = os.getloadavg()
    with tempfile.TemporaryDirectory() as folder, ExitStack() as stack:
        path = Path(folder) / "reader.json"
        calls = stack.enter_context(peer(path, script))
        if args.rust:
            result = rust(args, stack, path, token, actual)
        else:
            result = python(args, stack, path, token, actual, request)
    ((up, down),) = {(u, d) for u, d, _ in calls[2 * len(startup):]}
    return dict(
        language="rust" if args.rust else "python", case=name, groups=args.groups,
        reverse=args.reverse, request_body=up, response_body=down, load=load,
        cpu=platform.machine(), system=platform.system(), release=platform.release(),
        mutated=[args.expect, "invalid_response"], **result,
    )


def before_python(folder):
    # baseline loads a separate SDK namespace. Keep its runtime-side summary
    # validator too. The HTTP transport and comparison field types are common.
    sdk = baseline(folder)
    spec = util.spec_from_file_location(
        "qmtl_runtime._prior_first_result", folder.parent / "qmtl_runtime" / "first_result.py"
    )
    module = util.module_from_spec(spec)
    spec.loader.exec_module(module)
    sys.modules["prior_sdk.world"].first_result = module
    return sdk


def python(args, stack, path, token, actual, request):
    api, validation = {}, {}
    for label, sdk, expected in (
        ("before", before_python(args.before.resolve()), args.expect),
        ("checked", Session, "invalid_response"),
    ):
        session = stack.enter_context(sdk.connect(path))
        paper = session.world("paper")
        handle = paper.reopen(token)
        assert encode(handle.summary()) == encode(actual["summary"])
        try:
            handle.wait(stage="accepted", timeout=0)
        except Failure as error:
            assert error.code == expected
        else:
            assert expected == "accepted"
        api[label] = handle.run, lambda run=handle: run.wait(stage="accepted", timeout=0)

        # Use the reader from each package including its receipt consistency check.
        root = sdk.__module__.split(".")[0]
        validate = sys.modules[root + ".session"]._validated_run
        observe = sys.modules[root + ".world"]._run

        def read(client=paper, held=handle, parse=validate, run=observe):
            value = parse(actual, request, actual["receipt"]["project"])
            return run(client, value, expected=held._accepted)

        assert encode(read().summary()) == encode(handle.summary())
        validation[label] = handle.run, read
    with tempfile.TemporaryFile() as log:
        return dict(
            api=timed(api, args.groups, args.reverse, log),
            validation=timed(validation, args.replays, args.reverse, log),
            replays=args.replays,
        )


def rust(args, stack, path, token, actual):
    def connect(binary, expected):
        log = stack.enter_context(tempfile.TemporaryFile())
        proc = stack.enter_context(driver(binary.resolve(), log))
        proc.stdin.write(f"{path}\n{token}\n".encode())
        proc.stdin.flush()
        assert encode(json.loads(proc.stdout.readline())) == encode(actual["summary"])
        proc.stdin.write(b"altered\n")
        proc.stdin.flush()
        assert proc.stdout.readline().decode().strip() == expected

        def read():
            proc.stdin.write(b"read\n")
            proc.stdin.flush()
            return int(proc.stdout.readline())

        return read

    before, checked = pairs(
        args.groups, args.reverse,
        [connect(args.before, args.expect), connect(args.rust, "invalid_response")],
    )
    return dict(api=dict(before=before, checked=checked))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("sample", type=Path)
    parser.add_argument("before", type=Path, help="Python qmtl directory or Rust reader binary")
    parser.add_argument("--rust", type=Path, help="Rust reader under test")
    parser.add_argument("--expect", choices=("accepted", "invalid_response"), default="accepted")
    parser.add_argument("--groups", type=int, default=384)
    parser.add_argument("--replays", type=int, default=1024)
    parser.add_argument("--reverse", action="store_true")
    options = parser.parse_args()
    if not __debug__ or any(n < 2 or n % 2 for n in (options.groups, options.replays)):
        parser.error("Keep assertions enabled and use even positive groups.")
    sample = json.loads(options.sample.read_bytes())
    for case in ("draft", "pending", "settled", "zero"):
        print(json.dumps(measurements(options, case, sample)), flush=True)
