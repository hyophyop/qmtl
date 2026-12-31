"""Run installed campaign authors against a separate local operator and statement book."""

from __future__ import annotations

from contextlib import contextmanager, nullcontext
from dataclasses import dataclass
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import time

from .campaign_cases import DATA, WANT, body, review, validate
from .dispatch_cases import case
from .portfolio_cases import inspect_statement, preview, statement_requests
from .sdk_conformance import Installed, control, emit, external, read_json


def prepare(path: Path, incident: bool, *, closing_bid: int | None = None):
    path.mkdir(mode=0o700)
    backfill = body()["backfill"]
    for slot in ("A", "B", "C"):
        campaign = body(slot, past=slot == "C", incident=incident and slot == "B")
        assert backfill == campaign["backfill"]
        if closing_bid is not None:
            events = campaign["recording"]["events"]
            if slot == "C":
                events.append({**events[0], "at": [0, 100, 100]})
            else:
                end = next(event for event in reversed(events) if event["type"] == "quote")
                end.update(bid=closing_bid, ask=closing_bid + 5)
        (path / f"{slot}.json").write_text(json.dumps(campaign["recording"]))
    (path / "backfill.json").write_text(json.dumps(backfill))


def operator_review(install: Installed, socket: Path, request, *, expect=None):
    path = install.root / "review.json"
    path.write_text(json.dumps(request))
    proc = subprocess.run(
        [
            install.tools / "qmtl-runtime",
            "review",
            "--file",
            path,
            "--control",
            socket,
        ],
        env=install.env,
        cwd=install.root,
        timeout=30,
        stdout=subprocess.PIPE,
    )
    value = json.loads(proc.stdout)
    if expect:
        assert proc.returncode == 1 and not value["ok"] and value["error"] == expect, value
        assert value["next"]
        return value["error"]
    assert proc.returncode == 0 and value["ok"], value
    assert value["value"]["trade"] is False
    return value["value"]

@dataclass
class Lab:
    install: Installed
    process: subprocess.Popen
    socket: Path
    ready: dict

    def send(self, operation, slot):
        self.process.stdin.write(f"{operation} {slot}\n".encode())
        self.process.stdin.flush()

    def receive(self, slot):
        result = read_json(self.process)
        assert "receipt" in result, result
        receipt = result["receipt"]
        assert receipt["request_id"] == slot and receipt["artifact"] == self.ready["artifact"]
        assert receipt["action"] == "campaign" and result["progress"]["trading"] is False
        assert result["grant"]["trade"] is False
        return result

    def author(self, operation, slot):
        self.send(operation, slot)
        return self.receive(slot)

    def operate(self, request, *, expect=None):
        return operator_review(self.install, self.socket, request, expect=expect)

    def commit(self, candidate):
        slot = candidate["receipt"]["request_id"]
        approve = review(
            candidate,
            "approve",
            f"approve_{slot}",
            account=DATA["account"],
            maximum=2,
            expires=time.time_ns() + 300_000_000_000,
        )
        outcome = self.operate(approve)
        assert self.operate(approve) == outcome
        approved = self.author("lookup", slot)
        assert approved["progress"]["stage"] == "approved"
        self.operate(review(approved, "activate", f"activate_{slot}"))
        confirmed = self.author("lookup", slot)
        before = validate(confirmed)
        assert before["stage"] == "committed" and not before["orders"] and not before["allowed"]
        return confirmed


@contextmanager
def author(install: Installed, sdk, mode, pki, label, *, incident=False, closing_bid=None):
    directory = install.root / (label + "-data")
    prepare(directory, incident, closing_bid=closing_bid)
    with deployment(install, sdk, mode, pki, label, directory) as lab:
        yield lab


@contextmanager
def deployment(install, sdk, mode, pki, label, directory):
    local = mode == "pseudo-distributed"
    location = (
        nullcontext((None, install.root / (label + ".sock")))
        if local
        else external(install, label, options=pki.args())
    )
    with location as (profile, socket):
        target = ["local", install.root / label, socket] if local else ["connect", profile]
        with reader(install, sdk, target, socket, directory) as lab:
            yield lab


@contextmanager
def reader(install, sdk, target, socket, directory):
    process_args = (
        [install.tools / "python", "campaign.py"]
        if sdk == "qmtl"
        else [install.tools / "qmtl-campaign"]
    )
    process = subprocess.Popen(
        [*process_args, *target, directory],
        cwd=install.root,
        env=install.env,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
    )
    try:
        ready = read_json(process)
        assert ready["ready"]["available"] and not ready["ready"]["trade"]
        yield Lab(install, process, socket, ready)
    finally:
        process.stdin.close()
        try:
            assert process.wait(timeout=80) == 0
        finally:
            process.stdout.close()
    assert socket.exists() == (target[0] == "connect")


def timings(candidate):
    timing = validate(candidate)["trace"]["timing"]
    marks = [
        "accepted_ns",
        "started_ns",
        "data_ready_ns",
        "executable_ns",
        "first_judgment_ns",
        "assessed_ns",
    ]
    samples = [timing[name] for name in marks]
    assert all(type(v) is int for v in samples)
    assert samples == sorted(samples) and samples[0] >= candidate["sent_ns"]
    # Local/loopback deployments share this wall clock. Durations around
    # the call and client startup use each author's own monotonic clock.
    return {"sent_ns": candidate["sent_ns"], "roundtrip_us": candidate["roundtrip_us"], **timing}


def digest(rows):
    return sha256(json.dumps(rows, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def portfolios(lab: Lab):
    _, expected = case("world_book")
    original = lab.operate(preview("book"))
    limits = lab.operate(preview("rebalance"))
    exclusion = lab.operate(preview("contribution"))
    assert all(entry["trial"] for entry in (original, limits, exclusion))
    statement = original["result"]["ledger"]
    assert statement["world"] == expected["world"] and statement["by_owner"] == expected["by_owner"]
    assert limits["result"]["application"]["rows"] == case("rebalancing")[1]["rows"]
    assert exclusion["result"]["by_owner"] == case("contribution")[1]["by_owner"]
    intake = []
    for version, request in enumerate(statement_requests(), 1):
        receipt = lab.operate(request)["receipt"]
        cut = lab.operate(inspect_statement())
        assert cut["receipt"] == receipt and receipt["revision"] == version
        assert cut["received"] == expected["imported"]["rows"][version - 1]
        assert cut["unique"] == expected["imported"]["unique"][version - 1]
        book = cut["ledger"]
        delta = book["differences"][-1]["delta"]
        assert delta == expected["differences"][version - 1]
        assert not book["can_reserve"] and book["outstanding"] == {"U0": 1}
        intake.append(
            {key: cut[key] for key in ["head", "receipt", "received", "unique", "ledger"]}
        )
    return {
        "recording": statement,
        "intake": intake,
        "limits": limits["result"]["application"],
        "fixed_offers": exclusion["result"],
    }


def exercise(lab: Lab, incident: bool):
    a = lab.author("submit", "A")
    cold = timings(a)
    repeated = lab.author("submit", "warm")
    warm = timings(repeated)
    assert warm["reused_kernel"] and validate(repeated)["rows"] == validate(a)["rows"]
    assert validate(repeated)["binding"]["input"] == validate(a)["binding"]["input"]
    c = lab.author("submit", "C")
    historical = timings(c)
    b = lab.author("submit", "B")
    worker = timings(b)
    assert not cold["reused_kernel"] and historical["reused_kernel"] and not worker["reused_kernel"]
    assert validate(c)["state"] == "replay_only"
    assert len({r["receipt"]["graph"] for r in (a, b, c)}) == 1
    for candidate in (a, b):
        current = validate(candidate)
        assert current["state"] == "candidate" and current["simulation"] == WANT["simulation"]
        assert not current["orders"] and not current["allowed"]
    limits = {}
    for slot in ("limit", "host"):
        denial = lab.author("submit", slot)
        check = validate(denial)
        assert check["state"] == "unqualified" and not check["orders"]
        assert not check["support"]["current"]["qualified"] and check["next"]
        limits[slot] = {"binding": check["binding"], "reasons": check["support"]["reasons"]}
    lab.operate(review(a, "activate", "without_approval"), expect="missing_approval")
    a = lab.commit(a)
    b = lab.commit(b)
    first = validate(lab.author("resume", "A"))
    assert first["complete"] and first["account"]["summary"] == WANT["incident"]
    if incident:
        control(lab.socket, "hold_stage", service="dag", stage="reconciled")
        before = lab.author("resume", "B")
        assert validate(before)["allowed"] and not before["progress"]["orders"]
        lab.operate(review(before, "stop", "stop_B", scope="strategy"))
        control(lab.socket, "hold_stage", service="dag", stage=None)
    second = lab.author("resume", "B")
    last = validate(second)
    assert last["complete"] and last["state"] == ("withdrawn" if incident else "reconciled")
    account = last["account"]
    assert account["summary"] == WANT["incident" if incident else "normal"]
    assert [m["slot"] for m in account["members"]] == WANT["world_members"]
    reports = {}
    for slot in ("A", "B", "C"):
        status = lab.author("trace", slot)
        p = validate(status)
        assert p["first_difference"] is None and p["account"] == account
        assert lab.author("resume", slot)["progress"]["orders"] == p["orders"]
        assert p["binding"]["input"] and p["proof"]
        reports[slot] = dict(
            run=status["receipt"]["run"],
            binding=p["binding"],
            proof=p["proof"],
            observations=digest(p["rows"]),
            rows=p["rows"],
            judgments=len(p["rows"]),
            evaluation=p["evaluation"],
            state=p["state"],
            simulation=p["simulation"],
            orders=p["orders"],
            decision=p["decision"],
            trace=p["trace"],
            stops=p["stops"],
        )
    changes = next(
        (i for i, (x, y) in enumerate(zip(first["rows"], last["rows"]), 1) if x != y), None
    )
    assert changes == (22 if incident else None)
    if incident:
        assert len(last["rows"]) == len(first["rows"]) + 1
        assert (
            last["rows"][changes - 1]["automatic"]
            and last["rows"][changes - 1]["event"]["id"] == 59
        )
    reuse = {
        r["snapshot"]["slot"]: r
        for r in first["reuse"]["comparisons"]
        if r["snapshot"]["slot"] in ("B", "C")
    }
    assert reuse["B"]["calculation"]["eligible"] is (not incident)
    assert not reuse["C"]["calculation"]["eligible"]
    assert all(not x["strategy_state"]["eligible"] and not x["selected"] for x in reuse.values())
    return dict(
        divergence_rows=[x["rows"][changes - 1] for x in (first, last)] if changes else None,
        launch=lab.ready,
        timings={"A": cold, "warm": warm, "B": worker, "C": historical},
        comparison=reuse,
        reports=reports,
        divergence=changes,
        world=account,
        held=limits,
    )


def validate_campaign(install: Installed, sdk: str, mode: str, pki, *, incident=False, label=None):
    name = label or f"{sdk}-review-{mode}"
    with author(install, sdk, mode, pki, name, incident=incident) as lab:
        result = exercise(lab, incident)
        result["portfolios"] = portfolios(lab)
        assert lab.author("lookup", "A")["progress"]["account"] == result["world"]
    emit(
        stage="campaign",
        sdk=sdk,
        mode=mode,
        scenario="incident" if incident else "normal",
        summary=result["world"]["summary"],
        artifact=result["launch"]["artifact"],
        first_difference=result["divergence"],
        timings=result["timings"],
        observations={key: r["observations"] for key, r in result["reports"].items()},
    )
    return result


def validate_valuation(install: Installed, sdk: str, mode: str, pki):
    """A posts a higher bid before B stops on the old quote and receives a late fill."""
    sample, expected = case("campaign_consistency")
    bid = next(price for name, price, _ in sample["cases"] if name == "rise")
    with author(install, sdk, mode, pki, f"{sdk}-marks-{mode}", closing_bid=bid) as lab:
        replay = validate(lab.author("submit", "C"))
        assert replay["state"] == "replay_only"
        assert replay["support"]["scope"]["observed"]["positions"] == expected["received"][1]
        assert replay["applied_positions"] == expected["applied"]
        assert replay["reuse"]["snapshot"]["position"] == expected["applied"][0][1]
        for slot in sample["slots"]:
            lab.commit(lab.author("submit", slot))
        lab.author("resume", "A")
        control(lab.socket, "hold_stage", service="dag", stage="first_record")
        partial = lab.author("resume", "B")
        lab.operate(review(partial, "stop", "withdraw", scope="strategy"))
        control(lab.socket, "hold_stage", service="dag", stage=None)
        stopped = lab.author("resume", "B")
        assert validate(stopped)["account"]["summary"][:6] == expected["before_late_fill"]
        late = review(stopped, "notice", "late", notice=sample["notice"][1])
        receipt = lab.operate(late)
        assert receipt["notice_applied"] and receipt == lab.operate(late)
        account = validate(lab.author("trace", "A"))["account"]
        assert account == validate(lab.author("lookup", "B"))["account"]
        assert account["summary"] == expected["balance"] + expected["net_nav"]["rise"]
        assert account["valuation_source"] == expected["position"]
        assert account["ledger"]["reconciled"]
        emit(
            stage="valuation",
            sdk=sdk,
            mode=mode,
            summary=account["summary"],
            source=account["valuation_source"],
            applied=replay["applied_positions"],
        )
