"""Compare a request lookup, a fresh run reference and a handle held in memory."""

import argparse
import json
import os
import platform
import tempfile
from pathlib import Path

from qmtl import RunReference
from qmtl.run_reference import receipt_bytes
from qmtl_runtime.transport import encode

from .request_recovery_probe import client, prepare, timed
from .study_probe import traffic
from .trace_comparison_probe import volume


def measure(session, name, groups, reverse, log):
    world, expected, saved = prepare(session, name)
    held = world.lookup(name)
    key = held.reference()
    token = str(key)
    assert RunReference.parse(token) == key
    assert len(token) == 105

    variants = {
        "request": (held.run, lambda: world.lookup(name)),
        "reopen": (held.run, lambda: world.reopen(token)),
        "held": (held.run, held._refresh),
    }
    result = {}
    for label, (_, call) in variants.items():
        with traffic(session._target.channel) as (counts, sent):
            observed = call()
        assert observed.summary() == expected
        assert observed.receipt == held.receipt
        assert len(counts) == 1
        result[label] = volume(counts, sent)
    for label, metrics in timed(variants, groups, reverse, log).items():
        result[label].update(metrics)

    def reencode():
        return RunReference._from_bytes(held.run, receipt_bytes(held.receipt))

    assert reencode() == key
    offline = {
        "reencode": (held.run, reencode),
        "issue": (held.run, held.reference),
        "parse": (held.run, lambda: RunReference.parse(token)),
    }
    return dict(
        case=name,
        rows=expected["rows"],
        reference_bytes=saved,
        token_bytes=len(token),
        receipt_bytes=len(encode(held.receipt)),
        groups=groups,
        reverse=reverse,
        offline=timed(offline, groups * 8, reverse, log),
        **result,
        system=platform.system(),
        cpu=platform.machine(),
        python=platform.python_version(),
        load=os.getloadavg(),
    )


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--tools", type=Path, required=True, help="Installed runtime bin directory")
    cli.add_argument("--groups", type=int, default=510)
    cli.add_argument("--reverse", action="store_true")
    args = cli.parse_args()
    if not __debug__ or args.groups < 6 or args.groups % 6:
        cli.error("Keep assertions enabled and choose a positive multiple of six.")
    with client(args.tools.resolve()) as session, tempfile.TemporaryFile() as log:
        for name in ("q7", "window"):
            result = measure(session, name, args.groups, args.reverse, log)
            print(json.dumps(result), flush=True)


if __name__ == "__main__":
    main()
