"""Single-shot and JSON-lines commands using the public SDK."""

from __future__ import annotations

import argparse
from pathlib import Path
import sys

from qmtl_runtime.transport import Failure, decode, encode, fields
from .graph import ObserveThree, PublishDemo, Tags
from .session import Session


def example(name: str):
    tags = Tags(["demo", "quote"])
    if name == "publish":
        return PublishDemo(tags)
    if name == "analyze":
        return ObserveThree(tags)
    raise Failure("unsupported_operation", stage="example")


def execute(session: Session, request: dict) -> dict:
    if not isinstance(request, dict):
        raise Failure("invalid_input")
    op = request.get("op")
    if op == "ready":
        fields(request, {"op"})
        return session.ready()
    if op == "preview_orders":
        fields(request, {"op", "snapshot", "intent"}, {"previous"})
        if "previous" in request and not isinstance(request["previous"], str):
            raise Failure("invalid_input")
        return session.preview_orders(request["snapshot"], request["intent"], previous=request.get("previous"))
    if op == "submit":
        fields(request, {"op", "request_id"}, {"dag", "example", "world"})
        params = {"request_id": request["request_id"], "world": request.get("world", "research")}
        if ("dag" in request) == ("example" in request):
            raise Failure("invalid_input")
        if "dag" in request:
            return session.submit_wire(request["dag"], **params)
        return session.submit(example(request["example"]), **params)
    if op in ("resume", "lookup", "trace"):
        fields(request, {"op"}, {"request_id", "run"})
        action = {"resume": session.resume, "lookup": session.lookup, "trace": session.trace}[op]
        return action(request.get("request_id"), run=request.get("run"))
    if op == "wait":
        fields(request, {"op", "request_id"})
        return session.wait(request["request_id"])
    if op in ("order", "promote"):
        fields(request, {"op", "world"})
        return session._call(request)
    raise Failure("unsupported_operation", stage="command")


def demo(session: Session) -> dict:
    first = session.submit(example("publish"), request_id="publish")
    second = session.submit(example("analyze"), request_id="analyze")
    if second["progress"]["state"] in ("following", "waiting_history"):
        second = session.wait("analyze")
    return {"mode": session.mode, "publish": first, "analyze": second}


def output(value: dict):
    sys.stdout.buffer.write(encode(value) + b"\n")
    sys.stdout.buffer.flush()


def main() -> int:
    parser = argparse.ArgumentParser(prog="qmtl")
    parser.add_argument(
        "command",
        choices=[
            "demo",
            "init",
            "ready",
            "publish",
            "analyze",
            "submit",
            "lookup",
            "resume",
            "trace",
            "client",
        ],
    )
    target = parser.add_mutually_exclusive_group(required=True)
    target.add_argument("--project", type=Path)
    target.add_argument("--profile", type=Path)
    parser.add_argument("--control", type=Path, help="private local rehearsal socket")
    parser.add_argument("--world", choices=["research", "paper"])
    parser.add_argument("--feed", choices=["guided", "continuous"])
    parser.add_argument("--id", dest="request_id")
    parser.add_argument("--run")
    parser.add_argument("--dag", type=Path)
    args = parser.parse_args()
    if args.world and args.command != "submit":
        parser.error("--world requires submit")
    try:
        if args.profile and (args.feed or args.control):
            raise Failure("invalid_configuration", stage="feed")
        with (
            Session.connect(args.profile)
            if args.profile
            else Session.local(args.project, feed=args.feed or "guided", control=args.control)
        ) as session:
            if args.command == "client":
                for line in sys.stdin.buffer:
                    try:
                        output({"ok": True, "value": execute(session, decode(line))})
                    except Failure as error:
                        output(error.response())
                return 0
            if args.command == "demo":
                value = demo(session)
            elif args.command in ("init", "ready"):
                value = session.ready()
            elif args.command in ("lookup", "resume", "trace"):
                action = {"resume": session.resume, "lookup": session.lookup, "trace": session.trace}[
                    args.command
                ]
                value = action(args.request_id, run=args.run)
            elif args.command == "submit":
                if not args.request_id or not args.dag:
                    raise Failure("invalid_input", stage="arguments")
                value = session.submit_wire(
                    decode(args.dag.read_bytes()),
                    request_id=args.request_id,
                    world=args.world or "research",
                )
            else:
                req = args.request_id or args.command
                value = session.submit(example(args.command), request_id=req)
                if args.command == "analyze" and value["progress"]["state"] == "following":
                    value = session.wait(req)
            output({"ok": True, "value": value})
            if args.command == "demo" and not value["analyze"]["progress"]["complete"]:
                return 2
            return 0
    except Failure as error:
        output(error.response())
    except OSError:
        output(Failure("invalid_configuration", stage="file").response())
    except KeyboardInterrupt:
        return 130
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
