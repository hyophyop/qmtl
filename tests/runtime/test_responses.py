"""One HTTP exchange at a time, driven explicitly without a client or service thread."""

from contextlib import closing, contextmanager
from dataclasses import replace
from http.client import HTTPConnection, HTTPResponse
from io import BytesIO
import json
from pathlib import Path
import select
import socket
from types import SimpleNamespace

import pytest

from qmtl_runtime.admission import admissions, reads
from qmtl_runtime.config import Settings
from qmtl_runtime.journal import journal
from qmtl_runtime.kernel import Kernel
from qmtl_runtime.reply_loss import ReplyLoss
from qmtl_runtime.service import ReaderServer, Server, request_handler
from qmtl_runtime.transport import Address, Channel, Failure, decode
from qmtl_runtime.world import World

CASE = json.loads(Path("contracts/fixtures/response_completion.json").read_bytes())
DATA, WANT = CASE["input"], CASE["expected"]
BUILD = "a" * 64
TOKEN = "t" * 24
ADMIN = "o" * 24


def endpoint(tmp_path, role="world"):
    return Settings(
        role,
        "project",
        "pseudo-distributed",
        tmp_path,
        tmp_path / "kernel",
        Address("http", "127.0.0.1", 1),
        {"gateway": TOKEN},
        {},
        {},
        "guided",
        ADMIN,
        "owner",
        artifact=BUILD,
    )


def assert_json_reply(reply):
    assert reply.getheader("Server") is None
    assert reply.getheader("Date")
    assert reply.getheader("Content-Type") == "application/json"
    assert reply.length is not None and reply.length > 0


@pytest.mark.parametrize("position", range(2))
def test_input_is_complete_before_dispatch(tmp_path, position):
    accepted = []
    owner = SimpleNamespace(handle=lambda peer, body, admin: accepted.append(body) or {})
    handler = request_handler(endpoint(tmp_path, "gateway"), owner, None)
    with Server(("127.0.0.1", 0), handler) as server:
        with closing(HTTPConnection(*server.server_address, timeout=2)) as client:
            client.request(
                "POST",
                "/v1",
                body=DATA["request"].encode(),
                headers={
                    "Authorization": "Bearer " + TOKEN,
                    "X-Qmtl-Project": "project",
                    "Content-Type": "application/json",
                    "Content-Length": str(DATA["request_announced"][position]),
                },
            )
            client.sock.shutdown(socket.SHUT_WR)
            server.handle_request()
            with client.getresponse() as reply:
                assert_json_reply(reply)
                result = decode(reply.read())
        assert len(accepted) == WANT["handled"][position]
        assert result["ok"] is WANT["complete"][position]
        if not result["ok"]:
            assert WANT["short_request"].items() <= result.items()


def framed(raw, announced):
    prefix = f"HTTP/1.1 200 OK\r\nContent-Length: {announced}\r\n\r\n".encode()
    stream = SimpleNamespace(makefile=lambda *args: BytesIO(prefix + raw))
    response = HTTPResponse(stream, method="POST")
    response.begin()
    return response


@pytest.mark.parametrize("position", range(2))
def test_decodable_prefix_does_not_authorize(monkeypatch, position):
    body = DATA["body"].encode()
    announced = DATA["announced"][position]
    monkeypatch.setattr(HTTPConnection, "request", lambda *args, **kwargs: None)
    monkeypatch.setattr(HTTPConnection, "getresponse", lambda self: framed(body, announced))
    channel = Channel(Address("http", "127.0.0.1", 1), TOKEN, "project")
    if WANT["complete"][position]:
        assert channel.call({"op": "admit"}) == decode(body)["value"]
    else:
        with pytest.raises(Failure) as exc:
            channel.call({"op": "admit"})
        assert WANT["reads"].items() <= exc.value.response().items()


@pytest.mark.parametrize(
    "raw, expected",
    [
        (b'{"ok":true,"value":{"lots":1.0}}', "transport / invalid_response"),
        (b'{"ok":true,"value":{},"value":{}}', "transport / invalid_response"),
        (b'{"value":{}}', "transport / invalid_response"),
        (b'{"ok":false,"stage":"recording","error":"invalid_input"}', "recording / invalid_input"),
    ],
)
def test_malformed_reply_is_distinct_from_a_confirmed_input_error(monkeypatch, raw, expected):
    monkeypatch.setattr(HTTPConnection, "request", lambda *args, **kwargs: None)
    monkeypatch.setattr(HTTPConnection, "getresponse", lambda self: framed(raw, len(raw)))
    reader = Channel(Address("http", "127.0.0.1", 1), TOKEN, "project")
    with pytest.raises(Failure, match=expected):
        reader.call({"op": "lookup", "run": "original"})


def test_short_error_does_not_confirm_a_rejection(monkeypatch):
    raw = b'{"ok":false,"error":"forbidden","stage":"admit"}'
    monkeypatch.setattr(HTTPConnection, "request", lambda *args, **kwargs: None)
    error = framed(raw, len(raw) + 1)
    monkeypatch.setattr(HTTPConnection, "getresponse", lambda self: error)
    with pytest.raises(Failure, match="transport / connection_failed"):
        Channel(Address("http", "127.0.0.1", 1), TOKEN, "project").call({"op": "admit"})
    assert error.isclosed()


@contextmanager
def serve_reader(settings, owner, kernel, monkeypatch):
    handler = request_handler(settings, owner, kernel)
    with ReaderServer(("127.0.0.1", 0), handler, role=settings.role) as server:
        server.timeout = 1
        reader = Channel(
            Address("http", *server.server_address), TOKEN, "project", artifact=BUILD
        )
        messages = []

        class Local(HTTPConnection):
            def getresponse(self):
                messages.append(self.sock)
                server.handle_request()
                reply = super().getresponse()
                assert_json_reply(reply)
                return reply

        def connect(address, timeout, trust=None):
            return Local(address.host, address.port, timeout=1)

        monkeypatch.setattr(Address, "connect", connect)
        yield reader, server, messages
    assert not server.idle
    assert all(link.fileno() < 0 for link in messages)


@pytest.fixture
def service(tmp_path, kernel_path, monkeypatch):
    settings = endpoint(tmp_path)
    with (
        journal(settings) as db,
        Kernel(kernel_path) as kernel,
        serve_reader(settings, World(settings, db, kernel), kernel, monkeypatch) as live,
    ):
        yield live


def test_admit_checks_each_subject_and_does_not_block_operator(service):
    reader, server, messages = service
    operator = replace(reader, token=ADMIN)
    observed = []
    with admissions(reader) as check:
        for name, change in zip(DATA["subjects"], DATA["change_reader_before"], strict=True):
            if change is not None:
                operator.call(dict(op="permission", subject="reader", read=change))
            try:
                observed.append(check(name, "research", "lookup")["version"])
            except Failure as error:
                observed.append(error.code)
    assert observed == WANT["admission"]
    assert messages[0] is messages[2] is messages[3]
    assert messages[5] is not messages[3]


@pytest.mark.parametrize(
    "change, code",
    [
        (dict(token="x" * 24), "unauthorized"),
        (dict(project="other"), "unauthorized"),
        (dict(artifact="b" * 64), "configuration_mismatch"),
    ],
)
def test_same_socket_does_not_carry_authentication(service, change, code):
    reader, server, messages = service
    body = dict(op="admit", subject="reader", world="research", action="lookup")
    with closing(reader.address.connect(1)) as connection:
        assert reader.exchange(connection, body)["read"]
        with pytest.raises(Failure, match=code):
            replace(reader, **change).exchange(connection, body)
    assert messages[0] is messages[1]
    assert not server.idle


def test_capacity_and_peer_shutdown(service):
    reader, server, messages = service
    with admissions(reader) as first, admissions(reader) as second, admissions(reader) as overflow:
        for call in (first, second, overflow, overflow):
            assert call("reader", "research", "lookup")["read"]
        assert len(server.idle) == WANT["idle_limit"]
        assert messages[2] is not messages[3]
        peer = next(iter(server.idle))
        server.idle.pop(peer)
        server.shutdown_request(peer)
        assert select.select([messages[0]], [], [], 2)[0]
        assert first("reader", "research", "lookup")["read"]
        assert messages[-1] is not messages[0]
        assert second("reader", "research", "lookup")["read"]
        assert messages[-1] is messages[1]


@contextmanager
def short_reply(server, monkeypatch):
    handler = server.RequestHandlerClass
    original = handler.send_header

    def truncate(self, key, value):
        if key == "Content-Length":
            value = str(int(value) + DATA["missing"])
        original(self, key, value)

    with monkeypatch.context() as patch:
        patch.setattr(handler, "send_header", truncate)
        patch.setattr(server, "has_room", lambda: False)
        yield


def test_interrupted_admission_is_never_retried_or_reused(service, monkeypatch):
    reader, server, messages = service
    with admissions(reader) as call:
        assert call("reader", "research", "lookup")["read"]
        with short_reply(server, monkeypatch):
            with pytest.raises(Failure, match="transport / connection_failed"):
                call("reader", "research", "lookup")
            assert len(messages) == 2
            assert messages[0] is messages[1]
        assert call("reader", "research", "lookup")["read"]
        assert len(messages) == 3
        assert messages[1] is not messages[2]


def test_incomplete_permission_change_does_not_revoke_or_advance(service):
    reader, server, messages = service
    body = json.dumps(dict(op="permission", subject="reader", read=False)).encode()
    with admissions(reader) as check:
        assert check("reader", "research", "lookup")["version"] == 1
        with closing(reader.address.connect(1)) as operator:
            operator.request(
                "POST",
                "/v1",
                body=body,
                headers={
                    "Authorization": "Bearer " + ADMIN,
                    "X-Qmtl-Project": "project",
                    "X-Qmtl-Artifact": BUILD,
                    "Content-Type": "application/json",
                    "Content-Length": str(len(body) + DATA["missing"]),
                },
            )
            operator.sock.shutdown(socket.SHUT_WR)
            with operator.getresponse() as reply:
                assert WANT["short_request"].items() <= decode(reply.read()).items()
        assert check("reader", "research", "lookup")["version"] == 1
        assert messages[0] is messages[2]


def test_rehearsal_interrupts_only_the_first_matching_reply():
    legacy = dict(op="lose_response", request_id="first")
    request = dict(op="submit", request_id="first")
    loss = ReplyLoss.parse(legacy)
    assert loss.observe(dict(request, request_id="other")) == (loss, 0)
    assert loss.observe(request) == (None, None)
    fault = dict(operation="resume", missing=4)
    armed = ReplyLoss.parse(dict(legacy, fault=fault))
    assert armed.observe(request) == (armed, 0)
    by_run = dict(op="resume", run="a")
    for receipt in (None, dict(run="b", request_id="first"), dict(run="a", request_id="other")):
        assert armed.observe(by_run, receipt) == (armed, 0)
    assert armed.observe(by_run, dict(run="a", request_id="first")) == armed.observe(
        dict(request, op="resume")
    )
    watching, omitted = armed.observe(dict(request, op="resume"))
    assert omitted == 4 and watching.matches == 1
    watching, omitted = watching.observe(dict(request, op="resume"))
    assert omitted == 0 and watching.matches == 2


@pytest.mark.parametrize(
    "body",
    [
        dict(fault=dict(operation="submit", missing=1)),
        dict(request_id="first", fault=dict(operation="resume", missing=None)),
        dict(request_id="first", fault=dict(operation="resume", missing=True)),
        dict(request_id="first", fault=dict(operation="health", missing=1)),
        dict(request_id="first", fault=dict(operation="ready", missing=1)),
        dict(fault=dict(operation="ready", missing=0)),
        dict(fault=dict(operation="ready", missing=1025)),
        dict(fault="finish"),
    ],
)
def test_only_scoped_private_rehearsals_can_drop_replies(body):
    with pytest.raises(Failure, match="invalid_input"):
        ReplyLoss.parse({"op": "lose_response", **body})


@pytest.fixture
def study_reader(tmp_path, kernel_path, monkeypatch):
    from qmtl_runtime.forecast import prepare
    from qmtl_runtime.runs import Runs
    from scripts.forecast_cases import decision, digest, grading, training

    base = endpoint(tmp_path, "dag")
    settings = replace(
        base,
        dependencies={"events": base.bind, "world": base.bind},
        keys={"events": TOKEN, "world": TOKEN},
        diagnostics=True,
    )
    grants = []

    def admit(subject, world, action):
        grants.append((subject, world, action))
        if subject == "revoked":
            raise Failure("read_revoked", stage="admit")
        return {"read": True}

    with journal(settings) as db, Kernel(kernel_path) as kernel:
        manager = Runs(settings, db, kernel, admit)
        requests = {}
        previous = []
        ref = None
        for stage, make in zip(DATA["confirmed"]["kinds"], (training, decision, grading), strict=True):
            dag = make(ref) if ref else make()
            who = dict(subject="reader", world="research", run=digest(stage)[:32])
            submission = dict(**who, artifact=BUILD, plan=prepare(kernel, dag), dag=dag)
            history = {}
            if previous:
                history["parents"] = previous[0] if len(previous) == 1 else digest(previous)
            result = manager.studies.handle(dict(op="study", operation="run", **submission, **history))
            ref = result["reference"]
            previous.append(digest([submission, result]))
            requests[stage] = dict(
                op="study", operation="confirm", **who, expected=previous[-1], **history
            )
        with serve_reader(settings, manager, kernel, monkeypatch) as live:
            yield *live, requests, grants


def test_each_confirmation_rechecks_grant_and_ancestors(study_reader):
    reader, server, messages, requests, grants = study_reader
    want = WANT["confirmed"]
    with reads(reader) as confirm:
        for _ in DATA["confirmed"]["operations"]:
            for body in requests.values():
                assert confirm(body)["result"]
        assert len(set(messages)) == 1 and len(messages) == want["confirmations"]
        assert grants == [("reader", "research", "lookup")] * want["grants"]
        with pytest.raises(Failure, match="read_revoked"):
            confirm({**requests["fit"], "subject": "revoked"})
        assert messages[-1] is messages[0] and not server.idle
        assert confirm(requests["forecast"])["result"]
        with pytest.raises(Failure, match="recovery_required"):
            confirm({**requests["grade"], "parents": "0" * 64})
        assert messages[-1] is messages[-2] and messages[-1] is not messages[0]


def test_one_confirmation_reader_with_operator_and_overflow(study_reader):
    reader, server, messages, requests, _ = study_reader
    operator = replace(reader, token=ADMIN)
    want = WANT["confirmed"]
    with reads(reader) as primary, reads(reader) as second:
        links = {"gateway": primary, "second": second}
        for key in DATA["confirmed"]["readers"]:
            assert links[key](requests["forecast"])["result"]
            assert len(server.idle) == want["idle_limit"]
        assert [int(link not in messages[:i]) for i, link in enumerate(messages)] == want["connect"]
        assert operator.call({"op": "pause_ack", "paused": False}) == {"paused": False}
        assert primary(requests["fit"])["result"]
        assert messages[-1] is messages[0]
        # A previously confirmed link may not start a write or computation.
        with pytest.raises(Failure, match="invalid_input"):
            primary({"op": "study", "operation": "run"})
        assert not server.idle


def test_repeated_confirmation_fails_closed_on_short_reply(study_reader, monkeypatch):
    reader, server, messages, requests, grants = study_reader
    with reads(reader) as confirm:
        assert confirm(requests["grade"])["result"]
        with short_reply(server, monkeypatch):
            with pytest.raises(Failure) as exc:
                confirm(requests["grade"])
        want = WANT["confirmed"]
        assert want["interrupted"].items() <= exc.value.response().items()
        assert len(grants) == len(messages) == 2 + want["retries"]
        assert confirm(requests["grade"])["result"]
        assert messages[0] is messages[1] and messages[2] is not messages[1]
