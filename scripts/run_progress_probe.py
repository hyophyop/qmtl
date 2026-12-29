"""Pair checked progress with the prior SDK on one installed paper server."""

import argparse
import json
import os
import platform
import sys
import tempfile
from copy import deepcopy
from importlib import import_module, util
from pathlib import Path
from unittest.mock import patch

from qmtl import Quotes, Recording, campaign, evaluate, read_strategy, simulate
from qmtl_runtime.transport import Failure, encode

from .request_recovery_probe import client, prepare, timed
from .run_command_cases import bundle
from .study_probe import traffic
from .trace_comparison_probe import volume
from .wait_deadline_probe import baseline


def prepare_run(session, name):
    if name in ("amount", "pair"):
        spec = bundle()
        program, tape = spec["recordings"][name]
        action = simulate if name == "amount" else evaluate
        run = (
            session.world("paper")
            .submit(
                read_strategy(encode(program)), data=Recording(tape), action=action, request_id=name
            )
            .wait()
        )
        key = "orders" if name == "amount" else "hypothetical"
        assert run.result()[key] == [cmd for _, cmd in spec["expected"]["rows"][name]]
        return run
    if name == "review":
        run = session.world("paper").submit(
            Quotes("X", 5, 12, 2, 1), action=campaign("probe", "review"), request_id=name
        )
        assert run.summary()["state"] == "candidate"
        return run
    world, _, _ = prepare(session, name)
    return world.lookup(name)


def altered_row(name, original):
    """Use the same noninitial bid without changing either journal."""
    if name not in ("amount", "pair", "window"):
        return None
    source = Path(__file__).resolve().parents[1] / "contracts/fixtures/run_rows.json"
    spec = json.loads(source.read_bytes())
    index = spec["expected"]["bid"][name][0]
    changed = deepcopy(original)
    row = changed["progress"]["rows"][index - 1]
    assert row["intent"] == "bid" and row["lots"] > 0
    row["lots"] = -1
    return changed


def altered_summary(original):
    requested = original["receipt"]["binding"]["requested"]
    assert requested == original["summary"]["requested"]
    other = "local" if requested == "worker" else "worker"
    return dict(original, summary=dict(original["summary"], requested=other))


def measure(session, previous, name, args, log):
    held = prepare_run(session, name)
    old = previous.world("paper").reopen(str(held.reference()))
    variants = {"before": (old.run, old._refresh), "checked": (held.run, held._refresh)}
    channel = session._target.channel
    volumes = []
    for _, read in variants.values():
        with traffic(channel) as (counts, sent):
            observed = read()
        assert observed.receipt == held.receipt and observed.summary() == held.summary()
        assert len(counts) == 1
        volumes.append(volume(counts, sent))
    assert volumes[0] == volumes[1]
    load = os.getloadavg()
    roundtrip = timed(variants, args.groups, args.reverse, log)
    lookup = dict(op="lookup", run=held.run)
    captured = channel.call(lookup)

    def replay(target, body):
        assert target is channel and body == lookup
        return captured

    witness = {}
    if args.summaries:
        bad = altered_summary(captured)
    else:
        bad = altered_row(name, captured) if args.rows else None
    if bad:
        with patch.object(type(channel), "call", return_value=bad):
            assert old._refresh().run == old.run
            try:
                held._refresh()
            except Failure as error:
                assert error.code == "invalid_response"
            else:
                raise AssertionError("accepted inconsistent response")
            witness["altered_request" if args.summaries else "altered_lots"] = ["accepted", "invalid_response"]
    with patch.object(type(channel), "call", replay):
        validation = timed(variants, args.replays, args.reverse, log)
    return dict(
        case=name,
        rows=held.summary()["rows"],
        commands=held.summary()["commands"],
        hypothetical=held.summary()["hypothetical"],
        python=platform.python_version(),
        system=platform.system(),
        release=platform.release(),
        cpu=platform.machine(),
        load=load,
        reverse=args.reverse,
        groups=args.groups,
        replays=args.replays,
        traffic=volumes[0],
        roundtrip=roundtrip,
        validation=validation,
        **witness,
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tools", type=Path, required=True, help="Installed runtime bin directory")
    parser.add_argument(
        "--before", type=Path, required=True, help="Trusted prior python/qmtl directory"
    )
    parser.add_argument("--reverse", action="store_true")
    check = parser.add_mutually_exclusive_group()
    check.add_argument("--summaries", action="store_true", help="Check requested placement")
    check.add_argument("--rows", action="store_true", help="Check a later invalid bid first")
    parser.add_argument("--commands", action="store_true", help="Include orders and amendments")
    parser.add_argument("--groups", type=int, default=384)
    parser.add_argument("--replays", type=int, default=4096)
    args = parser.parse_args()
    if not __debug__ or any(n <= 0 or n % 2 for n in (args.groups, args.replays)):
        parser.error("Keep assertions enabled and use even positive sample counts.")
    prior = baseline(args.before)
    # The projection belongs to both packages. Compare each SDK with its own
    # reader while keeping the transport, server and captured payload fixed.
    source = args.before.parent / "qmtl_runtime" / "__init__.py"
    spec = util.spec_from_file_location("prior_runtime", source)
    runtime = util.module_from_spec(spec)
    sys.modules[spec.name] = runtime
    spec.loader.exec_module(runtime)
    sys.modules["prior_sdk.world"].first_result = import_module("prior_runtime.first_result")
    if args.rows:
        fields = import_module("prior_runtime.comparison_fields")
        sys.modules["prior_sdk.run_progress"].same_command = fields.same_command
    with (
        client(args.tools.resolve()) as session,
        prior(session._target, None, session._references) as previous,
        tempfile.TemporaryFile() as log,
    ):
        cases = (
            ("amount", "pair", "window", "review")
            if args.commands or args.rows or args.summaries
            else ("q7", "window", "review")
        )
        for name in cases:
            print(json.dumps(measure(session, previous, name, args, log)), flush=True)


if __name__ == "__main__":
    main()
