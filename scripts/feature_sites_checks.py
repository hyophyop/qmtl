"""Offline inspection and connected negotiation through both installed SDKs."""

import json
import secrets
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, HTTPServer
from threading import Thread

from .event_checks import clients, store
from .feature_sites_cases import WANT, declarations, refusals
from .sdk_conformance import Installed, emit, external


@contextmanager
def limited_peer(folder, absent):
    """Only the connection handshake is expected to cross this boundary."""
    folder.mkdir(mode=0o700)
    messages = []
    supported = {"d1@1", "authoring@1", "recording@1", "campaign@1"}
    supported.update(feature for uses in WANT["uses"].values() for feature, _ in uses)
    handshake = dict(
        project="featurecheck",
        service="gateway",
        protocol=2,
        mode="distributed",
        kernel=True,
        features=sorted(supported.difference(absent), reverse=True),
    )

    class Peer(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_POST(self):
            request = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            messages.append(request["op"])
            payload = json.dumps({"ok": True, "value": handshake}).encode("utf8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

    with HTTPServer(("127.0.0.1", 0), Peer) as server:
        profile = store(
            folder,
            "profile",
            dict(
                mode=handshake["mode"],
                project=handshake["project"],
                gateway=f"http://127.0.0.1:{server.server_port}",
                token=secrets.token_urlsafe(24),
            ),
        )
        profile.chmod(0o600)
        original = profile.read_bytes()
        thread = Thread(target=server.serve_forever, args=(0.02,))
        thread.start()
        try:
            yield profile
        finally:
            server.shutdown()
            thread.join()
        assert messages == ["health"] * 4, messages
        assert list(folder.iterdir()) == [profile] and profile.read_bytes() == original


def feature_sites_checks(install: Installed):
    sdk = clients(install)
    folder = install.root / "features"
    folder.mkdir()
    programs = declarations()
    files = {}
    for name, declaration in programs.items():
        path = store(folder, name, declaration)
        files[name] = path
        left, right = (install.invoke([*cmd, "-", "explain", path, "-", "-"]) for cmd in sdk)
        assert left == right and left["strategy"] == declaration
        assert left["required_features"] == WANT["uses"][name]
        assert left["world"] is left["build"] is left["placement"] is None and not left["trade"]

    rejected = 0
    cases = list(refusals())
    cases.append(("mixed", ["strategy@3", "campaign@1"], ["campaign", None, None]))
    for i, (name, absent, (stage, port, consumer)) in enumerate(cases):
        with limited_peer(folder / f"peer{i}", absent) as profile:
            action = "check_review" if stage == "campaign" else "check"
            for cmd in sdk:
                for variant in (action, action + "_async"):
                    result = install.invoke([*cmd, profile, variant, files[name], "-", "attempt"])
                    assert result == dict(
                        error="unsupported_capability", stage=stage, port=port, consumer=consumer
                    ), (i, variant, result)
                    rejected += 1

    with external(install, "featuresok") as (profile, _):
        receipts = [
            install.invoke([*cmd, profile, action, files["mixed"], "-", "supported"])
            for cmd in sdk
            for action in ("check", "check_async")
        ]
        assert receipts[0].get("graph") and all(r == receipts[0] for r in receipts)
    emit(
        stage="feature_sites",
        declarations=len(files),
        refusals=rejected,
        blocked_submissions=0,
        supported=len(receipts),
        receipts=1,
        trade=False,
    )
