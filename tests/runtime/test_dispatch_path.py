"""A physical attempt is evidence on the single committed command, not its identity."""

import json
from dataclasses import replace
from pathlib import Path

import pytest
from qmtl_runtime.dispatch import Journal, command_record, recoverable
from qmtl_runtime.dispatch_path import Attempt
from qmtl_runtime.transport import Failure, decode, encode

from scripts.action_cases import episode
from scripts.dispatch_cases import (
    config,
    grant,
    prepared,
    quote,
    record,
    request,
    reserve,
    revoke,
    send,
    trade,
)

cases = json.loads(Path("contracts/fixtures/network_paths.json").read_bytes())
data, want = cases["input"]["send"], cases["expected"]["send"]
initial = data["durable_consumption"]
selected = Attempt(initial["command"], 5, "new", initial["path"], 7, 1, initial["attempt"])
req = request(data["command"], data["reservation_units"])
event = send(req)
later = replace(selected, connection=data["on_restart"]["available_path"], generation=8)


def test_one_issuance_and_one_late_fill_across_routes(tmp_path, kernel_path):
    path = tmp_path / "account"
    with Journal(path, kernel_path, config(), create=True) as owner:
        record(owner, prepared(req))
        receipt = owner.apply("open", event, attempt=selected)
        logical = command_record(receipt.frame)
        assert receipt.outbound == encode(logical)
        first = owner.read()
        (issued,) = first.issued
        assert issued.attempt == selected and issued.key == "open"
        assert issued.order_reserved == issued.account_reserved == want["held_while_unknown"]
        assert issued.fingerprint == logical["digest"] and issued.owner_epoch == 1
    with Journal(path, kernel_path, config()) as owner:
        assert owner.read() == first
        duplicate = owner.apply("open", event, attempt=later)
        assert duplicate.duplicate and duplicate.outbound is None
        assert owner.read() == first
        assert recoverable(duplicate.frame)["action"] == "reconcile"
        retry = owner.apply("another", event, attempt=later)
        assert retry.outbound is None
        for i, (_, command, fill, units) in enumerate(data["late_fills"]):
            assert command == issued.order
            owner.apply(f"fill{i}", trade(req, 6 + i, units, fill))
        replay = owner.read()
        assert len(replay.issued) == want["consumptions"]
        assert replay.issued == first.issued
        assert replay.frames[-1]["used"] == want["unique_filled_units"]
        assert replay.frames[-1]["reserved"] == want["remaining_units"]


def test_paths_change_receipts_but_not_claims_or_order_bytes(tmp_path, kernel_path):
    results = []
    for route in (None, selected, later):
        with Journal(tmp_path / str(len(results)), kernel_path, config(), create=True) as owner:
            owner.apply("grant", grant(req))
            entries = owner.apply_ready(
                (("q", quote()), ("reserve", reserve(req)), ("open", event)), attempt=route
            )
            results.append((owner.read(), entries[-1].outbound))
    assert len({r.digest for r, _ in results}) == 3
    assert all(r.frames == results[0][0].frames for r, _ in results)
    assert len({body for _, body in results}) == 1 and results[0][1]
    assert not results[0][0].issued


@pytest.mark.parametrize(
    "change", ["incomplete", "wrong_command", "consumption", "non_command", "extra"]
)
def test_partial_or_rebound_issuance_cannot_recover(tmp_path, kernel_path, change):
    path = tmp_path / "account"
    with Journal(path, kernel_path, config(), create=True) as owner:
        record(owner, prepared(req))
        owner.apply("open", event, attempt=selected)
        db = owner._db
        body = decode(db.execute("select dispatch from entries where request='open'").fetchone()[0])
        key = "open"
        match change:
            case "incomplete":
                body = body["consumption"]
            case "wrong_command":
                body["path"]["command"] = "B"
            case "consumption":
                body["consumption"]["reserved"] = 0
            case "non_command":
                key = "e1"
            case "extra":
                body["path"]["generation"] = 12
        with db:
            db.execute("update entries set dispatch=? where request=?", (encode(body), key))
    with pytest.raises(Failure, match="recovery_required"):
        Journal(path, kernel_path, config())


def test_path_must_match_the_consumed_command(tmp_path, kernel_path):
    scenario = episode("after_final")
    names = {"open": "O", "amend": "M", "cancel": "C", "replace": "R"}
    path = tmp_path / "account"
    with Journal(path, kernel_path, scenario.config, create=True) as owner:
        for key, value in scenario.events:
            if key not in names:
                owner.apply(key, value)
                continue
            before = owner.read()
            with pytest.raises(Failure, match="request_conflict"):
                owner.apply(key, value, attempt=selected)
            assert owner.read() == before
            result = owner.apply(key, value, attempt=replace(selected, command=names[key]))
            assert result.outbound == encode(command_record(result.frame))
        assert {row.key: row.attempt.command for row in owner.read().issued} == names


def test_revoked_grant_never_leaves_dispatch_evidence(tmp_path, kernel_path):
    with Journal(tmp_path / "authority", kernel_path, config(), create=True) as owner:
        record(owner, prepared(req))
        owner.apply("withdraw", revoke(req, 3))
        rejected = owner.apply("open", event, attempt=selected)
        assert rejected.outbound is None
        assert not owner.read().issued
