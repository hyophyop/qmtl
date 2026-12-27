"""Isolated writer trial. Combine work already queued when a writer becomes free."""

from __future__ import annotations

import sqlite3
from collections import Counter, deque
from dataclasses import dataclass, field
from threading import Event, Lock

from qmtl_runtime.market_store import Write
from qmtl_runtime.transport import Failure


@dataclass(slots=True)
class Ticket:
    change: Write
    completed: Event = field(default_factory=Event)
    leader: bool = False
    failure: BaseException | None = None


def persist(db, tickets):
    """A single bad CAS or row cannot poison independent readers."""
    if len(tickets) == 1:
        tickets[0].change.persist(db)
        return
    db.execute("begin immediate")
    for item in tickets:
        db.execute("savepoint consumer")
        try:
            item.change.persist(db)
        except (Failure, sqlite3.IntegrityError) as exc:
            db.execute("rollback to consumer")
            item.failure = exc
        finally:
            db.execute("release consumer")


class Ready:
    """One trial per project writer. No worker, timer or wait for a fuller batch."""

    def __init__(self, apply: bool):
        self.apply = apply
        self.pending = deque()
        self.lock = Lock()
        self.busy = False
        self.sizes = Counter()
        self.peak = 0

    def __call__(self, transaction, change: Write):
        item = Ticket(change)
        with self.lock:
            if not self.busy:
                item.leader = True
                self.busy = True
            else:
                self.pending.append(item)
                self.peak = max(self.peak, len(self.pending))
        if not item.leader:
            item.completed.wait()
        if item.leader:
            self._drain(transaction, item)
        if item.failure is not None:
            raise item.failure

    def _drain(self, transaction, item):
        with self.lock:
            count = min(1 + len(self.pending), 4)
            self.sizes[count] += 1
            batch = [item]
            if self.apply:
                batch.extend(self.pending.popleft() for _ in range(count - 1))
        try:
            with transaction as db:
                persist(db, batch)
        except BaseException as exc:
            for ticket in batch:
                ticket.failure = exc
        finally:
            for ticket in batch[1:]:
                ticket.completed.set()
            with self.lock:
                if self.pending:
                    follower = self.pending.popleft()
                    follower.leader = True
                    follower.completed.set()
                else:
                    self.busy = False

    def summary(self):
        if self.pending or self.busy:
            raise ValueError("writer not drained")
        return dict(
            commits=sum(self.sizes.values()),
            sizes={str(n): v for n, v in self.sizes.items()},
            peak=self.peak,
        )
