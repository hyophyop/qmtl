"""Measure a completed paper observation with and without a deadline, including logs."""

import argparse
import json
import os
import platform
import sys
import tempfile
from contextlib import ExitStack
from importlib import util
from pathlib import Path
from threading import Thread
from unittest.mock import patch

from .request_recovery_probe import client, prepare, timed
from .study_probe import traffic
from .trace_comparison_probe import volume


def baseline(folder):
    """Load only the trusted Python client. Transport and service stay fixed."""
    spec = util.spec_from_file_location("prior_sdk", folder / "__init__.py")
    sdk = util.module_from_spec(spec)
    sys.modules[spec.name] = sdk
    spec.loader.exec_module(sdk)
    return sdk.Session


def verify_reads(channel, variants, held, expected):
    """Check payloads and count client thread starts outside timed samples."""
    counts_by_path = {}
    starts = {}
    for label, (_, read) in variants.items():
        with traffic(channel) as (counts, sent):
            observed = read()
        assert observed.summary() == expected and observed.receipt == held.receipt
        assert len(counts) == 1
        counts_by_path[label] = volume(counts, sent)
        with patch.object(Thread, "start", autospec=True, side_effect=Thread.start) as start:
            for _ in range(12):
                assert read().summary() == expected
            starts[label] = start.call_count
    assert all(x == counts_by_path["fresh"] for x in counts_by_path.values())
    return counts_by_path["fresh"], starts


def measure(session, name, groups, reverse, log, previous=None):
    world, expected, _ = prepare(session, name)
    held = world.lookup(name)
    with ExitStack() as clients:
        variants = {"fresh": (held.run, held._refresh)}
        if previous is None:
            variants["sample"] = (held.run, lambda: held.wait(timeout=0))
        variants["deadline"] = (held.run, held.wait)
        if previous is not None:
            prior_session = clients.enter_context(
                previous(session._target, None, session._references)
            )
            prior = prior_session.world("paper").reopen(str(held.reference()))
            assert type(prior) is not type(held)
            variants["before"] = (prior.run, prior.wait)
        payload, starts = verify_reads(session._target.channel, variants, held, expected)
        load = os.getloadavg()
        measurements = timed(variants, groups, reverse, log)
    return dict(
        case=name,
        rows=expected["rows"],
        groups=groups,
        reverse=reverse,
        system=platform.system(),
        release=platform.release(),
        cpu=platform.machine(),
        python=platform.python_version(),
        load=load,
        traffic=payload,
        thread_starts_per_12_reads=starts,
        **measurements,
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tools", type=Path, required=True, help="Installed runtime bin directory")
    parser.add_argument("--groups", type=int, default=192)
    parser.add_argument("--reverse", action="store_true")
    parser.add_argument("--before", type=Path, help="Trusted earlier python/qmtl directory")
    args = parser.parse_args()
    if not __debug__ or args.groups < 6 or args.groups % 6:
        parser.error("Keep assertions enabled and choose a positive multiple of six.")
    previous = baseline(args.before) if args.before else None
    with client(args.tools.resolve()) as session, tempfile.TemporaryFile() as log:
        for name in ("q7", "window"):
            print(
                json.dumps(measure(session, name, args.groups, args.reverse, log, previous)),
                flush=True,
            )


if __name__ == "__main__":
    main()
