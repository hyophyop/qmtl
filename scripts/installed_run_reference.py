"""Reopen runs from a separate client directory and independent, short-lived sessions."""

import asyncio
import json
import subprocess
from dataclasses import dataclass
from pathlib import Path


def python_reader(world, invoke, requests):
    from qmtl import Failure

    def one(request):
        ((operation, key),) = request.items()
        try:
            run = invoke(world.lookup(key) if operation == "lookup" else world.reopen(key))
            if operation == "resume":
                run = invoke(run.resume())
            return [str(run.reference()), run.summary()["stage"]]
        except Failure as error:
            return error.code

    return [one(request) for request in requests]


def rust_reader(path, binary, requests, *, asynchronous):
    mode = "references_async" if asynchronous else "references"
    result = subprocess.run(
        [binary, path, mode, "batch"],
        check=True,
        timeout=45,
        input=json.dumps(requests).encode(),
        stdout=subprocess.PIPE,
    )
    return json.loads(result.stdout)


@dataclass(frozen=True)
class Readers:
    path: Path
    binary: str
    contract: dict

    def _read(self, requests):
        from qmtl import AsyncSession, Session

        with Session.connect(self.path) as session:
            yield python_reader(session.world("paper"), lambda v: v, requests)
        with asyncio.Runner() as loop:
            client = loop.run(AsyncSession.connect(self.path))
            try:
                yield python_reader(client.world("paper"), loop.run, requests)
            finally:
                loop.run(client.close())
        for asynchronous in (False, True):
            yield rust_reader(self.path, self.binary, requests, asynchronous=asynchronous)

    def verify(self, cases):
        requests, expected = zip(*cases, strict=True)
        expected = list(expected)
        results = list(self._read(requests))
        assert len(results) == 4
        assert all(reply == expected for reply in results), (results, expected)
        assert not any(self.path.parent.glob(".qmtl-requests-*"))
        return results

    def save(self, held):
        # Reading in Rust and Python also has to reproduce the identical token.
        token = str(held.reference())
        assert len(token) == 105
        *_, rust = self.verify([({"lookup": held.request_id}, [token, "accepted"])])
        return rust[0][0]

    def restart(self, token):
        code = self.contract["expected"]["malformed"][0]
        digest = self.contract["expected"]["text"].rsplit(":", 1)[-1]
        invalid = [
            (
                {
                    "reopen": text.format(
                        sum=digest, upper=digest.upper(), nonhex="z" + digest[1:], long="a" * 81
                    )
                },
                code,
            )
            for text in self.contract["input"]["malformed"]
        ]
        outcomes = self.contract["expected"]["cases"]
        self.verify(
            [
                *invalid,
                ({"reopen": token}, [token, "accepted"]),
                ({"reopen": changed(token)}, outcomes["changed"]),
            ]
        )

    def absent(self, token):
        self.verify([({"reopen": token}, self.contract["expected"]["cases"]["lost"])])

    def restored(self, original, current):
        expected = self.contract["expected"]["cases"]
        # A genuine checksum from a different run must also fail.
        mixed = current.rsplit(":", 1)[0] + ":" + original.rsplit(":", 1)[1]
        self.verify(
            [
                ({"reopen": original}, expected["replacement"]),
                ({"reopen": mixed}, expected["changed"]),
                ({"reopen": current}, [current, "accepted"]),
            ]
        )

    def revoked(self, original, current):
        expected = self.contract["expected"]["cases"]
        self.verify(
            [
                ({"reopen": original}, expected["revoked_absent"]),
                ({"reopen": changed(current)}, expected["revoked_changed"]),
                ({"reopen": current}, expected["revoked"]),
            ]
        )

    def resume(self, current):
        requests = [{"resume": current}]
        assert rust_reader(self.path, self.binary, requests, asynchronous=True) == [
            [current, "reconciled"]
        ]
        self.verify([({"reopen": current}, [current, "reconciled"])])


def changed(token):
    return token[:-1] + ("0" if token[-1] != "0" else "1")
