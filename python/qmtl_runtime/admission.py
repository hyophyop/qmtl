"""Single-owner loopback readers. Reuse the socket and check every new message."""

from __future__ import annotations

from collections.abc import Callable, Iterator
from contextlib import contextmanager
import select

from .transport import Channel, Failure

Admit = Callable[[str, str, str], dict]
Read = Callable[[dict], dict]


@contextmanager
def reads(channel: Channel) -> Iterator[Read]:
    if channel.address.scheme != "http":
        yield channel.call
        return
    connection = channel.address.connect(channel.timeout, channel.trust)

    def check(body: dict) -> dict:
        try:
            # EOF or unsolicited bytes on an idle link. Reconnect before sending.
            sock = connection.sock
            if sock is not None and select.select([sock], [], [], 0)[0]:
                connection.close()
            return channel.exchange(connection, body)
        except (OSError, ValueError) as exc:
            connection.close()
            raise Failure("connection_failed", stage="transport") from exc
        except BaseException:
            # No automatic retry after sending, even when the reply is lost.
            connection.close()
            raise

    try:
        yield check
    finally:
        connection.close()


@contextmanager
def admissions(world: Channel) -> Iterator[Admit]:
    with reads(world) as send:

        def check(subject: str, scope: str, action: str) -> dict:
            return send(dict(op="admit", subject=subject, world=scope, action=action))

        yield check
