"""Public, read-only combined Spot streams. No user-supplied endpoints or credentials."""

from __future__ import annotations

import sqlite3
import sys
import time
from contextlib import asynccontextmanager
from dataclasses import dataclass
from pathlib import Path

from .market_plan import MAX_STREAMS, positive, symbol
from .market_store import allocate_route
from .market_stream import Quote, Route
from .transport import Failure, decode, fields, natural

WINDOW_US = 300_000_000
ATTEMPTS = 240
BUDGET = """create table if not exists market_attempts (at_us integer not null)"""


@dataclass(frozen=True, slots=True)
class Cooldown:
    delay_us: int

    def __post_init__(self):
        positive(self.delay_us)


def clock():
    """UTC at initialization. Local elapsed time never follows subsequent wall-clock jumps."""
    offset = time.time_ns() - time.monotonic_ns()
    return lambda: (offset + time.monotonic_ns()) // 1000


def _charge(db: sqlite3.Connection, now_us: int) -> int:
    """Begin before any DML, including when implicit transactions are disabled."""
    natural(now_us)
    if getattr(db, "autocommit", None) is True:
        # In this mode the connection context never commits or rolls back.
        raise Failure("recovery_required", stage="market")
    if not db.in_transaction:
        db.execute("begin immediate")
    db.execute("delete from market_attempts where at_us<=?", (now_us - WINDOW_US,))
    used, oldest = db.execute("select count(*),min(at_us) from market_attempts").fetchone()
    if used >= ATTEMPTS:
        return oldest + WINDOW_US - now_us
    charge = db.execute("insert into market_attempts values(?)", (now_us,))
    if charge.rowcount != 1:
        raise Failure("recovery_required", stage="market")
    return 0


def reserve(db: sqlite3.Connection, now_us: int) -> int:
    """A standalone charge is durable on return."""
    with db:
        return _charge(db, now_us)


def allocate(db: sqlite3.Connection, now_us: int, connection: int) -> Route | Cooldown:
    """One durable, project-wide generation per charged attempt, even across clock rollback."""
    with db:
        if delay := _charge(db, now_us):
            return Cooldown(delay)
        return allocate_route(db, connection, now_us)


def endpoint(names: tuple[str, ...]) -> str:
    if not names or len(names) > MAX_STREAMS or len(set(names)) != len(names):
        raise Failure("invalid_input", stage="market")
    return "wss://data-stream.binance.vision/stream?streams=" + "/".join(
        symbol(name).lower() + "@bookTicker" for name in names
    )


def parse_frame(raw: bytes, names: tuple[str, ...]) -> Quote:
    data = decode(raw)
    if isinstance(data, dict) and data.get("e") == "serverShutdown":
        raise Failure("server_shutdown", stage="market")
    fields(data, {"stream", "data"})
    if isinstance(data["data"], dict) and data["data"].get("e") == "serverShutdown":
        raise Failure("server_shutdown", stage="market")
    quote = Quote.parse(data["data"])
    if quote.name not in names or data["stream"] != quote.name.lower() + "@bookTicker":
        raise Failure("wrong_scope", stage="market")
    return quote


def transport():
    # The standalone host installs its private pure Python library. Client-only
    # distributions never execute the server or import a websocket package.
    private = Path(__file__).parent / "_bin" / "websockets.zip"
    if private.is_file() and str(private) not in sys.path:
        sys.path.insert(0, str(private))
    from websockets.asyncio.client import connect
    from websockets.exceptions import WebSocketException

    class Public(connect):
        def process_redirect(self, exc):
            return exc

    return Public, WebSocketException


@asynccontextmanager
async def stream(names: tuple[str, ...]):
    # One SUBSCRIBE encoded in the URL. The protocol answers server PINGs with
    # the original payload. No control-message loop or client PING traffic.
    connect, protocol_error = transport()
    try:
        async with connect(
            endpoint(names),
            compression=None,
            proxy=None,
            ping_interval=None,
            open_timeout=8,
            close_timeout=1,
            max_queue=64,
            max_size=16384,
        ) as socket:

            async def frames():
                while True:
                    yield await socket.recv(decode=False)

            yield frames()
    except protocol_error:
        # Do not expose rejection text or connection parameters from the peer.
        raise Failure("stream_error", stage="market") from None
