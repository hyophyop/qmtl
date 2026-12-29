"""Public, recording-only world handles. Polling and retry never resume work."""

from __future__ import annotations

import asyncio
import secrets
import time
from concurrent.futures import Future
from contextvars import copy_context
from dataclasses import dataclass, field
from threading import TIMEOUT_MAX
from typing import TYPE_CHECKING, Literal

from qmtl_runtime import comparison_reply, first_result
from qmtl_runtime.config import COMPARISON
from qmtl_runtime.operation_rules import Spec, used
from qmtl_runtime.transport import Failure, decode, encode, identifier

from . import recording_summary, references, run_progress
from .authoring import draft
from .operations import Operation, Registry
from .run_reference import RunReference, receipt_bytes
from .strategy import same_plan
from .waiting import Wait

if TYPE_CHECKING:
    from .session import Session


def _invalid() -> Failure:
    return Failure("invalid_response", stage="world")


def _placement(plan, requested):
    if plan["kind"] == "withdraw":
        return requested is None and "placement" not in plan
    return requested in ("auto", "local", "worker") and plan["placement"] == (
        "local" if requested == "auto" else requested
    )


def _matches(dag, plan, binding):
    if binding["requested"] != dag.get("placement") or not _placement(plan, binding["requested"]):
        return False
    if dag["kind"] == "withdraw":
        return dag == plan
    if any(dag[k] != plan[k] for k in dag.keys() - {"strategy", "source", "placement", "backfill"}):
        return False
    if "backfill" in dag and references.fingerprint(dag["backfill"]) != plan["backfill"]:
        return False
    if not same_plan(dag["strategy"], plan["strategy"]):
        return False
    expected = [item.binding() for item in used(plan["strategy"])]
    if encode(plan.get("operations", [])) != encode(expected):
        return False
    data = dag["source"]
    if isinstance(data, dict):
        return binding["data"] is None and references.fingerprint(data) == plan["input"]
    if data is None:
        return binding["default"] is True
    return data in (binding["data"], binding["data"].partition("@")[0])


def _check(inspection: dict, project: str, dag: dict) -> bytes:
    try:
        plan = inspection["plan"]
        binding = inspection["binding"]
        scope = references.digest(inspection["scope"])
        references.digest(inspection["confirmation"])
        references.digest(inspection["graph"])
        if (
            inspection["project"] == project
            and inspection["world"] == "paper"
            and inspection["action"] == plan["kind"] == dag["kind"]
            and inspection["identity"] == references.identity(scope, plan, binding)
            and _matches(dag, plan, binding)
            and inspection["graph"] == references.fingerprint(plan.get("strategy", plan))
            and inspection["trade"] is False
            and type(inspection["read_version"]) is int
            and inspection["read_version"] > 0
        ):
            return encode(inspection)
    except (Failure, TypeError, AttributeError, KeyError):
        pass
    raise _invalid()


@dataclass(frozen=True, slots=True)
class World:
    _session: Session = field(repr=False)

    def register(self, operation: Operation) -> dict:
        if not isinstance(operation, Operation):
            raise Failure("type_mismatch", stage="operation")
        reply = self._session._call(
            dict(op="register_operation", world="paper", package=operation.package())
        )
        if encode(reply) != encode(operation.spec.binding()):
            raise _invalid()
        return reply

    def registry(self) -> Registry:
        reply = self._session._call(dict(op="operations", world="paper"))
        try:
            specs = tuple(Spec.read(row["semantic"]) for row in reply["operations"])
            if encode(reply) == encode({"operations": [item.binding() for item in specs]}):
                return Registry(specs)
        except (KeyError, TypeError, Failure):
            pass
        raise _invalid()

    def request(self, strategy, *, request_id: str | None = None, **options) -> Request:
        return self._request(draft(strategy, **options), request_id)

    def _request(self, dag: dict, request_id: str | None):
        if dag["kind"] == "campaign" and not self._session._has_campaign:
            raise Failure("unsupported_capability", stage="campaign")
        automatic = request_id is None
        key = secrets.token_hex(16) if automatic else identifier(request_id)
        return Request(self, encode(dag), key, automatic)

    def explain(self, strategy, **options) -> Plan:
        return self.request(strategy, **options).explain()

    def submit(self, strategy, **options) -> Run:
        return self.request(strategy, **options).submit()

    def lookup(self, request_id: str) -> Run:
        response = self._session._call(dict(op="lookup", request_id=identifier(request_id)))
        run = _run(self, response)
        scope = (
            references.digest(response["reference_scope"])
            if "reference_scope" in response
            else self._reference_scope()
        )
        references.verify(
            self._session._references, self._session.project, scope, response["receipt"]
        )
        return run

    def reopen(self, reference: RunReference | str) -> Run:
        """Read just the original accepted run. Does not submit or resume it."""
        key = reference if isinstance(reference, RunReference) else RunReference.parse(reference)
        run = _run(self, self._session.lookup(run=key.run))
        if run.reference() != key:
            raise Failure("recovery_required", stage="reference")
        return run

    def _reference_scope(self) -> str:
        response = self._session._call({"op": "references", "world": "paper"})
        return references.digest(response.get("scope"))

    def requests(self) -> tuple[str, ...]:
        return references.requests(
            self._session._references, self._session.project, self._reference_scope()
        )


@dataclass(frozen=True, slots=True)
class Request:
    _world: World
    _dag: bytes = field(repr=False)
    request_id: str
    _automatic: bool

    def explain(self) -> Plan:
        session = self._world._session
        dag = decode(self._dag)
        inspection = session._call(
            dict(op="explain", world="paper", request_id=self.request_id, dag=dag)
        )
        return Plan(self, _check(inspection, session.project, dag))

    def submit(self) -> Run:
        return self.explain().submit()


@dataclass(frozen=True, slots=True)
class Plan:
    request: Request
    _inspection: bytes = field(repr=False)

    @property
    def details(self) -> dict:
        return decode(self._inspection)

    def submit(self) -> Run:
        request = self.request
        session = request._world._session
        dag = decode(request._dag)
        plan = self.details
        references.keep(
            session._references,
            session.project,
            plan,
            request.request_id,
            dag,
            automatic=request._automatic,
        )
        response = session._call(
            dict(
                op="submit",
                world="paper",
                dag=dag,
                request_id=request.request_id,
                confirmation=plan["confirmation"],
            )
        )
        return _run(request._world, response, expected=plan)


@dataclass(frozen=True, slots=True, init=False)
class _Accepted:
    """Store the address and canonical receipt together, once per accepted submission."""

    request_id: str
    run: str
    wire: bytes = field(repr=False)

    def __init__(self, current: dict, prepared: dict | None):
        # Session validated both IDs. An inspected plan also has a verified graph.
        if prepared is None:
            plan = current["plan"]
            if not _placement(plan, current["binding"]["requested"]):
                raise _invalid()
            if current["graph"] != references.fingerprint(plan.get("strategy", plan)):
                raise _invalid()
        elif any(encode(current[k]) != encode(prepared[k]) for k in ("graph", "plan", "binding")):
            raise _invalid()
        object.__setattr__(self, "run", current["run"])
        object.__setattr__(self, "request_id", current["request_id"])
        object.__setattr__(self, "wire", receipt_bytes(current))


def _run(world: World, response: dict, *, expected: _Accepted | dict | None = None) -> Run:
    try:
        return _observed(world, response, expected)
    except (KeyError, IndexError, TypeError, AttributeError, ValueError):
        raise _invalid() from None


def _observed(world: World, response: dict, expected: _Accepted | dict | None) -> Run:
    current = response["receipt"]
    if current["world"] != "paper" or "binding" not in current:
        raise Failure("wrong_scope", stage="world")
    status = response["progress"]
    report = response.get("summary")
    if not isinstance(report, dict):
        raise _invalid()
    if isinstance(expected, _Accepted):
        if receipt_bytes(current) != expected.wire:
            raise _invalid()
        accepted = expected
    else:
        accepted = _Accepted(current, expected)
    if (
        current["action"] != current["plan"]["kind"]
        or report.get("world") != current["world"]
        or report.get("run") != current["run"]
        or report.get("request_id") != current["request_id"]
        or report.get("action") != current["action"]
        or report.get("data") != current["binding"]["data"]
        or report["requested"] != current["binding"]["requested"]
        or report["placement"] != current["plan"].get("placement")
        or report.get("state") != status["state"]
        or report.get("stage") != status["stage"]
        or report.get("complete") is not status["complete"]
        or report.get("live") is not False
        or "measured_pnl" not in report
        or report["measured_pnl"] is not None
        or not run_progress.evidence_matches(current["action"], status, report)
        or not first_result.consistent(report, status)
        or not recording_summary.consistent(status, report)
    ):
        raise _invalid()
    return Run(world, accepted, encode(report), status)


@dataclass(frozen=True, slots=True)
class Run:
    _world: World
    _accepted: _Accepted
    _summary: bytes = field(repr=False)
    _progress: dict = field(repr=False, compare=False)

    @property
    def run(self) -> str:
        return self._accepted.run

    @property
    def request_id(self) -> str:
        return self._accepted.request_id

    @property
    def receipt(self):
        return decode(self._accepted.wire)

    def reference(self) -> RunReference:
        """Produce an offline reference that can cross SDK and session boundaries."""
        return RunReference._from_bytes(self.run, self._accepted.wire)

    def summary(self) -> dict:
        """The immutable observation returned with this handle. Use wait for a fresh one."""
        return decode(self._summary)

    def _refresh(self, operation: Literal["lookup", "trace", "resume"] = "lookup") -> Run:
        try:
            response = self._world._session._call(dict(op=operation, run=self.run))
        except Failure as error:
            if operation != "resume" or error.code != "outcome_unknown":
                raise
            raise Failure(
                error.code, stage=error.stage, context={"request_id": self.request_id}
            ) from None
        return _run(self._world, response, expected=self._accepted)

    def status(self) -> dict:
        return self._refresh().summary()

    def result(self) -> dict:
        return self._refresh()._progress

    def trace(self) -> dict:
        return self._refresh("trace")._progress

    def compare(self, other: Run) -> dict:
        """Locate the first observed differences on the common recording prefix."""
        session = self._world._session
        if not isinstance(other, Run) or other._world._session is not session:
            raise Failure("wrong_scope", stage="compare")
        left, right = self.receipt, other.receipt
        body = comparison_reply.request(left, right)
        if not session._has_comparison:
            raise Failure("unsupported_capability", stage="compare", context={"port": COMPARISON})
        return comparison_reply.check(session._call(body), left, right)

    def _sample(self, wait: Wait) -> Run:
        # This check runs after worker dispatch. An expired queued task sends no read.
        response = self._world._session._call(
            dict(op="lookup", run=self.run), read_limit=wait.remaining(time.monotonic_ns())
        )
        return _run(self._world, response, expected=self._accepted)

    def _read_before(self, wait: Wait) -> Future[Run]:
        # The socket timeout limits inactivity. Bound the caller separately when
        # a streaming reply, DNS or response checks outlive its budget.
        wait.remaining(time.monotonic_ns())
        session = self._world._session
        try:
            return session._observations.submit(copy_context().run, self._sample, wait)
        except RuntimeError:
            if session._closed:
                raise Failure("session_closed", stage="session") from None
            raise

    def wait(self, *, timeout: float = 10, stage: str | None = None) -> Run:
        """Wait for a fresh observation. Zero performs one read without polling."""
        wait = Wait(self.request_id, self.run, timeout, stage, time.monotonic_ns())
        if wait.deadline_ns is None:
            observed = self._refresh()
            wait.delay(observed._progress, time.monotonic_ns())
            return observed
        while True:
            reading = self._read_before(wait)
            left = wait.remaining(time.monotonic_ns())
            try:
                observed = reading.result(timeout=min(left, TIMEOUT_MAX))
            except TimeoutError:
                reading.cancel()
                raise wait.expired() from None
            except Failure:
                wait.remaining(time.monotonic_ns())
                raise
            delay = wait.delay(observed._progress, time.monotonic_ns())
            if delay is None:
                return observed
            time.sleep(delay)

    def resume(self) -> Run:
        return self._refresh("resume")

    def withdraw(self, *, request_id: str | None = None) -> Run:
        if self.receipt["action"] != "simulate":
            raise Failure("wrong_scope", stage="withdraw")
        return self._world._request({"kind": "withdraw", "target": self.run}, request_id).submit()


@dataclass(frozen=True, slots=True)
class AsyncWorld:
    _world: World

    def request(self, strategy, **options) -> AsyncRequest:
        return AsyncRequest(self._world.request(strategy, **options))

    async def explain(self, strategy, **options) -> AsyncPlan:
        return await self.request(strategy, **options).explain()

    async def submit(self, strategy, **options) -> AsyncRun:
        return await self.request(strategy, **options).submit()

    async def register(self, operation: Operation) -> dict:
        return await asyncio.to_thread(self._world.register, operation)

    async def registry(self) -> Registry:
        return await asyncio.to_thread(self._world.registry)

    async def requests(self):
        return await asyncio.to_thread(self._world.requests)

    async def reopen(self, reference: RunReference | str) -> AsyncRun:
        return AsyncRun(await asyncio.to_thread(self._world.reopen, reference))

    async def lookup(self, request_id: str) -> AsyncRun:
        return AsyncRun(await asyncio.to_thread(self._world.lookup, request_id))


@dataclass(frozen=True, slots=True)
class AsyncRequest:
    _request: Request

    @property
    def request_id(self):
        return self._request.request_id

    async def explain(self) -> AsyncPlan:
        return AsyncPlan(await asyncio.to_thread(self._request.explain))

    async def submit(self) -> AsyncRun:
        return await (await self.explain()).submit()


@dataclass(frozen=True, slots=True)
class AsyncPlan:
    _plan: Plan

    @property
    def details(self):
        return self._plan.details

    async def submit(self) -> AsyncRun:
        return AsyncRun(await asyncio.to_thread(self._plan.submit))


@dataclass(frozen=True, slots=True)
class AsyncRun:
    _run: Run

    @property
    def request_id(self):
        return self._run.request_id

    @property
    def run(self):
        return self._run.run

    @property
    def receipt(self):
        return self._run.receipt

    def reference(self) -> RunReference:
        return self._run.reference()

    def summary(self):
        return self._run.summary()

    async def status(self):
        return await asyncio.to_thread(self._run.status)

    async def result(self):
        return await asyncio.to_thread(self._run.result)

    async def trace(self):
        return await asyncio.to_thread(self._run.trace)

    async def compare(self, other: AsyncRun) -> dict:
        if not isinstance(other, AsyncRun):
            raise Failure("wrong_scope", stage="compare")
        return await asyncio.to_thread(self._run.compare, other._run)

    async def wait(self, *, timeout: float = 10, stage: str | None = None) -> AsyncRun:
        """Cancel only the wait. Zero performs one fresh read under the transport limit."""
        wait = Wait(self.request_id, self.run, timeout, stage, time.monotonic_ns())
        try:
            async with asyncio.timeout(wait.remaining(time.monotonic_ns())):
                while True:
                    observed = await asyncio.wrap_future(self._run._read_before(wait))
                    delay = wait.delay(observed._progress, time.monotonic_ns())
                    if delay is None:
                        return AsyncRun(observed)
                    await asyncio.sleep(delay)
        except TimeoutError:
            raise wait.expired() from None
        except Failure:
            wait.remaining(time.monotonic_ns())
            raise

    async def resume(self):
        return AsyncRun(await asyncio.to_thread(self._run.resume))

    async def withdraw(self, *, request_id=None):
        return AsyncRun(await asyncio.to_thread(self._run.withdraw, request_id=request_id))
