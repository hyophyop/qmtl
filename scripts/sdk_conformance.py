"""Black-box checks for the installed clients against independent contract fixtures."""

from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass
from copy import deepcopy
import json
import os
from pathlib import Path
import selectors
import shutil
import socket
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
RUST = ROOT / "rust/qmtl-sdk"
FIXTURES = ROOT / "contracts/fixtures"
DAGS = json.loads((FIXTURES / "data_dag.json").read_text())
SAMPLE = json.loads((FIXTURES / "first_run.json").read_text())
D1 = SAMPLE["expected"]
VARIANTS = SAMPLE["input"]["variants"]


def now():
    return time.perf_counter_ns()


def elapsed(start):
    return round((now() - start) / 1_000_000, 2)


def emit(**evidence):
    print(json.dumps(evidence, sort_keys=True, ensure_ascii=False), flush=True)


def check_output(result: dict, *, guided: bool = True):
    assert result["state"] == "complete" and result["complete"], result.get("state")
    assert result["applied"] == D1["applied"]
    assert result["inputs"] == SAMPLE["input"]["quotes"]
    assert [v[0] for v in result["results"]] == D1["applied"]
    assert [v[1] for v in result["results"]] == D1["spread_ticks"]
    assert [v[2] for v in result["results"]] == D1["mean_numerators"]
    assert result["mean_denominator"] == D1["mean_denominator"]
    assert [n for n, d, _ in result["results"] if d >= SAMPLE["input"]["threshold_ticks"]] == D1[
        "at_or_above_threshold"
    ]
    assert result["warmup"] == [1, 2]
    assert result["ack"] == result["contiguous"] == len(D1["applied"])
    if guided:
        assert result["duplicates"] == D1["duplicates"]
        assert result["history"] == SAMPLE["input"]["history"]
        assert result["live"] == SAMPLE["input"]["live"]
        assert result["boundary"] == VARIANTS["restart_after_seq"]
    else:
        assert result["history"] == D1["applied"][: result["boundary"]]
        assert result["live"] == D1["applied"][max(0, result["boundary"] - 2) :]
        assert result["duplicates"] == result["history"][-2:]


def check_first(value):
    first = value["publish"]
    second = value["analyze"]
    assert first["receipt"]["run"] == second["progress"]["binding"]["stream"]
    assert first["progress"]["version"] == second["progress"]["binding"]["version"] == 1
    assert first["progress"]["sample"] == SAMPLE["input"]["quotes"][:3]
    assert first["progress"]["tags"] == ["demo", "quote"]
    assert first["progress"]["unit"] == "ticks"
    for step in [first, second]:
        assert step["receipt"]["accepted"] and step["receipt"]["world"] == "research"
        assert step["grant"]["domain"] == "research_data" and step["grant"]["trade"] is False
    check_output(second["progress"])


@dataclass(frozen=True)
class Installed:
    root: Path
    env: dict[str, str]
    tools: Path

    def run(self, args):
        subprocess.run(args, env=self.env, cwd=self.root, check=True, timeout=300)

    def invoke(self, args, *, timeout=120, stdin=None):
        p = subprocess.run(
            args,
            env=self.env,
            cwd=self.root,
            input=json.dumps(stdin).encode() if stdin is not None else None,
            stdout=subprocess.PIPE,
            check=True,
            timeout=timeout,
        )
        return json.loads(p.stdout)


def install_python(root: Path, wheel: Path) -> Installed:
    assert root.resolve() != ROOT
    env = {
        k: v
        for k, v in os.environ.items()
        if k
        not in (
            "PYTHONPATH",
            "QMTL_KERNEL",
            "QMTL_QUESTDB_JAR",
            "VIRTUAL_ENV",
            "PYTHONHOME",
            "UV_PROJECT_ENVIRONMENT",
            "CARGO_TARGET_DIR",
        )
    }
    venv = root / "env"

    installed = Installed(root, env, venv / "bin")
    installed.run(["uv", "venv", "--python", sys.executable, str(venv)])
    tools = installed.tools
    installed.run(
        ["uv", "pip", "install", "--no-index", "--python", str(tools / "python"), str(wheel)]
    )
    env["PATH"] = str(tools) + os.pathsep + env["PATH"]
    env["PYTHONNOUSERSITE"] = "1"
    info = installed.invoke(
        [
            tools / "python",
            "-c",
            "import qmtl,qmtl_runtime,json;print(json.dumps([qmtl.__file__,qmtl_runtime.__file__]))",
        ]
    )
    assert all(Path(name).is_relative_to(venv) for name in info), info
    return installed


def install(root: Path) -> Installed:
    start = now()
    (wheel,) = (root / "artifacts").glob("*.whl")
    installed = install_python(root, wheel)
    tools = installed.tools
    python_ms = elapsed(start)
    # Rebuild the SDK from the actual .crate without fetching anything.
    # Use a new compiler target directory, with the local Cargo registry populated.
    start = now()
    archive = RUST / "target/package/qmtl-sdk-0.1.0.crate"
    installed.run(["tar", "-xzf", str(archive)])
    crate = root / "qmtl-sdk-0.1.0"
    build_cache = root / "target"
    installed.run(
        [
            "cargo",
            "build",
            "--offline",
            "--locked",
            "--manifest-path",
            str(crate / "Cargo.toml"),
            "--target-dir",
            str(build_cache),
            "--bins",
            "--examples",
        ]
    )
    for name, path in (
        ("qmtl-rs", "qmtl-rs"),
        ("qmtl-sync", "examples/first_run"),
        ("qmtl-guide", "examples/authoring_guide"),
        ("qmtl-async", "examples/async_sessions"),
        ("qmtl-cleanup", "examples/owner_cleanup"),
        ("qmtl-strategies", "examples/strategies"),
        ("qmtl-campaign", "examples/campaign"),
        ("qmtl-forecast", "examples/forecast"),
        ("qmtl-market", "examples/market_data"),
        ("qmtl-world", "examples/world"),
        ("qmtl-composition","examples/composition"),
        ("qmtl-operations","examples/operations"),
        ("qmtl-market-review", "examples/market_review"),
        ("qmtl-event-rules", "examples/event_rules"),
        ("qmtl-world-check", "examples/verify_world"),
        ("qmtl-compare", "examples/compare_recordings"),
        ("qmtl-observed", "examples/optional_input"),
    ):
        shutil.copy2(build_cache / "debug" / path, tools / name)
    rust_ms = elapsed(start)
    shutil.copy2(ROOT / "examples/python/first_run.py", root / "first_run.py")
    shutil.copy2(ROOT / "examples/python/world.py", root / "world.py")
    shutil.copy2(ROOT / "examples/python/strategies.py", root / "strategies.py")
    shutil.copy2(ROOT / "examples/python/campaign.py", root / "campaign.py")
    shutil.copy2(ROOT / "examples/python/review_form.py", root / "review_form.py")
    shutil.copy2(ROOT / "examples/python/forecast.py", root / "forecast.py")
    shutil.copy2(ROOT / "examples/python/market_data.py", root / "market_data.py")
    emit(
        stage="install",
        python_ms=python_ms,
        rust_ms=rust_ms,
        dependency_cache="registry_only",
        wheel_bytes=wheel.stat().st_size,
        crate_bytes=archive.stat().st_size,
    )
    return installed


def read_json(process, timeout=90):
    with selectors.DefaultSelector() as sel:
        sel.register(process.stdout, selectors.EVENT_READ)
        assert sel.select(timeout), f"client timeout pid={process.pid}"
    data = process.stdout.readline()
    assert data, f"client closed with code {process.poll()}"
    return json.loads(data)


def control(path: Path, op, *, expect=None, **kwargs):
    with socket.socket(socket.AF_UNIX) as sock:
        sock.settimeout(60)
        sock.connect(str(path))
        sock.sendall(json.dumps({"op": op, **kwargs}).encode() + b"\n")
        with sock.makefile("rb") as data:
            response = json.loads(data.readline())
    if expect is not None:
        assert not response["ok"] and response["error"] == expect, response
        return response
    assert response["ok"], response
    return response["value"]


@dataclass
class Client:
    sdk: str
    process: subprocess.Popen
    control_path: Path

    def call(self, op: str, *, expect=None, **params):
        self.process.stdin.write(json.dumps({"op": op, **params}).encode() + b"\n")
        self.process.stdin.flush()
        reply = read_json(self.process)
        if expect is not None:
            assert reply["ok"] is False and reply["error"] == expect and reply["next"], (op, reply)
            return reply
        assert reply["ok"], (op, reply)
        return reply["value"]

    def operate(self, op: str, **params):
        return control(self.control_path, op, **params)

    def submit(self, example, *, req=None, **kwargs):
        return self.call("submit", example=example, request_id=req or example, **kwargs)

    def until(self, req, test):
        deadline = time.monotonic() + 12
        while True:
            p = self.call("lookup", request_id=req)["progress"]
            if test(p):
                return p
            assert time.monotonic() < deadline, (req, p)
            time.sleep(0.025)

    def stop(self):
        if not self.process.stdin.closed:
            self.process.stdin.close()
        try:
            code = self.process.wait(timeout=65)
            # Preserve the actual startup or request failure during cleanup.
            if sys.exc_info()[0] is None:
                assert code == 0, code
        finally:
            self.process.stdout.close()


@contextmanager
def launch(install: Installed, sdk: str, label: str, *, feed="guided", profile=None, control_path=None):
    socket_path = control_path or install.root / f"{label}.sock"
    command = [install.tools / sdk, "client"]
    if profile is None:
        command.extend(["--project", install.root / label, "--feed", feed, "--control", socket_path])
    else:
        command.extend(["--profile", profile])
    process = subprocess.Popen(
        command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, cwd=install.root, env=install.env
    )
    client = Client(sdk, process, socket_path)
    try:
        yield client
    finally:
        client.stop()
        if profile is None:
            assert not socket_path.exists()


def single(client: Client, mode: str, *, sampled=None, purpose="matrix"):
    t = now()
    ready = client.call("ready")
    assert ready["mode"] == mode and ready["world"] == "research" and not ready["trading"]
    assert ready["domain"] == "research_data"
    assert all(
        info["owner"] == ("project" if mode == "pseudo-distributed" else "operator")
        for info in ready["capabilities"].values()
    )
    first = client.submit("publish")
    assert first["progress"]["contiguous"] == 13
    start = client.submit("analyze")
    first_visible = client.until("analyze", lambda p: len(p.get("results", [])) >= 3)
    first_ms = elapsed(t)
    assert first_visible["results"][2] == [3, 3, 6]
    final = client.call("wait", request_id="analyze")
    check_first({"publish": first, "analyze": final})
    assert start["receipt"] == final["receipt"]
    assert client.call("lookup", run=final["receipt"]["run"])["progress"] == final["progress"]
    if sampled:
        sampled()
    diag = now()
    denied = client.call("promote", world="research", expect="forbidden")
    error_ms = elapsed(diag)
    assert denied["stage"] == "admit"
    client.call("order", world="research", expect="forbidden")
    client.submit("publish", req="analyze", expect="request_conflict")
    client.submit("analyze", req="world", world="other", expect="unknown_world")
    for key, value, reason in [("ir", 2, "unsupported_ir"), ("address", "localhost", "unknown_field")]:
        client.call(
            "submit", request_id="bad", dag={**DAGS["input"]["analyze"], key: value}, expect=reason
        )
    emit(
        sdk=client.sdk,
        mode=mode,
        stage="two_submissions",
        purpose=purpose,
        first_mean_ms=first_ms,
        error_ms=error_ms,
        last_applied=final["progress"]["contiguous"],
        duplicate=final["progress"]["duplicates"],
        averages=sum(r[2] is not None for r in final["progress"]["results"]),
    )
    check_client_input(client)
    check_ports(client, final["receipt"])
    return first["receipt"], final["receipt"]


def graph(kind, tags):
    dag = deepcopy(DAGS["input"][kind])
    dag["output" if kind == "publish" else "source"]["tags"] = tags
    return dag


def recover(client: Client, mode: str, *, purpose="matrix"):
    """Inject defects through the actual storage, transport and ownership boundaries."""
    ready = client.call("ready")
    assert ready["mode"] == mode
    client.operate("interrupt", fault={"delay": 12})
    pub = client.submit("publish")
    pos = pub["progress"]
    assert (pos["published"], pos["max_seen"], pos["contiguous"], pos["missing"]) == (13, 13, 11, 12)
    assert pos["state"] == "waiting_history" and pos["next"]
    assert client.call("ready")["actions"]["analyze"] == "waiting_history"
    client.operate("lose_response", request_id="analyze")
    client.submit("analyze", expect="outcome_unknown")
    original = client.call("lookup", request_id="analyze")
    assert original["progress"]["state"] == "waiting_history"
    fixed = original["progress"]["binding"]
    assert fixed["stream"] == pub["receipt"]["run"]
    client.operate("crash", service="gateway")
    client.operate("start", service="gateway")
    other = client.submit("publish", req="another")
    assert other["receipt"]["run"] != pub["receipt"]["run"]
    retry = client.submit("analyze")
    assert retry["receipt"] == original["receipt"] and retry["progress"]["binding"] == fixed
    multiple = client.submit("analyze", req="ambiguous")["progress"]
    assert multiple["state"] == "ambiguous" and multiple["next"]
    missing = client.call("submit", request_id="none", dag=graph("analyze", ["unseen"]))["progress"]
    assert missing["state"] == "waiting_input" and missing["next"]
    client.operate("interrupt", fault={"omit": 14})
    stalled = client.until("analyze", lambda p: p["state"] == "gap" and p["published"] == 20)
    assert (stalled["missing"], stalled["contiguous"], stalled["complete"]) == (14, 13, False)
    assert stalled["binding"] == fixed and stalled["ack"] == 13
    assert len(client.operate("inspect")["bindings"]) == 1
    client.operate("crash", service="dag")
    assert client.call("ready")["actions"]["analyze"] == "services_unavailable"
    client.operate("permission", read=False)
    client.operate("interrupt", fault={})
    client.operate("start", service="dag")
    client.call("lookup", run=original["receipt"]["run"], expect="read_revoked")
    client.submit("analyze", expect="read_revoked")
    time.sleep(0.2)
    assert client.operate("inspect")["bindings"][0]["ack"] == 13
    client.operate("permission", read=True)
    recovered = client.call("resume", run=original["receipt"]["run"])
    assert recovered["receipt"] == original["receipt"]
    final = client.call("wait", request_id="analyze")["progress"]
    check_output(final)
    assert final["binding"] == fixed and final["results"][13] == [14, 4, 9]
    bound = client.operate("inspect")
    assert len(bound["bindings"]) == 1 and bound["bindings"][0]["ack"] == 20 and bound["feeds"] == 2
    client.operate("crash", service="events")
    assert client.call("ready")["actions"]["publish"] == "events_unavailable"
    client.submit("publish", req="held", expect="events_unavailable")
    client.operate("start", service="events")
    assert client.submit("analyze")["progress"] == final
    client.operate("interrupt", fault={"conflict": 13})
    for name in ("publish", "analyze"):
        bad = client.call("submit", request_id="conflict-" + name, dag=graph(name, ["conflict"]))
    assert bad["progress"]["state"] == "conflict" and bad["progress"]["conflict"] == 13
    assert not bad["progress"]["complete"]
    client.operate("interrupt", fault={})
    client.call("resume", request_id="conflict-analyze")
    check_output(client.call("wait", request_id="conflict-analyze")["progress"])
    emit(
        sdk=client.sdk,
        mode=mode,
        stage="recovery",
        purpose=purpose,
        pinned=True,
        history_gap=12,
        transport_loss=True,
        restarted=["gateway", "dag", "events"],
        gap=14,
        conflict=13,
        withheld_ack=13,
        after=20,
        subscriptions=1,
        ambiguous=True,
    )
    return pub["receipt"], original["receipt"]


def continuous_cases(client, mode):
    """Measure an uncontrolled crossover, then require a real delayed-storage cut."""
    client.call("ready")
    started = now()
    first = client.submit("publish")
    assert first["progress"]["profile"] == "continuous"
    initial = first["progress"]["published"]
    first_ms = elapsed(started)
    notice = client.until("publish", lambda row: row.get("contiguous", 0) >= 4)
    seen_ms = elapsed(started)
    client.submit("analyze")
    final = client.call("wait", request_id="analyze")["progress"]
    assert 1 <= final["boundary"] <= 20
    check_output(final, guided=False)
    emit(
        sdk=client.sdk,
        stage="continuous",
        mode=mode,
        boundary=final["boundary"],
        initially_published=initial,
        before_analysis=notice["published"],
        first_ms=first_ms,
        prefix_ms=seen_ms,
        complete_ms=elapsed(started),
        applied=final["contiguous"],
    )
    # A late reader is allowed to find the entire feed already archived.
    # Independently exercise a real history-to-event handoff even on slow hosts:
    # only delay QuestDB writes above the cut. Production may never wait for us.
    cut = 6
    client.operate("interrupt", fault={"lag_after": cut})
    try:
        tags = ["lagged-storage"]
        publish = client.call("submit", request_id="flow", dag=graph("publish", tags))
        advanced = client.until(
            "flow", lambda row: row.get("contiguous") == cut and row["published"] >= 8
        )
        client.call("submit", request_id="reader", dag=graph("analyze", tags))
        progress = client.call("wait", request_id="reader")["progress"]
        assert progress["binding"]["stream"] == publish["receipt"]["run"]
        assert progress["boundary"] == cut
        check_output(progress, guided=False)
        backlog = client.until("flow", lambda row: row.get("published") == 20)
        assert backlog["contiguous"] == cut
    finally:
        client.operate("interrupt", fault={})
    client.until("flow", lambda row: row.get("contiguous") == 20)
    late = client.call("submit", request_id="late", dag=graph("analyze", tags))["progress"]
    assert late["boundary"] == 20
    check_output(late, guided=False)
    emit(
        sdk=client.sdk,
        stage="continuous_storage",
        mode=mode,
        published_before=advanced["published"],
        published_after=backlog["published"],
        boundary=cut,
        late=late["boundary"],
        stored_after=20,
    )
    return final["boundary"]


def market_plans():
    """Expected public plans from the independently maintained contract inputs."""
    from hashlib import sha256

    cases = json.loads((FIXTURES / "market_data.json").read_bytes())["input"]["plans"]
    expected = []
    for symbols, params in (
        (cases["symbols"][:1], cases["single"]),
        (cases["symbols"], [*cases["single"][:2], cases["grouped"]]),
    ):
        logical = dict(
            source=dict(venue="binance-spot", channel="bookTicker", symbols=symbols),
            observation=dict(policy="latest_snapshot", ttl_us=1_000_000),
            decision=dict(op="spreadBps@1", minimum_bps=1),
        )
        graph = sha256(
            json.dumps(logical, sort_keys=True, separators=(",", ":")).encode()
        ).hexdigest()
        for topology in params:
            reception = {"connections": 1, "shards": None, **topology}
            groups = [[name] for name in symbols] if reception["shards"] else [symbols]
            plan = dict(
                ir=1,
                kind="receive",
                version=1,
                logical=logical,
                reception=reception,
                groups=groups,
                requested=len(groups) * reception["connections"],
            )
            expected.append(dict(plan=plan, graph=graph, active=0))
    return expected


def market_results(plans):
    return dict(
        requested=[p["plan"]["requested"] for p in plans],
        graphs=[p["graph"] for p in plans],
        active=0,
        stopped=True,
    )


def market_example(install: Installed, sdk: str, mode: str, target: Path):
    command = (
        [install.tools / "python", "market_data.py"]
        if sdk in ("qmtl", "qmtl-client")
        else [install.tools / "qmtl-market"]
    )
    report = install.invoke([*command, mode, target])
    assert report == dict(plans=market_plans(), stopped="complete", trace=1)
    emit(stage="typed_market", sdk=sdk, path=mode, **market_results(report["plans"]))


def portable_market(root: Path, profile: Path):
    from .build_research_wheel import build

    client = install_python(root, build(root / "artifacts", client_only=True))
    assert not (client.tools / "qmtl-runtime").exists()
    absent = client.invoke(
        [
            client.tools / "python",
            "-I",
            "-c",
            "import importlib.util as u,json;"
            "from qmtl import DataRef, Quotes, explain;"
            "assert str(DataRef.parse('day1@7')) == 'day1@7';"
            "assert explain(Quotes('X',5,12,2,1))['history'] == 60;"
            "print(json.dumps(all(u.find_spec('qmtl_runtime.' + name) is None "
            "for name in ('owner', 'market_store', 'market_live', 'catalog', 'paper'))))",
        ]
    )
    assert absent is True
    shutil.copy2(ROOT / "examples/python/market_data.py", client.root / "market_data.py")
    market_example(client, "qmtl-client", "connect", profile)
    return client


def installed_examples(install: Installed):
    shutil.copy2(ROOT / "examples/python/async_sessions.py", install.root / "async_sessions.py")
    shutil.copy2(ROOT / "scripts/installed_async.py", install.root / "installed_async.py")
    for sdk, cmd in (
        ("qmtl", [install.tools / "python", "installed_async.py"]),
        ("qmtl-rs", [install.tools / "qmtl-cleanup"]),
    ):
        result = install.invoke([*cmd, install.root / (sdk + "-lifetime")], timeout=360)
        assert result["cancellations"] == (2 if sdk == "qmtl" else 1)
        assert result["implicit"] and result["reopened"] and result["trade"] is False
        emit(stage="async_cleanup", sdk=sdk, **result)
    checks = [
        ("python-sync", [install.tools / "python", "first_run.py", "sync"]),
        ("rust-sync", [install.tools / "qmtl-sync", "rust-sync"]),
        ("rust-async", [install.tools / "qmtl-async", "rust-async"]),
        ("python-async", [install.tools / "python", "async_sessions.py", "async"]),
    ]
    for name, cmd in checks:
        value = install.invoke(cmd, timeout=210)
        check_first(value)
        emit(stage="example", path=name, applied=value["analyze"]["progress"]["ack"])


@contextmanager
def external(install: Installed, label: str, *, feed="guided", options=()):
    profile = install.root / f"{label}.json"
    socket_path = install.root / f"{label}.sock"
    process = subprocess.Popen(
        [
            install.tools / "qmtl-runtime",
            "serve",
            "--feed",
            feed,
            *options,
            "--project",
            install.root / label,
            "--profile",
            profile,
            "--control",
            socket_path,
        ],
        env=install.env,
        cwd=install.root,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
    )
    try:
        started = read_json(process)
        assert started["ok"] and started["mode"] == "distributed", (
            started.get("stage"),
            started.get("error"),
        )
        assert "token" not in started and profile.stat().st_mode & 0o077 == 0
        yield profile, socket_path
    finally:
        process.terminate()
        code = process.wait(timeout=60)
        process.stdout.close()
        if sys.exc_info()[0] is None:
            assert code == 0, code
        assert not profile.exists() and not socket_path.exists()


def profile_isolation(install: Installed):
    from .forecast_cases import check_chain, training, decision, grading
    from .portable_authoring_checks import portable_authoring

    # Both clients use a profile. Their exit never owns the remote processes.
    with external(install, "operator") as (profile, path):
        before = control(path, "status")
        client_only = portable_market(install.root / "client-only", profile)
        portable_authoring(client_only, install.tools, profile, path, install.root / "operator")
        assert control(path, "status") == before
        with launch(install, "qmtl", "remote", profile=profile, control_path=path) as client:
            first, second = single(client, "distributed", purpose="cross_language")
            model = client.call("submit", request_id="fit", dag=training())["progress"]["reference"]
        assert control(path, "status") == before
        with launch(install, "qmtl-rs", "remote", profile=profile, control_path=path) as other:
            assert other.submit("publish")["receipt"] == first
            assert other.submit("analyze")["receipt"] == second
            check_output(other.call("lookup", run=second["run"])["progress"])
            result = other.call("submit", request_id="forecast", dag=decision(model))
            predicted = result["progress"]["reference"]
        with launch(install, "qmtl", "review", profile=profile, control_path=path) as client:
            client.call("submit", request_id="grade", dag=grading(predicted))
            chain = {k: client.call("trace", request_id=k) for k in ("fit", "forecast", "grade")}
            check_chain(chain, client.call("ready")["artifact"])
        assert control(path, "status") == before
    emit(stage="external_ownership", same_application=True, unchanged_processes=True, study=chain)


def documented_commands(install: Installed):
    """Compare the two guides, then invoke a fixed list without evaluating the Markdown."""
    import re

    def snippets(language):
        text = (ROOT / "docs" / language / "getting_started.md").read_text()
        return re.findall(r"```sh\n(.*?)```", text, re.S)

    ko = snippets("ko")
    assert ko and ko == snippets("en")
    for sdk, rel in [("qmtl", ".qmtl/python"), ("qmtl-rs", ".qmtl/rust")]:

        def invoke(cmd, *args):
            argv = [sdk, cmd, "--project", rel, *args]
            assert " ".join(argv) + "\n" in "".join(ko)
            reply = install.invoke(argv)
            assert reply["ok"]
            return reply["value"]

        result = invoke("demo")
        check_first(result)
        receipt = result["analyze"]["receipt"]
        for cmd in ("lookup", "resume", "trace"):
            after = invoke(cmd, "--id", "analyze")
            assert after["receipt"] == receipt
            if cmd == "trace":
                trace = after["progress"]["trace"]
                assert trace["complete_evidence"] and trace["applied"] == trace["ack"] == 20
                assert trace["request"]["run"] == receipt["run"]
            else:
                check_output(after["progress"])
        emit(
            stage="guide",
            sdk=sdk,
            operations=["demo", "lookup", "resume", "trace"],
            languages=["ko", "en"],
        )


def check_client_input(client):
    # Use raw lines since a dict would silently erase the duplicate key.
    for bad in [
        b'{"op":"lookup","op":"ready"}',
        b'{"op":"submit","request_id":"bag","dag":{"ir":3,"ir":1}}',
        b'{"op":"ready","extra":3e0}',
    ]:
        client.process.stdin.write(bad + b"\n")
        client.process.stdin.flush()
        reply = read_json(client.process)
        assert not reply["ok"] and reply["error"] == "invalid_input" and reply["next"], reply


def check_ports(client, receipt):
    for i, ports in enumerate(DAGS["input"]["ports"]):
        dag = deepcopy(DAGS["input"]["analyze"])
        dag["output"]["spread"]["ports"] = ports
        same = DAGS["expected"]["same_graph"][i]
        if same is None:
            client.call("submit", request_id="invalid", dag=dag, expect=DAGS["expected"]["ports"][i])
        elif same:
            assert client.call("submit", request_id="analyze", dag=dag)["receipt"] == receipt
        else:
            client.call("submit", request_id="analyze", dag=dag, expect="request_conflict")
            separate = client.call("submit", request_id="reversed", dag=dag)["receipt"]
            assert separate["graph"] != receipt["graph"]
            result = client.call("wait", request_id="reversed")["progress"]
            assert [row[1] for row in result["results"]] == [-x for x in D1["spread_ticks"]]
            assert [row[2] for row in result["results"]] == [
                None if x is None else -x for x in D1["mean_numerators"]
            ]
