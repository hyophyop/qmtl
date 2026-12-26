"""One sequential journal owner per process. Configuration is explicit on stdin."""

from __future__ import annotations

import argparse
from dataclasses import replace
import hashlib
import ssl
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
import signal
import sqlite3
import sys

from .config import Settings
from .events import Events
from .gateway import Gateway
from .journal import journal
from .kernel import Kernel
from .runs import Runs
from .transport import Failure, LIMIT, decode, encode, identifier
from .world import World

HANDLERS = {"gateway": Gateway, "world": World, "events": Events, "dag": Runs}


def request_handler(settings: Settings, owner, kernel: Kernel):
    drop_response: str | None = None

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_args):
            # Never echo request targets, headers or user data.
            pass

        def _one_header(self, name: str) -> str:
            values = self.headers.get_all(name, [])
            if len(values) != 1:
                raise Failure("invalid_input", stage="headers")
            return values[0]

        def _request(self) -> dict:
            nonlocal drop_response
            self.discard = False
            if self.path != "/v1" or "Transfer-Encoding" in self.headers:
                raise Failure("invalid_input", stage="http")
            length = self._one_header("Content-Length")
            if not length.isdecimal() or len(length) > 8 or not 0 < int(length) <= LIMIT:
                raise Failure("message_limit", stage="http")
            if self.headers.get_content_type() != "application/json":
                raise Failure("invalid_input", stage="http")
            body = decode(self.rfile.read(int(length)))
            if not isinstance(body, dict) or "op" not in body:
                raise Failure("invalid_input")
            op = identifier(body["op"])
            admin = op in (
                "permission",
                "interrupt",
                "inspect",
                "lose_response",
                "append",
                "transfer",
                "pause_ack",
            )
            peer = settings.authenticate(
                self._one_header("X-Qmtl-Project"), self._one_header("Authorization"), admin
            )
            if op == "health":
                return {
                    **settings.identity(),
                    "alive": True,
                    "kernel": kernel.alive(),
                    "journal": "open",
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
                drop_response = identifier(body.get("request_id"))
                return {"armed": True}
            result = owner.handle(peer, body, admin)
            if (
                settings.role == "gateway"
                and op == "submit"
                and drop_response is not None
                and body.get("request_id") == drop_response
            ):
                drop_response = None
                self.discard = True
            return result

        def do_POST(self):
            try:
                output = encode({"ok": True, "value": self._request()})
                if self.discard:
                    self.close_connection = True
                    return
                status = 200
            except Failure as error:
                output = encode(error.response())
                status = {"unauthorized": 401, "forbidden": 403, "request_conflict": 409}.get(
                    error.code, 422
                )
            except (OSError, sqlite3.Error):
                output = encode(Failure("outcome_unknown", stage=settings.role).response())
                status = 503
            try:
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(output)))
                self.end_headers()
                self.wfile.write(output)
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


def artifact(kernel: Path) -> str:
    """Fingerprint only executable inputs. Never include runtime credentials."""
    digest = hashlib.sha256()
    digest.update(sys.version.encode())
    for file in [kernel, *sorted(Path(__file__).parent.glob("*.py"))]:
        digest.update(file.name.encode() + b"\0")
        with file.open("rb") as data:
            digest.update(hashlib.file_digest(data, "sha256").digest())
    return digest.hexdigest()


def serve(settings: Settings):
    stopped = False
    settings = replace(settings, artifact=artifact(settings.kernel))
    tls = settings.tls.context() if settings.tls else None

    def request_stop(*_):
        nonlocal stopped
        stopped = True

    signal.signal(signal.SIGINT, request_stop)
    signal.signal(signal.SIGTERM, request_stop)
    with journal(settings) as db, Kernel(settings.kernel) as kernel:
        handler = HANDLERS[settings.role](settings, db, kernel)
        with Server(
            (settings.bind.host, settings.bind.port), request_handler(settings, handler, kernel)
        ) as server:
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
