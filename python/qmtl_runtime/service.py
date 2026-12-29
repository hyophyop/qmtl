"""One sequential journal owner per process. Configuration is explicit on stdin."""

from __future__ import annotations

import argparse
from contextlib import closing, contextmanager
from dataclasses import replace
import select
import ssl
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
import signal
import sqlite3
import sys

from .admission import admissions, reads
from .artifact import artifact
from .config import Settings
from .events import Events
from .gateway import Gateway
from .journal import journal
from .kernel import Kernel
from .reply_loss import ReplyLoss
from .runs import Runs
from .subscriptions import DAG_RECORDINGS
from .transport import Failure, LIMIT, decode, encode, identifier
from .world import World


@contextmanager
def application(settings: Settings, db: sqlite3.Connection, kernel: Kernel):
    match settings.role:
        case "gateway":
            with (
                admissions(settings.channel("world")) as admit,
                reads(settings.channel("dag")) as confirm,
            ):
                yield Gateway(settings, db, kernel, admit, confirm)
        case "dag":
            with admissions(settings.channel("world")) as admit:
                runs = Runs(settings, db, kernel, admit)
                with closing(runs.markets):
                    yield runs
        case "events":
            yield Events(settings, db, kernel)
        case "world":
            yield World(settings, db, kernel)


def request_handler(settings: Settings, owner, kernel: Kernel):
    loss: ReplyLoss | None = None

    class Handler(BaseHTTPRequestHandler):
        retain = False
        omitted: int | None = 0
        disable_nagle_algorithm = settings.role in ("world", "dag")

        def handle(self):
            # Each admitted message returns to the selector. An idle reader
            # cannot block operator calls or another reader.
            self.close_connection = True
            self.handle_one_request()

        def log_message(self, *_args):
            # Never echo request targets, headers or user data.
            pass

        def _one_header(self, name: str) -> str:
            values = self.headers.get_all(name, [])
            if len(values) != 1:
                raise Failure("invalid_input", stage="headers")
            return values[0]

        def _body(self) -> dict:
            if self.path != "/v1" or "Transfer-Encoding" in self.headers:
                raise Failure("invalid_input", stage="http")
            size = self._one_header("Content-Length")
            if not size.isdecimal() or len(size) > 8 or not 0 < int(size) <= LIMIT:
                raise Failure("message_limit", stage="http")
            if self.headers.get_content_type() != "application/json":
                raise Failure("invalid_input", stage="http")
            length = int(size)
            raw = self.rfile.read(length)
            if len(raw) != length:
                raise Failure("invalid_input", stage="http")
            body = decode(raw)
            if not isinstance(body, dict) or "op" not in body:
                raise Failure("invalid_input")
            return body

        def _request(self) -> dict:
            nonlocal loss
            body = self._body()
            op = identifier(body["op"])
            admin = op in (
                "permission",
                "review",
                "portfolio",
                "interrupt",
                "inspect",
                "lose_response",
                "append",
                "transfer",
                "pause_ack",
                *DAG_RECORDINGS,
                "policy_check",
                "hold_stage",
            )
            peer = settings.authenticate(
                self._one_header("X-Qmtl-Project"), self._one_header("Authorization"), admin
            )
            if settings.role != "gateway" and self._one_header("X-Qmtl-Artifact") != settings.artifact:
                raise Failure("configuration_mismatch", stage="artifact")
            can_reuse = (settings.role == "world" and op == "admit") or (
                settings.role == "dag" and op == "study" and body.get("operation") == "confirm"
            )
            pool = self.server if isinstance(self.server, ReaderServer) else None
            if pool and pool.reused and not can_reuse:
                raise Failure("invalid_input", stage="http")
            if op == "health":
                return {
                    **settings.identity(),
                    "alive": True,
                    "kernel": kernel.alive(),
                    "journal": "open",
                    **({"review_capabilities": settings.review.wire()} if settings.role == "world" else {}),
                }
            if op == "ready" and settings.role != "gateway":
                if settings.role == "world":
                    return {
                        **settings.identity(),
                        "admission": kernel.alive(),
                        "policy": "project_research",
                        "trade": False,
                    }
                if settings.role == "events":
                    status = owner.handle(peer, {"op": "status"}, False)
                    return {**settings.identity(), **status, "delivery": kernel.alive()}
                return {
                    **settings.identity(),
                    **owner.handle(
                        peer, {"op": "status", "subject": identifier(body.get("subject"))}, False
                    ),
                }
            if settings.role == "gateway" and admin and op == "lose_response":
                if body == {"op": op, "fault": "finish"} and loss is not None:
                    matches = loss.matches
                    loss = None
                    return {"matches": matches}
                loss = ReplyLoss.parse(body)
                return {"armed": True}
            result = owner.handle(peer, body, admin)
            if (
                pool
                and can_reuse
                and self.request_version == "HTTP/1.1"
                and not self.headers.get_all("Connection")
                and pool.has_room()
            ):
                self.protocol_version = "HTTP/1.1"
            if loss is not None:
                loss, self.omitted = loss.observe(body, result.get("receipt"))
            return result

        def do_POST(self):
            try:
                output = encode({"ok": True, "value": self._request()})
                status = 200
            except Failure as error:
                output = encode(error.response())
                status = {"unauthorized": 401, "forbidden": 403, "request_conflict": 409}.get(
                    error.code, 422
                )
            except (OSError, sqlite3.Error):
                output = encode(Failure("outcome_unknown", stage=settings.role).response())
                status = 503
            if self.omitted is None:
                return
            try:
                # Keep JSON replies independent of the server and Python version.
                self.log_request(status)
                self.send_response_only(status)
                self.send_header("Date", self.date_time_string())
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(output) + self.omitted))
                self.end_headers()
                self.wfile.write(output)
                self.retain = status == 200 and self.protocol_version == "HTTP/1.1"
            except OSError:
                # Lost reply. Ownership and receipt are unaffected.
                return

    return Handler


class Server(HTTPServer):
    allow_reuse_address = True
    tls: ssl.SSLContext | None = None

    def get_request(self):
        sock, address = super().get_request()
        sock.settimeout(3)
        if self.tls:
            try:
                sock = self.tls.wrap_socket(sock, server_side=True)
            except BaseException:
                sock.close()
                raise
        return sock, address

    def handle_error(self, request, client_address):
        print("request processing failed", file=sys.stderr, flush=True)


class ReaderServer(Server):
    """Return to the selector between messages for owner ticks and other clients."""

    def __init__(self, address, handler, *, role: str):
        self.limit = {"world": 2, "dag": 1}[role]
        self.reused = False
        self.idle = {}
        super().__init__(address, handler)

    def has_room(self) -> bool:
        return len(self.idle) < self.limit

    def handle_request(self):
        ready, _, _ = select.select([self.socket, *self.idle], [], [], self.timeout)
        for source in ready:
            self.reused = source is not self.socket
            if not self.reused:
                try:
                    request, peer = self.get_request()
                except OSError:
                    continue
            else:
                request, peer = source, self.idle.pop(source)
            try:
                handler = self.RequestHandlerClass(request, peer, self)
                if handler.retain:
                    self.idle[request] = peer
            except Exception:
                self.handle_error(request, peer)
            finally:
                if request not in self.idle:
                    self.shutdown_request(request)

    def server_close(self):
        for request in self.idle:
            self.shutdown_request(request)
        self.idle.clear()
        super().server_close()


def listener(settings: Settings, handler) -> Server:
    endpoint = (settings.bind.host, settings.bind.port)
    if not settings.tls and settings.role in ("world", "dag"):
        return ReaderServer(endpoint, handler, role=settings.role)
    return Server(endpoint, handler)


def serve(settings: Settings):
    stopped = False
    settings = replace(settings, artifact=artifact(settings.kernel))
    tls = settings.tls.context() if settings.tls else None

    def request_stop(*_):
        nonlocal stopped
        stopped = True

    signal.signal(signal.SIGINT, request_stop)
    signal.signal(signal.SIGTERM, request_stop)
    with (
        journal(settings) as db,
        Kernel(settings.kernel) as kernel,
        application(settings, db, kernel) as handler,
        listener(settings, request_handler(settings, handler, kernel)) as server,
    ):
        server.tls = tls
        server.timeout = 0.015
        while not stopped:
            server.handle_request()
            handler.tick()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, help="private JSON configuration, default stdin")
    args = parser.parse_args()
    try:
        if args.config:
            if args.config.stat().st_mode & 0o077:
                raise Failure("invalid_configuration", stage="private_file")
            raw = args.config.read_bytes()
        else:
            raw = sys.stdin.buffer.read(LIMIT + 1)
        serve(Settings.parse(decode(raw)))
        return 0
    except Failure as error:
        print(str(error), file=sys.stderr)
    except (OSError, sqlite3.Error):
        print("Cannot start service. Check the executable, journal and bind address.", file=sys.stderr)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
