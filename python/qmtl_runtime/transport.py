"""Bounded JSON messages. Wire failures never include input text or credentials."""

from __future__ import annotations

import http.client
import json
import math
import re
import secrets
import ssl
from contextlib import closing
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlsplit

LIMIT = 2 * 1024 * 1024
IDENTIFIER = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,79}")
REMEDIES = {
    "missing_data": "Register a readable recording or supply a pinned input.",
    "ambiguous_data": "Choose one readable name and revision.",
    "conflicting_options": "Specify one data source, action and placement.",
    "request_id_required": "Keep an explicit request ID and restore the private reference directory.",
    "symbolic_condition": "Use & for strict conjunction or choose(condition, yes, no) for selection.",
    "reference_unavailable": "Restore the private request directory before submitting.",
    "timeout": "Look up the same run. Waiting did not stop execution.",
    "capacity_exceeded": "Check planned groups and available connection slots before resuming.",
    "unsupported_channel": "Use the Binance Spot public bookTicker source.",
    "unsupported_observation": "Choose latest snapshots. Update IDs alone cannot prove every change.",
    "source_conflict_market": "Quarantine the conflicting source identity and reconcile its history.",
    "model_not_allowed": "Use the completed fit reference issued to this reader.",
    "prediction_not_allowed": "Use the completed forecast reference issued to this reader.",
    "source_conflict": "Keep the original observations. Submit corrections under a new series version.",
    "accepted": "Resume the original request to commit the research result.",
    "future_model": "Choose a model completed by the observation cut.",
    "future_label": "Wait until the last target quote has been applied.",
    "future_input": "Choose only data and holdings available by this cut.",
    "expired_prediction": "Apply the origin and make the decision before the target event.",
    "noncausal_input": "Remove all delayed outcomes from the observation expression.",
    "wrong_target": "Supply the next quote at the forecast target time.",
    "no_estimate": "Fit a new model with an observed example for this feature.",
    "invalid_history": "Use two to 256 consecutive quotes on the 50 ms grid.",
    "invalid_feature": "Check the operands, versions and eight-level feature limit.",
    "invalid_policy": "Check the basis point thresholds and nonnegative size limits.",
    "invalid_expiry": "Set a limit expiry after the decision.",
    "invalid_price": "Use a positive limit price in ticks.",
    "stale_plan": "Preview again with the latest observation and permissions.",
    "duplicate_slot": "Use each managed slot once.",
    "duplicate_order": "Provide one outstanding remainder per order ID.",
    "unsupported_order": "Select a limit order for this proposal.",
    "invalid_reference": "Use the run ID and digest of a completed research request.",
    "missing_history": "Supply observed final bars for the missing close times and submit a new campaign.",
    "missing_approval": "Review the original evidence and authorize the account bound to that run.",
    "evaluation_failed": "Review the first failed or unavailable decision and the minimum observation count.",
    "self_approval": "Use a separate authorized reviewer.",
    "insufficient_capacity": "Reconcile outstanding holds or request a smaller allocation.",
    "outside_approval": "Request a review for the specific account and required exposure.",
    "version_conflict": "Read the current version and inspect intervening decisions before applying a new change.",
    "authority_changed": "Preserve existing obligations. Use a new campaign under the current owner.",
    "recheck_required": "Resume to verify the execution prefix, then have the operator recheck the authority.",
    "replay_only": "This historical cut is excluded from the current world.",
    "slot_in_use": "Select an unused slot. Existing obligations remain charged to the original run.",
    "expired": "Obtain a fresh review. A restart cannot extend an expired permission.",
    "different_lineage": "Compare the run, observation cut, policy and build before continuing.",
    "incompatible_schema": "Check currency, quantity, scale, rounding, scope and allocation rule.",
    "unreconciled": "Preserve open obligations and reconcile against the original statement.",
    "unauthorized": "Check credentials and the target project.",
    "forbidden": "Select an operation authorized for this world.",
    "unqualified": "Verify the requested load and fault scope before activation. Only exploratory replay is available here.",
    "artifact_mismatch": "Open the original build for recovery or start a new reviewed request.",
    "unsupported_state_version": "Use recording schema 1 with a compatible kernel.",
    "recovery_required": "Keep unresolved obligations and compare the recorded prefix with its owner.",
    "withdrawn": "Confirm the withdrawal and remaining obligations. A new trial requires a new request.",
    "mixed_fill": "Reconcile fills against both orders and inventory before planning.",
    "unknown_world": "Select the research or paper world for this project.",
    "permission_changed": "Read access changed. Look up the same ID under the current policy before resuming.",
    "revoked": "Keep recording stopped. Restore authority, report a fresh healthy cut, then obtain new approval.",
    "scope_changed": "Review the changed coordinates. Restore the approved scope or submit a new proposal.",
    "reapproval_required": "Verify the restored scope and obtain fresh approval before activation.",
    "stale_evidence": "Check the latest observation and submit a newer cut with a new request ID.",
    "read_revoked": "Ask the world owner to restore read access, then reconcile.",
    "request_conflict": "Use the original request or a new request ID.",
    "waiting_history": "Restore the missing rows and retry the original request.",
    "waiting_input": "Publish a readable stream matching all required tags.",
    "ambiguous": "Narrow the query tags to one readable stream.",
    "not_found": "Check the project, owner and original request or run ID.",
    "conflict": "Reconcile conflicting source records before continuing.",
    "gap": "Restore the missing source position before continuing.",
    "pending_ack": "Reconcile the committed application with the source before acknowledging it.",
    "invalid_checkpoint": "Reconcile the durable source and consumer records before resuming.",
    "stale_snapshot": "Stop the active owner and take a fresh checkpoint of every authoritative journal.",
    "missing_journal": "Restore the original project identity and complete durable volume before resuming.",
    "ownership_lost": "Reopen the current owner generation.",
    "cancelled": "Startup stopped. Reopen the project to resume its durable records.",
    "invalid_tags": "Use at least one unpadded tag of 1 to 80 characters.",
    "invalid_source_port": "Connect ask or bid from the current quote to each named input.",
    "duplicate_port": "Declare each named input once.",
    "missing_port": "Supply both lhs and rhs on the subtraction.",
    "unsupported_query": "Choose all tags, one matching stream and fixed membership.",
    "invalid_input": "Check the message fields, types and required operation versions.",
    "unsupported_operation": "Select an operation version supported by this build.",
    "storage_unavailable": "Restore the configured QuestDB endpoint and check its schema.",
    "events_unavailable": "Restore the configured event service and its durable log.",
    "kernel_unavailable": "Check the qmtl-kernel build and restart the owning service.",
    "project_busy": "Close the other local owner or open a separate project.",
    "address_in_use": "Use the existing service or free the configured address with its owner before retrying.",
    "startup_exited": "Check this service's startup log and executable before reopening the same project.",
    "startup_timeout": "Check service readiness and host load. Wait for cleanup before reopening the same project.",
    "startup_failed": "Check this service’s bind address, journal and executable. Close only conflicting project-owned processes.",
    "questdb_tools_missing": "Install the pinned QuestDB jar and a supported JDK, then retry.",
    "services_unavailable": "Restore the configured WorldService and DAG Manager and recheck readiness.",
    "unsupported_protocol": "Check the Gateway and client protocol versions.",
    "unsupported_capability": "Check required features and the selected Gateway build.",
    "runtime_required": "Install the research wheel in a separate environment or connect with a profile.",
    "unsupported_ir": "Use a supported graph revision and revalidate the plan.",
    "unsupported_window": "Use a three-quote mean or a 50 ms bid-rise horizon for the selected operator.",
    "connection_failed": "Check the configured address and service readiness, then retry the same ID.",
    "invalid_configuration": "Check explicit endpoints, project and credential settings.",
    "configuration_mismatch": "Use the endpoint configured for this project and deployment.",
    "outcome_unknown": "Look up the original request before retrying the same ID.",
}


class Failure(Exception):
    def __init__(self, code: str, *, stage: str = "request", context: dict | None = None):
        self.code = code
        self.stage = stage
        self.context = context or {}
        self.remedy = REMEDIES.get(code, "Check the reported stage and supported contract, then retry.")
        if (stage, code) == ("policy", "recovery_required"):
            self.remedy = "Restore the world's read decisions and current policy together. Look up the original ID."
        super().__init__(f"{stage} / {code}. {self.remedy}")

    def response(self) -> dict:
        return {
            "ok": False,
            "error": self.code,
            "stage": self.stage,
            "next": self.remedy,
            "context": self.context,
        }


def identifier(value: Any) -> str:
    if not isinstance(value, str) or not IDENTIFIER.fullmatch(value):
        raise Failure("invalid_input")
    return value


def fields(value: Any, required: set[str], optional: set[str] = frozenset()) -> dict:
    if not isinstance(value, dict) or not required <= value.keys() <= required | optional:
        raise Failure("invalid_input")
    return value


def natural(value: Any, *, upper: int = 2**63 - 1) -> int:
    if type(value) is not int or not 0 <= value <= upper:
        raise Failure("invalid_input")
    return value


def _object(pairs: list[tuple[str, Any]]) -> dict:
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("duplicate field")
    return result


def _invalid_number(_: str) -> None:
    raise ValueError("integer data only")


def decode(raw: bytes) -> Any:
    if len(raw) > LIMIT:
        raise Failure("message_limit")
    try:
        return json.loads(
            raw.decode("utf8"),
            object_pairs_hook=_object,
            parse_constant=_invalid_number,
            parse_float=_invalid_number,
        )
    except (ValueError, UnicodeError, RecursionError):
        raise Failure("invalid_input") from None


def encode(value: Any) -> bytes:
    try:
        data = json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()
    except (ValueError, TypeError, RecursionError):
        raise Failure("invalid_input") from None
    if len(data) > LIMIT:
        raise Failure("message_limit")
    return data


@dataclass(frozen=True, slots=True)
class Address:
    scheme: str
    host: str
    port: int

    def __post_init__(self):
        if (
            self.scheme not in ("http", "https")
            or not isinstance(self.host, str)
            or not re.fullmatch(r"[a-zA-Z0-9.-]+", self.host)
            or type(self.port) is not int
            or not 0 < self.port <= 65535
            or (self.scheme == "http" and self.host not in ("127.0.0.1", "localhost"))
        ):
            raise Failure("invalid_configuration", stage="endpoint")

    @classmethod
    def parse(cls, raw: str) -> Address:
        try:
            u = urlsplit(raw)
            if u.path not in ("", "/") or u.query or u.fragment or u.username is not None:
                raise ValueError
            return cls(u.scheme, u.hostname, u.port)
        except (ValueError, TypeError, AttributeError):
            raise Failure("invalid_configuration", stage="endpoint") from None

    def url(self) -> str:
        return f"{self.scheme}://{self.host}:{self.port}"

    def connect(
        self, timeout: float, trust: ssl.SSLContext | None = None
    ) -> http.client.HTTPConnection:
        if self.scheme == "https":
            return http.client.HTTPSConnection(self.host, self.port, timeout=timeout, context=trust)
        return http.client.HTTPConnection(self.host, self.port, timeout=timeout)


@dataclass(frozen=True, slots=True, repr=False)
class Channel:
    address: Address
    token: str
    project: str
    timeout: float = 8.0
    trust: ssl.SSLContext | None = None
    artifact: str | None = None

    def __post_init__(self):
        identifier(self.project)
        if (
            not isinstance(self.token, str)
            or not re.fullmatch(r"[A-Za-z0-9_-]{24,128}", self.token)
            or (
                self.artifact is not None
                and (
                    not isinstance(self.artifact, str)
                    or not re.fullmatch(r"[0-9a-f]{64}", self.artifact)
                )
            )
            or not math.isfinite(self.timeout)
            or self.timeout <= 0
        ):
            raise Failure("invalid_configuration", stage="channel")

    def call(self, body: dict) -> dict:
        with closing(self.address.connect(self.timeout, self.trust)) as connection:
            return self.exchange(connection, body)

    def exchange(self, connection: http.client.HTTPConnection, body: dict) -> dict:
        try:
            connection.request(
                "POST",
                "/v1",
                body=encode(body),
                headers={
                    "Authorization": "Bearer " + self.token,
                    "X-Qmtl-Project": self.project,
                    "Content-Type": "application/json",
                    **({"X-Qmtl-Artifact": self.artifact} if self.artifact else {}),
                },
            )
            with connection.getresponse() as reply:
                raw = reply.read(LIMIT + 1)
                # Bounded HTTPResponse.read can return a prefix at EOF and leave
                # bytes outstanding even when the prefix is valid JSON.
                if len(raw) <= LIMIT and reply.length:
                    raise Failure("connection_failed", stage="transport")
            try:
                response = fields(decode(raw), {"ok"}, {"value", "error", "stage", "next", "context"})
            except Failure as error:
                if error.code != "invalid_input":
                    raise
                raise Failure("invalid_response", stage="transport") from None
            if response["ok"] is False:
                raise Failure(
                    identifier(response["error"]),
                    stage=identifier(response["stage"]),
                    context=response.get("context"),
                )
            if (
                response["ok"] is not True
                or reply.status != 200
                or not isinstance(response["value"], dict)
            ):
                raise Failure("invalid_response")
            return response["value"]
        except (OSError, http.client.HTTPException, KeyError, ValueError):
            raise Failure("connection_failed", stage="transport") from None


def check_token(actual: str, expected: str) -> None:
    if not secrets.compare_digest(actual.encode(), ("Bearer " + expected).encode()):
        raise Failure("unauthorized", stage="authentication")
