"""A sequential service owner may reuse its loopback socket, never a decision."""

from __future__ import annotations

from collections.abc import Callable, Iterator
from contextlib import contextmanager
import select

from .transport import Channel, Failure

Admit = Callable[[str, str, str], dict]


@contextmanager
def admissions(world: Channel) -> Iterator[Admit]:
    connection = world.address.connect(world.timeout, world.trust)

    def check(subject: str, scope: str, action: str) -> dict:
        body = dict(op="admit", subject=subject, world=scope, action=action)
        if world.address.scheme != "http":
            return world.call(body)
        try:
            # EOF or unsolicited bytes on an idle link. Reconnect before sending.
            sock = connection.sock
            if sock is not None and select.select([sock], [], [], 0)[0]:
                connection.close()
            return world.exchange(connection, body)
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
