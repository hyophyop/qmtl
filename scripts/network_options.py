"""One-factor changes in the isolated recording trial. No live exchange adapter."""

from __future__ import annotations

from contextlib import ExitStack, contextmanager
from dataclasses import dataclass
from unittest.mock import patch

from qmtl_runtime import market_store
from qmtl_runtime.market_history import Decision
from qmtl_runtime.market_stream import Pick
from qmtl_runtime.transport import encode

from .market_recording import recording
from .network_ready import Ready


@dataclass(frozen=True, slots=True)
class Option:
    name: str
    direct: bool = False
    ready: str = "off"
    workers: str = "off"


OPTIONS = (
    Option("off"),
    Option("direct", direct=True),
    Option("ready-observe", ready="observe"),
    Option("ready", ready="apply"),
    Option("workers-observe", workers="observe"),
    Option("workers", workers="apply"),
    Option("ready-workers", ready="apply", workers="apply"),
    Option("direct-workers", direct=True, workers="apply"),
    Option("direct-ready", direct=True, ready="apply"),
    Option("all", direct=True, ready="apply", workers="apply"),
)


def direct_row(event):
    """The same storage columns without a temporary public trace dictionary."""
    if isinstance(event, Pick):
        return (
            event.quote.update,
            "pick",
            encode(
                [
                    event.quote.wire(),
                    event.path.connection,
                    event.path.generation,
                    event.session,
                    event.owner_order,
                    event.received_us,
                    event.checked_us,
                    event.source_us,
                ]
            ),
        )
    if isinstance(event, Decision):
        return (
            None,
            "apply",
            encode(
                [
                    event.update,
                    event.order,
                    event.applied_us,
                    event.completed_us,
                    event.send_check_us,
                    event.expires_us,
                    event.outcome,
                ]
            ),
        )
    return None, "hold", encode(event.wire())


class Partition:
    """Each account and SQLite handle stays with its assigned worker until close."""

    def __init__(self, owners, assignment):
        self.owners = owners
        self.assignment = assignment

    def send(self, index):
        if index in self.assignment:
            choice = self.assignment[index]
            self.owners[choice if len(self.owners) > 1 else 0].send(index)

    def finish(self):
        results = [owner.finish() for owner in self.owners]
        if len({r["payload"] for r in results}) != 1:
            raise ValueError("different recording commands")
        return dict(rows=[row for r in results for row in r["rows"]], payload=results[0]["payload"])


def owners(apply):
    @contextmanager
    def assigned(root, n):
        assignment = {index: i % 2 for i, index in enumerate(range(0, n, 20))}
        count = 2 if apply else 1
        with ExitStack() as stack:
            pool = []
            for rank in range(count):
                pool.append(stack.enter_context(recording(root, n, rank=rank, count=count)))
            yield Partition(pool, assignment)

    return assigned


@contextmanager
def effects(option: Option):
    with ExitStack() as stack:
        if option.direct:
            stack.enter_context(patch.object(market_store, "_row", direct_row))
        ready = None
        if option.ready != "off":
            ready = Ready(option.ready == "apply")
            stack.enter_context(patch.object(market_store, "commit", ready))
        controls = recording if option.workers == "off" else owners(option.workers == "apply")
        yield controls, ready
