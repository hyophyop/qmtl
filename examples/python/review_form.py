"""Prepare one paper operator instruction offline from a fresh lookup.

Review the receipt and proposed contents before applying the resulting file.
This script neither reads a credential nor sends anything to a service.
"""

import argparse
from hashlib import sha256
from pathlib import Path
import sys
import time

from qmtl.campaign import response_matches
from qmtl_runtime.assessment import MAX_LOTS
from qmtl_runtime.campaign_observation import SIGNALS, Observation
from qmtl_runtime.transport import Failure, LIMIT, decode, encode, fields, identifier, natural


def instruction(value: dict, key: str, action: str, options: dict) -> dict:
    receipt = value["receipt"]
    progress = value["progress"]
    if (
        receipt["world"] != "paper"
        or receipt["action"] != "campaign"
        or receipt["accepted"] is not True
        or progress.get("decision") is None
        or not response_matches(progress, receipt)
        or sha256(encode(progress["binding"])).hexdigest() != progress["proof"]
    ):
        raise Failure("different_lineage", stage="review")
    if action == "tick":
        Observation.read(fields(options, {"cut", "scope", *SIGNALS}))
    if action == "approve":
        if options["account"] != progress["binding"]["account"]:
            raise Failure("outside_approval", stage="review")
        if not natural(options["maximum"]) or options["maximum"] > MAX_LOTS:
            raise Failure("outside_approval", stage="review")
        natural(options["expires"])
    return dict(
        op="review",
        id=identifier(key),
        action=action,
        run=identifier(receipt["run"]),
        revision=progress["decision"]["revision"],
        proof=progress["proof"],
        **options,
    )


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("input", type=Path, help="A qmtl lookup response")
    cli.add_argument("id", help="A new operator event ID")
    actions = cli.add_subparsers(dest="action", required=True)
    approve = actions.add_parser("approve")
    approve.add_argument("--account", required=True)
    approve.add_argument("--maximum", type=int, required=True)
    approve.add_argument("--seconds", type=int, required=True)
    actions.add_parser("activate")
    actions.add_parser("recheck")
    actions.add_parser("tick").add_argument("--observation", type=Path, required=True)
    stop = actions.add_parser("stop")
    stop.add_argument("--scope", choices=("strategy", "account", "world"), required=True)
    notice = actions.add_parser("notice")
    notice.add_argument("--notice", required=True)
    notice.add_argument("--target", help="Original new or cancel request ID for this notice")
    args = cli.parse_args()
    try:
        with args.input.open("rb") as stream:
            read = decode(stream.read(LIMIT + 1))
        options = {}
        if args.action == "tick":
            with args.observation.open("rb") as stream:
                options = decode(stream.read(LIMIT + 1))
        if args.action == "approve":
            if args.seconds <= 0:
                raise Failure("expired", stage="review")
            options = dict(
                account=identifier(args.account),
                maximum=args.maximum,
                expires=time.time_ns() + args.seconds * 1_000_000_000,
            )
        if args.action == "stop":
            options = dict(scope=args.scope)
        if args.action == "notice":
            options = dict(notice=identifier(args.notice))
            if args.target is not None:
                options["target"] = identifier(args.target)
        value = read["value"] if read.get("ok") is True else read
        result = instruction(value, args.id, args.action, options)
    except (AttributeError, KeyError, TypeError, ValueError, Failure, OSError) as error:
        reason = error if isinstance(error, Failure) else Failure("invalid_input", stage="review")
        raise SystemExit(str(reason)) from None
    sys.stdout.buffer.write(encode(result) + b"\n")


if __name__ == "__main__":
    main()
