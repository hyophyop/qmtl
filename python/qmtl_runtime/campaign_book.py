"""Reconcile the actions actually recorded by a campaign against the world book."""

from __future__ import annotations

import sqlite3
import time

from .assessment import CASH
from .campaign_obligations import COMMANDS, FEE, MAX_LOTS, PRICE_SCALE, obligations
from .campaign_prices import Hold, Quote, latest
from .campaign_store import File, Notice, require, retained
from .kernel import Kernel
from .recording import fingerprint
from .transport import Failure, decode, encode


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


def _late_index(possible: list, entries: list[dict], notice: Notice) -> int | None:
    # Select against the whole simulation, including notices already recorded.
    # A retry without a target must never pick another order on the second call.
    selected = None
    for index, entry in enumerate(possible):
        if entry[1] not in ("fill", "released") or entry[2] != notice.key:
            continue
        target = entry[3] if entry[1] == "fill" else entry[2]
        if notice.target is not None and notice.target != target:
            continue
        if selected is not None:
            raise Failure("unknown_fill", stage="notice")
        selected = index, target, "new" if entry[1] == "fill" else "cancel"
    if selected is None:
        raise Failure("unknown_fill", stage="notice")
    n, target, required = selected
    recorded = {row["n"] for row in entries}
    if n in recorded:
        return None
    if not any(r["n"] < n and r["record"][1:3] == [required, target] for r in entries):
        raise Failure("invalid_order", stage="notice")
    # A simulated fill after a missing amendment has no confirmed price.
    if any(
        possible[i][1] == "amend" and possible[i][3] == target and i not in recorded
        for i in range(n)
    ):
        raise Failure("invalid_order", stage="notice")
    return n


def late_notice(db: sqlite3.Connection, file: File, notice: Notice) -> bool:
    index = _late_index(prepared(file), journal(db, file), notice)
    if index is None:
        return False
    record(db, file, [index], late=True)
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
    position = obligations(file.evidence["binding"], account, (r["record"] for r in view.records(file)))
    return position if position is not None else dict(charged=0, owned=0, orders=[])
