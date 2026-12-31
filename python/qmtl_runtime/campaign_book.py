"""Reconcile the actions actually recorded by a campaign against the world book."""

from __future__ import annotations

import sqlite3
import time

from .assessment import CASH, FEE, MAX_LOTS, PRICE_SCALE
from .campaign_prices import Hold, Quote, latest
from .campaign_store import File, require, retained
from .kernel import Kernel
from .recording import fingerprint
from .transport import Failure, decode, encode


COMMANDS = frozenset(("new", "cancel", "amend"))


def scope(account: str) -> dict:
    return dict(
        account=account,
        world="paper",
        market="X",
        currency="USD",
        scale=100,
        lot=1,
        schema=1,
        rule=1,
        round="per_lot",
    )


def prepared(file: File):
    sim = file.evidence["report"].get("simulation")
    retained(sim is not None and file.evidence["binding"]["execution"] == "paper")
    return sim["postings"]


def opening_quote(file: File) -> Quote:
    posting = next((entry for entry in prepared(file) if entry[1] == "mark"), None)
    retained(posting is not None)
    return Quote.posted(file, posting)


def enroll(db: sqlite3.Connection, file: File):
    assignment = db.execute(
        "select run from assignments where account=? and slot=?", (file.account, file.slot)
    ).fetchone()
    if assignment:
        if assignment["run"] != file.run:
            raise Failure("slot_in_use", stage="allocation")
        return
    db.execute(
        "insert into assignments values(?,?,?,?,0,?)",
        (file.run, file.account, file.slot, time.time_ns(), file.proof),
    )


def journal(db: sqlite3.Connection, file: File) -> list[dict]:
    membership = db.execute("select * from assignments where run=?", (file.run,)).fetchone()
    if not membership:
        retained(not any(event["action"][0] == "activate" for event in file.history))
        return []
    retained(membership["account"] == file.account and membership["slot"] == file.slot)
    retained(any(event["action"][0] == "activate" for event in file.history))
    possible = prepared(file)
    entries = []
    head = file.proof
    for row in db.execute("select * from recording_log where run=? order by seq", (file.run,)):
        n = row["n"]
        data = decode(row["record"])
        retained(0 <= n < len(possible) and possible[n] == data)
        retained(row["kind"] in ("record", "notice") and row["revision"] <= file.version)
        if row["kind"] == "record":
            retained(n == len(entries))
        else:
            retained(data[1] in ("fill", "released"))
        head = fingerprint([head, row["seq"], n, row["revision"], row["kind"], data, row["at_ns"]])
        retained(head == row["seal"])
        entries.append({**dict(row), "record": data})
    retained(head == membership["head"] and len(entries) == membership["posted"])
    return entries


def record(db: sqlite3.Connection, file: File, numbers: list[int], *, late=False):
    if not numbers:
        return
    history = journal(db, file)
    existing = {entry["n"] for entry in history}
    possible = prepared(file)
    head = history[-1]["seal"] if history else file.proof
    kind = "notice" if late else "record"
    seq = db.execute("select coalesce(max(seq),0) from recording_log").fetchone()[0]
    for n in numbers:
        seq += 1
        retained(n not in existing and 0 <= n < len(possible))
        row = possible[n]
        if late:
            retained(row[1] in ("fill", "released"))
        else:
            retained(n == len(existing))
        now = time.time_ns()
        head = fingerprint([head, seq, n, file.version, kind, row, now])
        db.execute(
            "insert into recording_log(seq,run,n,revision,kind,record,at_ns,seal) values(?,?,?,?,?,?,?,?)",
            (seq, file.run, n, file.version, kind, encode(row), now, head),
        )
        existing.add(n)
    changed = db.execute(
        "update assignments set posted=?,head=? where run=?", (len(existing), head, file.run)
    )
    retained(changed.rowcount == 1)


def late_notice(db: sqlite3.Connection, file: File, notice: str) -> bool:
    entries = journal(db, file)
    possible = prepared(file)
    matches = [
        (i, entry)
        for i, entry in enumerate(possible)
        if entry[1] in ("fill", "released") and entry[2] == notice
    ]
    if len(matches) != 1:
        raise Failure("unknown_fill", stage="notice")
    n, entry = matches[0]
    recorded = {row["n"] for row in entries}
    if n in recorded:
        return False
    # Locate the actual recording command. Neither a simulated order nor
    # another run's identical local order id can provide the evidence.
    target = entry[3] if entry[1] == "fill" else entry[2]
    required = "new" if entry[1] == "fill" else "cancel"
    if not any(r["n"] < n and r["record"][1:3] == [required, target] for r in entries):
        raise Failure("invalid_order", stage="notice")
    # A simulated fill after a missing amendment has no confirmed price.
    if any(
        event[1] == "amend" and event[3] == target and i not in recorded
        for i, event in enumerate(possible[:n])
    ):
        raise Failure("invalid_order", stage="notice")
    record(db, file, [n], late=True)
    return True


def project(
    entries: list[dict], members: dict[str, File]
) -> tuple[list[list], list[dict], list[Quote]]:
    """Translate stable, run-local command and receipt names to book references."""
    orders = {}
    cancellations = {}
    rows = []
    links = []
    quotes = []
    for entry in entries:
        frame, op, *payload = entry["record"]
        run = entry["run"]
        file = members[run]
        if op == "mark":
            quotes.append(Quote.posted(file, entry["record"]))
            continue
        slot = file.slot
        key = f"R{entry['seq']}"
        events = []
        if op == "new":
            order, price, n = payload
            retained((run, order) not in orders)
            orders[(run, order)] = (key, price * PRICE_SCALE)
            events.append(["reserve", key, "buy", [[slot, n]], price * PRICE_SCALE, FEE])
        elif op == "amend":
            _, order, price = payload
            retained((run, order) in orders)
            reference, _ = orders[(run, order)]
            orders[(run, order)] = (reference, price * PRICE_SCALE)
            events.append(["amend", key, reference, price * PRICE_SCALE])
        elif op == "fill":
            _, order, n = payload
            retained((run, order) in orders)
            reference, price = orders[(run, order)]
            events.extend(
                [["fill", key, reference, n, price, n * FEE], ["settle", f"S{entry['seq']}", key]]
            )
        elif op == "cancel":
            ident, order = payload
            retained((run, order) in orders)
            cancellations[(run, ident)] = orders[(run, order)][0]
        elif op == "released":
            ident, cumulative = payload
            retained((run, ident) in cancellations)
            events.append(["cancel", key, cancellations[(run, ident)], cumulative])
        else:
            raise Failure("recovery_required", stage="campaign_book")
        rows.extend(events)
        links.append(
            dict(
                run=run,
                slot=slot,
                frame=frame,
                action=op,
                reference=payload[0],
                entries=events,
                version=entry["revision"],
                recorded_ns=entry["at_ns"],
                late=entry["kind"] == "notice",
            )
        )
    return rows, links, quotes


def assignment(file: File) -> tuple[str, int, bool]:
    actions = [e["action"] for e in file.history]
    ceilings = [action[3] for action in actions if action[0] == "approve"]
    retained(bool(ceilings) and len(set(ceilings)) == 1)
    # A stop always creates a distinct target. Apply and reconcile cannot
    # have occurred before that target, even after a prior recheck.
    closed = [act[0] for act in actions[-3:]] == ["stop", "apply", "reconcile"]
    return file.slot, ceilings[0], closed


class View:
    """Reuse verified inputs only during one read on the single World writer."""

    def __init__(self, db: sqlite3.Connection, current: File | None = None):
        self.db = db
        self.files = {current.run: current} if current else {}
        self.entries: dict[str, list[dict]] = {}

    def file(self, run: str) -> File:
        if run not in self.files:
            self.files[run] = require(self.db, run)
        return self.files[run]

    def records(self, file: File) -> list[dict]:
        if file.run not in self.entries:
            self.entries[file.run] = journal(self.db, file)
        return self.entries[file.run]


def reconcile(view: View, kernel: Kernel, account: str) -> dict:
    members = [
        view.file(r[0])
        for r in view.db.execute(
            "select run from assignments where account=? order by slot", (account,)
        )
    ]
    by_run = {member.run: member for member in members}
    active = view.db.execute(
        "select distinct c.run from campaigns c join reviews r on c.run=r.run where c.account=?",
        (account,),
    )
    for (run,) in active:
        if run not in by_run:
            retained(not any(e["action"][0] == "activate" for e in view.file(run).history))
    first = [opening_quote(f) for f in members]
    opening = [
        [f.slot, f.evidence["opening"], q.bid * PRICE_SCALE]
        for f, q in zip(members, first, strict=True)
    ]
    records = sorted((r for f in members for r in view.records(f)), key=lambda r: r["seq"])
    rows, links, quotes = project(records, by_run)
    source = None
    if members:
        price = latest(quotes or first)
        if isinstance(price, Hold):
            source = {"reason": price.value}
        else:
            source = price.describe("recorded" if quotes else "opening")
            rows.append(["mark", "valuation", price.bid * PRICE_SCALE])
    projected = kernel(
        "campaignBook",
        assignments=[assignment(m) for m in members],
        scope=scope(account),
        domain="recording",
        cash=CASH,
        capacity=MAX_LOTS,
        opening=opening,
        events=rows,
    )
    result = projected["ledger"]
    cash, lots, reserved, _, _, _, fees, _ = result["book"]
    count = sum(link["action"] in COMMANDS for link in links)
    fills = sum(link["action"] == "fill" for link in links)
    net = result["world"][-1] if "world" in result else None
    return dict(
        ledger=result,
        valuation_source=source,
        allocation=projected["allocation"],
        links=links,
        opening=opening,
        members=[{"slot": f.slot, "run": f.run, "proof": f.proof} for f in members],
        summary=[count, fills, reserved, cash, lots, fees, net, result.get("nav")],
    )


def exposure(view: View, file: File, account: dict) -> dict:
    """Bind the ledger's global reservation keys to one run's local orders."""
    slot = file.slot
    if not any(member["run"] == file.run for member in account["members"]):
        return dict(charged=0, owned=0, orders=[])
    pending = account["ledger"]["outstanding"]
    owned = file.evidence["opening"]
    orders = {}
    cancellations = {}
    for row in view.records(file):
        _, action, *values = row["record"]
        if action == "new":
            orders[values[0]] = pending.get(f"R{row['seq']}", 0)
        elif action == "fill":
            owned += values[2]
        elif action == "cancel":
            cancellations[values[0]] = values[1]
        elif action == "released":
            cancellations.pop(values[0], None)
    closing = set(cancellations.values())
    return dict(
        charged=account["allocation"]["by_slot"][slot],
        owned=owned,
        orders=[[key, n, key in closing] for key, n in orders.items() if n],
    )
