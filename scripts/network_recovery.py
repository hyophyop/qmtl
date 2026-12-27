"""Exit at a real durability boundary. Restore with optional work switched off."""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tempfile
from contextlib import contextmanager
from dataclasses import replace
from pathlib import Path
from time import monotonic_ns
from unittest.mock import patch

from qmtl_runtime.dispatch import Journal, recoverable
from qmtl_runtime.dispatch_path import Attempt
from qmtl_runtime.market_history import observe
from qmtl_runtime.market_plan import Binance
from qmtl_runtime.market_store import (
    DDL,
    Job,
    check_job,
    commit_pending,
    replay,
    stage,
    writer,
)
from qmtl_runtime.market_stream import Pick, Quote, Route

from . import market_recording
from .action_cases import episode, order
from .action_trial import boundary
from .dispatch_cases import case
from .latency_io import digest, kernel_path
from .market_report import COMMAND, require
from .network_baseline import OUTPUT
from .network_options import effects
from .network_probe import ADOPTION, CHOICES, capture_meta, finish
from .network_ready import Ticket, persist

POINTS = ("selected", "applied", "consumed")
CUT = 73
MARKET = "BTCUSDT"
RACE = case("market_data")[0]["race"]
PLAN = Binance.book_ticker(MARKET, connections=4).latest(RACE["ttl_us"], 1)
JOBS = tuple(Job(reader, reader, "trial", PLAN) for reader in ("A", "B"))


def pick():
    slot, gen, seq, bid, ask, start, checked = RACE["copies_in_owner_order"][0]
    q = Quote.parse(dict(s=MARKET, u=seq, b=str(bid), a=str(ask), B="1", A="1"))
    return Pick(q, Route(slot, gen), RACE["session"], 1, start, checked)


def flush(db, batch, event):
    ready = [Ticket(stage(job, MARKET, replay(db, job, MARKET), (event,))) for job in JOBS]
    for group in [ready] if batch else [[t] for t in ready]:
        with db:
            persist(db, group)
        require(all(t.failure is None for t in group), "failed ready job")


@contextmanager
def interrupt(path, mode):
    """Stop after the selected account commits but before its first byte."""
    with boundary(path, mode) as (_, read):

        def first_write(body):
            require(path.name == "destination-20" and digest(body) == COMMAND, "wrong effect")
            os._exit(CUT)

        yield first_write, read


def child(folder, method, point):
    option = CHOICES[method]
    batch = option.ready == "apply"
    with (
        effects(option) as (controls, _),
        patch.object(market_recording, "boundary", interrupt),
        controls(folder, 21) as commands,
        writer(folder / "market") as db,
    ):
        require(db.execute("pragma journal_mode=wal").fetchone() == ("wal",), "WAL")
        require(db.execute("pragma synchronous").fetchone() == (2,), "FULL")
        db.executescript(DDL)
        with db:
            for job in JOBS:
                check_job(db, job, initial=True)
        selection = pick()
        flush(db, batch, selection)
        if point == "selected":
            os._exit(CUT)
        flush(db, batch, observe(PLAN, selection, 1, lambda: RACE["apply_us"][0]))
        if point == "applied":
            os._exit(CUT)
        commands.send(20)
        commands.finish()
        raise ValueError("command was never consumed")


def restore_market(folder, point):
    pending = point == "selected"
    clock = iter([123] * 6)
    with writer(folder / "market") as db:
        for job in JOBS:
            check_job(db, job, initial=False)
            cut = replay(db, job, MARKET)
            require(
                cut.entries == 2 - int(pending) and cut.history.count == int(not pending),
                "wrong cut",
            )
            commit_pending(db, job, MARKET, cut, lambda: next(clock))
    with writer(folder / "market") as db:
        checked = []
        for job in JOBS:
            end = replay(db, job, MARKET)
            obs = end.history.latest
            require(
                end.entries == 2 and end.history.count == 1 and not end.history.pending,
                "lost observation",
            )
            require(
                obs.pick == pick()
                and obs.decision.expires_us == 150
                and obs.decision.outcome == "wide",
                "changed observation",
            )
            require(obs.decision.applied_us == (123 if pending else 103), "reapplied")
            checked.append(end.digest)
    return checked


def restore_account(folder, point, kernel):
    trial = episode("after_final")
    issued = point == "consumed"
    route = Attempt("O", 1, "file", "destination-20", 1, 1, 1)
    path = folder / "account-20"
    dest = folder / "destination-20"
    require(
        not dest.read_bytes() and not (folder / "destination-0").read_bytes(), "unexpected send"
    )
    with Journal(folder / "account-0", kernel, trial.config) as other:
        spare = other.read()
        require(not spare.issued and len(spare.keys) == 4, "other owner changed")
    with Journal(path, kernel, trial.config) as owner:
        cut = owner.read()
        require(
            len(cut.keys) == (7 if issued else 4) and len(cut.issued) == int(issued),
            "wrong owner cut",
        )
        if not issued:
            # An explicit input from the isolated replay. No market event grants a send.
            result = owner.apply_ready(trial.events[4:7], attempt=route)
            body = result[-1].outbound
            require(body is not None and digest(body) == COMMAND, "different fresh command")
            with dest.open("ab", buffering=0) as file:
                require(file.write(body) == len(body), "short write")
        duplicate = owner.apply(*trial.events[6], attempt=replace(route, generation=2))
        require(duplicate.duplicate and duplicate.outbound is None, "reissued")
    with Journal(path, kernel, trial.config) as owner:
        end = owner.read()
        (record,) = end.issued
        state = recoverable(end.frames[-1])
        require(
            end.keys == tuple(k for k, _ in trial.events[:7]) and record.attempt == route,
            "path changed",
        )
        require(
            state["action"] == "reconcile"
            and state["reserved"]
            == record.account_reserved
            == record.order_reserved
            == order("initial")["quantity"],
            "reservation lost",
        )
    data = dest.read_bytes()
    require(not data if issued else digest(data) == COMMAND, "unconfirmed effect retried")
    return dict(
        account=end.digest, bytes=len(data), reserved=state["reserved"], action=state["action"]
    )


def trial(method, point, folder, kernel):
    start = monotonic_ns()
    status = subprocess.run(
        [sys.executable, "-m", "scripts.network_recovery", "--child", folder, method, point],
        env={**os.environ, "QMTL_KERNEL": str(kernel)},
        timeout=30,
        check=False,
    )
    stopped = monotonic_ns()
    require(status.returncode == CUT, "failed before durable exit")
    receipts = restore_market(folder, point)
    account = restore_account(folder, point, kernel)
    end = monotonic_ns()
    return dict(
        method=method,
        point=point,
        setup_to_exit_ns=stopped - start,
        recover_check_ns=end - stopped,
        market=receipts,
        **account,
    )


def verify(rows):
    market = {}
    accounts = set()
    points = ((method, point) for method in CHOICES for point in POINTS)
    for (method, point), row in zip(points, rows, strict=True):
        require(row["method"] == method and row["point"] == point, "different recovery matrix")
        require(
            all(
                type(row[k]) is int and row[k] > 0 for k in ("setup_to_exit_ns", "recover_check_ns")
            ),
            "missing recovery costs",
        )
        require(
            row["bytes"] == (0 if point == "consumed" else 331)
            and row["reserved"] == 4
            and row["action"] == "reconcile",
            "incorrect recovery",
        )
        require(len(row["market"]) == len(set(row["market"])) == 2, "merged consumers")
        for seal in (*row["market"], row["account"]):
            require(len(seal) == 64 and bytes.fromhex(seal).hex() == seal, "invalid recovery seal")
        accounts.add(row["account"])
        require(market.setdefault(point, row["market"]) == row["market"], "changed consumer")
    require(
        len(accounts) == 1 and market["applied"] == market["consumed"] != market["selected"],
        "changed replay or cut",
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group()
    action.add_argument("--child", nargs=3, help=argparse.SUPPRESS)
    action.add_argument("--out", type=Path)
    args = parser.parse_args()
    if args.child:
        path, method, point = args.child
        require(point in POINTS, "unknown interruption")
        child(Path(path), method, point)
        return
    if not args.out:
        data = json.loads((OUTPUT.parent / "recovery.json").read_bytes())
        require(data["study"] == digest(ADOPTION.read_bytes()), "different trial")
        verify(data["rows"])
        print(f"{len(data['rows'])} recovery cuts verified")
        return
    meta = capture_meta(ADOPTION, args.out)
    rows = []
    for method in CHOICES:
        for point in POINTS:
            with tempfile.TemporaryDirectory() as tmp:
                rows.append(trial(method, point, Path(tmp), kernel_path()))
    verify(rows)
    checked = finish(meta)
    with args.out.open("x") as f:
        json.dump(dict(**checked, rows=rows), f, indent=2, sort_keys=True)
        f.write("\n")


if __name__ == "__main__":
    main()
