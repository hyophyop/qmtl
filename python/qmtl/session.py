"""Isolated research sessions. Only a local session owns a child lifetime."""

from __future__ import annotations

import asyncio
from concurrent.futures import ThreadPoolExecutor
from contextlib import suppress
from contextvars import copy_context
from functools import partial
import math
import os
from importlib.util import find_spec
from dataclasses import dataclass, replace
from pathlib import Path
from selectors import DefaultSelector, EVENT_READ
import subprocess
import sys
import time
from typing import TypeVar
import weakref

from qmtl_runtime import market_plan
from qmtl_runtime.config import COMPARISON, MODES, validate_peer
from qmtl_runtime.requirements import FEATURES as STRATEGY_FEATURES
from qmtl_runtime.startup import Observation, Startup
from qmtl_runtime.tls import client_context
from qmtl_runtime.transport import Address, Channel, Failure, LIMIT, decode, fields, identifier

from .graph import DataDag, ObserveThree, PublishDemo
from .world import AsyncWorld, World
from .strategy import Trial
from . import forecast, market_response, order_preview, run_progress, strategy_features
from .campaign import Campaign, response_matches


@dataclass(frozen=True, slots=True, repr=False)
class Target:
    channel: Channel
    mode: str
    requires: tuple[str, ...] = ("d1@1",)

    @classmethod
    def parse(cls, raw: dict, *, required: str) -> Target:
        fields(raw, {"mode", "gateway", "token", "project"}, {"ca_pem", "requires"})
        if raw["mode"] != required:
            raise Failure("configuration_mismatch", stage="profile")
        address = Address.parse(raw["gateway"])
        if "ca_pem" in raw and address.scheme != "https":
            raise Failure("invalid_configuration", stage="tls")
        required_features = raw.get("requires", [])
        if not isinstance(required_features, list) or not all(
            isinstance(v, str) and v for v in required_features
        ):
            raise Failure("invalid_configuration", stage="features")
        trust = client_context(raw["ca_pem"]) if "ca_pem" in raw else None
        return cls(
            Channel(address, raw["token"], raw["project"], trust=trust),
            required,
            ("d1@1", *required_features),
        )


def _close_owner(owner: subprocess.Popen):
    try:
        with suppress(BrokenPipeError):
            owner.stdin.close()
        try:
            owner.wait(timeout=50)
        except subprocess.TimeoutExpired:
            owner.terminate()
            owner.wait(timeout=50)
    finally:
        owner.stdout.close()


def _release_abandoned(owner: subprocess.Popen) -> None:
    # A local session can become unreachable on a running event loop. Closing
    # this private pipe and waiting for the child must not stall other sessions.
    try:
        loop = asyncio.get_running_loop()
        loop.run_in_executor(None, _close_owner, owner)
    except RuntimeError:  # No loop, or its executor has already shut down.
        _close_owner(owner)


def _owner_profile(line: bytes) -> dict:
    try:
        reply = decode(line)
        if reply.get("ok") is True and isinstance(reply.get("value"), dict):
            return reply["value"]
        if reply.get("ok") is False:
            error = identifier(reply["error"])
            stage = identifier(reply["stage"])
        else:
            raise Failure("invalid_response")
    except (KeyError, AttributeError, Failure) as exc:
        raise Failure("invalid_response", stage="launcher") from exc
    raise Failure(error, stage=stage)


def _owner_response(stream) -> dict:
    startup = Startup.started("launcher", time.monotonic_ns())
    line = bytearray()
    with DefaultSelector() as selector:
        selector.register(stream, EVENT_READ)
        while len(line) <= LIMIT:
            timeout = startup.remaining(time.monotonic_ns(), Observation.WAITING)
            if not selector.select(timeout):
                continue
            chunk = os.read(stream.fileno(), min(8192, LIMIT + 1 - len(line)))
            if not chunk:
                raise Failure("startup_failed", stage="launcher")
            line.extend(chunk)
            if b"\n" in chunk:
                startup.remaining(time.monotonic_ns(), Observation.READY)
                if not line.endswith(b"\n") or len(line) > LIMIT:
                    break
                return _owner_profile(bytes(line))
    raise Failure("invalid_response", stage="launcher")


def _open_local(root: Path, feed: str, control: Path | None) -> tuple[Target, subprocess.Popen]:
    if find_spec("qmtl_runtime.owner") is None:
        raise Failure("runtime_required", stage="launcher")
    if feed not in ("guided", "continuous"):
        raise Failure("invalid_configuration", stage="feed")
    try:
        owner = subprocess.Popen(
            [
                sys.executable,
                "-m",
                "qmtl_runtime.owner",
                "local",
                "--project",
                str(root.resolve()),
                "--feed",
                feed,
                *(["--control", str(control)] if control else []),
            ],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            start_new_session=True,
        )
    except OSError as exc:
        raise Failure("startup_failed", stage="launcher") from exc
    try:
        profile = _owner_response(owner.stdout)
        return Target.parse(profile, required=MODES[0]), owner
    except BaseException:
        _close_owner(owner)
        raise


def _key(request_id: str | None, run: str | None) -> dict:
    if (request_id is None) == (run is None):
        raise Failure("invalid_input", stage="lookup")
    return {"run": identifier(run)} if run is not None else {"request_id": identifier(request_id)}


def _validated_run(value: dict, request: dict, project: str) -> dict:
    """Reject an unrelated receipt or an inconsistent authorization before exposing progress."""
    try:
        receipt, grant, progress = value["receipt"], value["grant"], value["progress"]
        key = "request_id" if "request_id" in request else "run"
        action = receipt["action"]
        study = action in ("fit", "forecast", "grade")
        market = action == "receive"
        if (request["op"] == "unsubscribe" or "page" in request) and not market:
            raise Failure("invalid_response", stage="gateway")
        if market:
            identifier(receipt["artifact"])
            if not market_response.matches(receipt, progress, request, grant):
                raise Failure("invalid_response", stage="gateway")
        paper = action in ("evaluate", "simulate", "withdraw", "campaign")
        world, domain = ("paper", "recording") if paper else ("research", "research_data")
        if request["op"] == "submit":
            proposed = request["dag"]
            if market != (proposed.get("kind") == "receive"):
                raise Failure("invalid_response", stage="gateway")
            if (study or proposed.get("kind") in ("fit", "forecast", "grade")) and (
                proposed.get("kind") != action or receipt["plan"]["input"] != forecast.digest(proposed)
            ):
                raise Failure("invalid_response", stage="gateway")
        if study and (
            not forecast.matches(receipt, progress)
            or (request["op"] == "trace" and progress["complete"] and "trace" not in progress)
        ):
            raise Failure("invalid_response", stage="gateway")
        state, done = identifier(progress["state"]), progress["complete"]
        if paper:
            identifier(receipt["artifact"])
            valid_status = (
                progress["trading"] is False
                and (request["op"] != "submit" or action == request["dag"]["kind"])
                and run_progress.consistent(action, progress)
                and run_progress.rows_match(receipt, progress)
                and (action != "campaign" or response_matches(progress, receipt))
            )
        else:
            valid_status = type(done) is bool and (
                state in ("complete", "history_ready") if done else state != "complete"
            )
        identifier(receipt["request_id"])
        identifier(receipt["run"])
        valid = (
            receipt["project"] == project
            and receipt["accepted"] is True
            and receipt[key] == request[key]
            and receipt["world"] == request.get("world", world) == grant["world"] == world
            and (paper or study or market or action in ("publish", "analyze"))
            and grant["action"] == ("lookup" if request["op"] in ("lookup", "trace") else action)
            and grant["domain"] == domain
            and grant["trade"] is False
            and grant["read"] is True
            and type(grant["version"]) is int
            and grant["version"] >= 1
            and valid_status
        )
    except (TypeError, KeyError, AttributeError, Failure):
        valid = False
    if not valid:
        raise Failure("invalid_response", stage="gateway")
    return value


class Session:
    def __init__(self, target: Target, owner: subprocess.Popen | None, references: Path | None = None):
        self._target = target
        self._closed = False
        peer = validate_peer(target.channel, "gateway", target.mode)
        supported = peer.get("features")
        if not isinstance(supported, list) or not all(f in supported for f in target.requires):
            raise Failure("unsupported_capability", stage="gateway")
        self._references = references
        self._missing = frozenset(f for f in STRATEGY_FEATURES if f not in supported)
        self._has_authoring = "authoring@1" in supported
        self._has_comparison = COMPARISON in supported
        self._has_preview = "order-preview@1" in supported
        self._has_forecast = "forecast@1" in supported
        self._has_market = "market-receive@1" in supported
        self._has_campaign = "campaign@1" in supported
        self._has_paper = all(f in supported for f in ("strategy@2", "recording@1"))
        # Threads start on demand and are never shared across sessions.
        self._observations = ThreadPoolExecutor(thread_name_prefix="qmtl-observe")
        # Register only after validation. On failure the local factory retains ownership.
        self._owner = owner
        self._release = weakref.finalize(self, _release_abandoned, owner) if owner is not None else None

    @classmethod
    def local(
        cls, project: str | Path, *, feed: str = "guided", control: Path | None = None
    ) -> Session:
        target, owner = _open_local(Path(project), feed, control)
        try:
            return cls(target, owner, Path(project).resolve())
        except BaseException:
            _close_owner(owner)
            raise

    @classmethod
    def connect(cls, profile: str | Path) -> Session:
        path = Path(profile)
        try:
            if (
                path.is_symlink()
                or not path.is_file()
                or path.stat().st_size > LIMIT
                or path.stat().st_mode & 0o077
            ):
                raise Failure("invalid_configuration", stage="private_file")
            raw = decode(path.read_bytes())
        except OSError:
            raise Failure("invalid_configuration", stage="profile") from None
        return cls(Target.parse(raw, required=MODES[1]), None, path.parent.resolve())

    def world(self, name: str) -> World:
        if identifier(name) != "paper":
            raise Failure("unknown_world", stage="world")
        if not self._has_paper or not self._has_authoring or self._references is None:
            raise Failure("unsupported_capability", stage="authoring")
        return World(self)

    @property
    def mode(self) -> str:
        return self._target.mode

    @property
    def project(self) -> str:
        return self._target.channel.project

    def _call(self, body: dict, *, read_limit: float | None = None) -> dict:
        if self._closed:
            raise Failure("session_closed", stage="session")
        if self._missing and (refusal := strategy_features.unsupported(self._missing, body)):
            raise Failure("unsupported_capability", stage=refusal.stage, context=refusal.context)
        try:
            channel = self._target.channel
            if read_limit is not None and read_limit < channel.timeout:
                channel = replace(channel, timeout=read_limit)
            response = channel.call(body)
            if body["op"] in ("submit", "resume", "lookup", "trace", "unsubscribe"):
                return _validated_run(response, body, self.project)
            return response
        except Failure as error:
            if error.code == "connection_failed" and body["op"] in ("submit", "resume", "unsubscribe"):
                raise Failure("outcome_unknown", stage="gateway", context=_request_ref(body)) from None
            raise

    def preview_orders(self, snapshot: dict, intent: dict, *, previous: str | None = None) -> dict:
        """Preview a supplied snapshot without accepting, reserving or issuing orders."""
        if not self._has_preview:
            raise Failure("unsupported_capability", stage="preview_orders")
        body = {"op": "preview_orders", "snapshot": snapshot, "intent": intent}
        if previous is not None:
            body["previous"] = previous
        reply = self._call(body)
        if not order_preview.matches(reply, snapshot, intent, previous):
            raise Failure("invalid_response", stage="preview_orders")
        return reply

    def ready(self) -> dict:
        return self._call({"op": "ready"})

    def submit(self, dag: DataDag, *, request_id: str, world: str = "research") -> dict:
        if not isinstance(dag, (PublishDemo, ObserveThree)):
            raise Failure("invalid_input", stage="graph")
        return self.submit_wire(dag.wire(), request_id=request_id, world=world)

    def study(self, study: forecast.Study, *, request_id: str) -> dict:
        if not isinstance(study, forecast.Study):
            raise Failure("invalid_input", stage="forecast")
        return self.submit_wire(study.wire(), request_id=request_id, world="research")

    def run_strategy(self, trial: Trial, *, request_id: str) -> dict:
        if not isinstance(trial, Trial):
            raise Failure("invalid_input", stage="strategy")
        return self.submit_wire(trial.wire(), request_id=request_id, world="paper")

    def register_market(self, market: market_plan.Market, *, request_id: str) -> dict:
        """Record a public-data plan. Use resume to open the requested streams."""
        if not isinstance(market, market_plan.Market):
            raise Failure("invalid_input", stage="market")
        return self.submit_wire(market.wire(), request_id=request_id)

    def unsubscribe(self, request_id: str | None = None, *, run: str | None = None) -> dict:
        return self._call({"op": "unsubscribe", **_key(request_id, run)})

    def submit_campaign(self, campaign: Campaign, *, request_id: str) -> dict:
        if not isinstance(campaign, Campaign):
            raise Failure("invalid_input", stage="campaign")
        return self.submit_wire(campaign.wire(), request_id=request_id, world="paper")

    def withdraw(self, run: str, *, request_id: str) -> dict:
        return self.submit_wire(
            {"kind": "withdraw", "target": identifier(run)}, request_id=request_id, world="paper"
        )

    def submit_wire(self, dag: dict, *, request_id: str, world: str = "research") -> dict:
        if (
            isinstance(dag, dict)
            and dag.get("kind") in ("fit", "forecast", "grade")
            and not self._has_forecast
        ):
            raise Failure("unsupported_capability", stage="forecast")
        if isinstance(dag, dict) and dag.get("kind") == "receive" and not self._has_market:
            raise Failure("unsupported_capability", stage="market")
        if isinstance(dag, dict) and dag.get("kind") == "campaign" and not self._has_campaign:
            raise Failure("unsupported_capability", stage="campaign")
        if world == "paper" and not self._has_paper:
            raise Failure("unsupported_capability", stage="strategy")
        return self._call(
            {
                "op": "submit",
                "dag": dag,
                "request_id": identifier(request_id),
                "world": identifier(world),
            }
        )

    def lookup(self, request_id: str | None = None, *, run: str | None = None) -> dict:
        return self._call({"op": "lookup", **_key(request_id, run)})

    def trace(self, request_id: str | None = None, *, run: str | None = None) -> dict:
        return self._call({"op": "trace", **_key(request_id, run)})

    def market_history(
        self, request_id: str | None = None, *, symbol: str, run: str | None = None,
        limit: int = 64, cursor: dict | None = None,
    ) -> dict:
        """Read one symbol up to the first page's durable cut. Continue with page["next"]."""
        if not self._has_market:
            raise Failure("unsupported_capability", stage="market")
        page = market_plan.HistoryQuery.parse(dict(symbol=symbol, limit=limit, cursor=cursor))
        return self._call({"op": "trace", **_key(request_id, run), "page": page.wire()})

    def resume(self, request_id: str | None = None, *, run: str | None = None) -> dict:
        return self._call({"op": "resume", **_key(request_id, run)})

    def wait(self, request_id: str, *, timeout: float = 10) -> dict:
        if (
            type(timeout) not in (float, int)
            or timeout < 0
            or timeout > 2**53
            or not math.isfinite(timeout)
        ):
            raise Failure("invalid_input", stage="timeout")
        deadline = time.monotonic() + timeout
        while True:
            result = self.lookup(request_id)
            report = result["progress"]
            if report["complete"] or report["state"] not in {
                "following",
                "history_ready",
                "waiting_history",
                "waiting_input",
            }:
                return result
            if time.monotonic() >= deadline:
                return result
            time.sleep(0.025)

    def close(self):
        if not self._closed:
            self._closed = True
            self._observations.shutdown(wait=False)
            if self._release is not None and self._release.detach() is not None:
                _close_owner(self._owner)

    def __enter__(self):
        if self._closed:
            raise Failure("session_closed", stage="session")
        return self

    def __exit__(self, *exc):
        self.close()


def _request_ref(body: dict) -> dict:
    return {k: body[k] for k in ("run", "request_id") if k in body}


_T = TypeVar("_T")


def _in_executor(operation, *args, **kwargs):
    # A raw executor future is not a separately cancellable asyncio task.
    return asyncio.get_running_loop().run_in_executor(
        None, copy_context().run, partial(operation, *args, **kwargs)
    )


async def _settle(pending: asyncio.Future[_T]) -> _T:
    """Drain an owned effect even if cancellation is requested again."""
    while not pending.done():
        try:
            return await asyncio.shield(pending)
        except asyncio.CancelledError:
            continue
    return pending.result()


class AsyncSession:
    """No process-global event loop. Cancellation of startup releases its owner."""

    def __init__(self, session: Session):
        self.session = session
        self._closing: asyncio.Future[None] | None = None

    @classmethod
    async def local(
        cls, project: str | Path, *, feed: str = "guided", control: Path | None = None
    ) -> AsyncSession:
        pending = _in_executor(Session.local, project, feed=feed, control=control)
        try:
            return cls(await asyncio.shield(pending))
        except asyncio.CancelledError:
            try:
                started = await _settle(pending)
            except (Failure, OSError):
                pass
            else:
                await _settle(_in_executor(started.close))
            raise

    @classmethod
    async def connect(cls, profile: str | Path) -> AsyncSession:
        return cls(await asyncio.to_thread(Session.connect, profile))

    def world(self, name: str) -> AsyncWorld:
        return AsyncWorld(self.session.world(name))

    async def submit(self, dag: DataDag, *, request_id: str, world: str = "research") -> dict:
        return await asyncio.to_thread(self.session.submit, dag, request_id=request_id, world=world)

    async def study(self, study: forecast.Study, *, request_id: str) -> dict:
        return await asyncio.to_thread(self.session.study, study, request_id=request_id)

    async def run_strategy(self, trial: Trial, *, request_id: str) -> dict:
        return await asyncio.to_thread(self.session.run_strategy, trial, request_id=request_id)

    async def register_market(self, market: market_plan.Market, *, request_id: str) -> dict:
        return await asyncio.to_thread(self.session.register_market, market, request_id=request_id)

    async def unsubscribe(self, request_id=None, *, run=None) -> dict:
        return await asyncio.to_thread(self.session.unsubscribe, request_id, run=run)

    async def submit_campaign(self, campaign: Campaign, *, request_id: str) -> dict:
        return await asyncio.to_thread(self.session.submit_campaign, campaign, request_id=request_id)

    async def withdraw(self, run: str, *, request_id: str) -> dict:
        return await asyncio.to_thread(self.session.withdraw, run, request_id=request_id)

    async def lookup(self, request_id=None, *, run=None) -> dict:
        return await asyncio.to_thread(self.session.lookup, request_id, run=run)

    async def trace(self, request_id=None, *, run=None) -> dict:
        return await asyncio.to_thread(self.session.trace, request_id, run=run)

    async def market_history(self, request_id=None, *, symbol, run=None, limit=64, cursor=None) -> dict:
        return await asyncio.to_thread(self.session.market_history, request_id, symbol=symbol,
                                       run=run, limit=limit, cursor=cursor)

    async def resume(self, request_id=None, *, run=None) -> dict:
        return await asyncio.to_thread(self.session.resume, request_id, run=run)

    async def preview_orders(self, snapshot: dict, intent: dict, *, previous: str | None = None) -> dict:
        return await asyncio.to_thread(self.session.preview_orders, snapshot, intent, previous=previous)

    async def ready(self) -> dict:
        return await asyncio.to_thread(self.session.ready)

    async def wait(self, request_id, *, timeout=10) -> dict:
        return await asyncio.to_thread(self.session.wait, request_id, timeout=timeout)

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        await self.close()

    async def close(self):
        if self._closing is None:
            self._closing = _in_executor(self.session.close)
        try:
            await asyncio.shield(self._closing)
        except asyncio.CancelledError:
            await _settle(self._closing)
            raise
