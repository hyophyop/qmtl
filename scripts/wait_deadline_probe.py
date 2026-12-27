"""Measure a completed paper observation with and without a deadline, including logs."""

import argparse
import json
import os
import platform
import tempfile
from pathlib import Path

from .request_recovery_probe import client, prepare, timed
from .study_probe import traffic
from .trace_comparison_probe import volume


def measure(session, name, groups, reverse, log):
    world, expected, _ = prepare(session, name)
    held = world.lookup(name)
    variants = {
        "fresh": (held.run, held._refresh),
        "sample": (held.run, lambda: held.wait(timeout=0)),
        "deadline": (held.run, held.wait),
    }
    counts_by_path = {}
    for label, (_, read) in variants.items():
        with traffic(session._target.channel) as (counts, sent):
            observed = read()
        assert observed.summary() == expected and observed.receipt == held.receipt
        assert len(counts) == 1
        counts_by_path[label] = volume(counts, sent)
    assert all(x == counts_by_path["fresh"] for x in counts_by_path.values())
    return dict(
        case=name,
        rows=expected["rows"],
        groups=groups,
        reverse=reverse,
        system=platform.system(),
        release=platform.release(),
        cpu=platform.machine(),
        python=platform.python_version(),
        load=os.getloadavg(),
        traffic=counts_by_path["fresh"],
        **timed(variants, groups, reverse, log),
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tools", type=Path, required=True, help="Installed runtime bin directory")
    parser.add_argument("--groups", type=int, default=192)
    parser.add_argument("--reverse", action="store_true")
    args = parser.parse_args()
    if not __debug__ or args.groups < 6 or args.groups % 6:
        parser.error("Keep assertions enabled and choose a positive multiple of six.")
    with client(args.tools.resolve()) as session, tempfile.TemporaryFile() as log:
        for name in ("q7", "window"):
            print(json.dumps(measure(session, name, args.groups, args.reverse, log)), flush=True)


if __name__ == "__main__":
    main()
