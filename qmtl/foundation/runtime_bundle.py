"""Runtime-composition manifest contracts.

This module defines the selection and capability vocabulary consumed by a
future composition root.  It deliberately does not start services, select a
fallback, or redefine deployment profile and execution-domain semantics.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from types import MappingProxyType
from typing import Iterable, Mapping

from qmtl.foundation.config import DeploymentProfile


class RuntimeBundleId(str, Enum):
    """Named delivery bundles planned for the QMTL runtime."""

    LOCAL_LITE = "local-lite"
    SINGLE_HOST_FULL = "single-host-full"
    DISTRIBUTED = "distributed"


class ResourceOwnership(str, Enum):
    """Whether a composition root may close a declared resource."""

    OWNED = "owned"
    BORROWED = "borrowed"


class ActionEffect(str, Enum):
    """The user-visible effect class declared for a supported action."""

    READ = "read"
    WRITE = "write"
    EXTERNAL = "external"


class RuntimeBundleError(ValueError):
    """Base class for manifest and selection failures."""


class BundleSelectionRequiredError(RuntimeBundleError):
    """Raised when a caller asks to validate without selecting a bundle."""


class BundleUnavailableError(RuntimeBundleError):
    """Raised when the exact requested bundle has no executable manifest."""


class BundleProfileMismatchError(RuntimeBundleError):
    """Raised when a manifest does not permit the requested profile."""


class BundleCapabilityUnavailableError(RuntimeBundleError):
    """Raised when a manifest cannot provide a requested capability."""


class BundleActionUnsupportedError(RuntimeBundleError):
    """Raised when an action is unsupported or not declared by a manifest."""


class BundleContainmentError(RuntimeBundleError):
    """Raised when an upper bundle does not preserve lower-bundle actions."""


def _require_text(value: object, *, label: str) -> str:
    if not isinstance(value, str):
        raise RuntimeBundleError(f"{label} must be a non-empty string")
    normalized = value.strip()
    if not normalized:
        raise RuntimeBundleError(f"{label} must be a non-empty string")
    return normalized


def _text_tuple(
    values: Iterable[str], *, label: str, allow_empty: bool = False
) -> tuple[str, ...]:
    if isinstance(values, str):
        raise RuntimeBundleError(f"{label} must be a sequence of strings")
    try:
        normalized = tuple(_require_text(value, label=label) for value in values)
    except TypeError as exc:
        raise RuntimeBundleError(f"{label} must be a sequence of strings") from exc
    if not allow_empty and not normalized:
        raise RuntimeBundleError(f"{label} must not be empty")
    if len(set(normalized)) != len(normalized):
        raise RuntimeBundleError(f"{label} must not contain duplicates")
    return normalized


def _text_set(values: Iterable[str], *, label: str) -> frozenset[str]:
    return frozenset(_text_tuple(values, label=label, allow_empty=True))


def _bundle_id(value: RuntimeBundleId | str) -> RuntimeBundleId:
    if isinstance(value, RuntimeBundleId):
        return value
    if isinstance(value, str):
        try:
            return RuntimeBundleId(value.strip().lower())
        except ValueError as exc:
            allowed = ", ".join(bundle.value for bundle in RuntimeBundleId)
            raise RuntimeBundleError(
                f"runtime bundle must be one of: {allowed}"
            ) from exc
    raise RuntimeBundleError("runtime bundle must be a string")


def _ownership(value: ResourceOwnership | str) -> ResourceOwnership:
    if isinstance(value, ResourceOwnership):
        return value
    if isinstance(value, str):
        try:
            return ResourceOwnership(value.strip().lower())
        except ValueError as exc:
            raise RuntimeBundleError(
                "resource ownership must be one of: owned, borrowed"
            ) from exc
    raise RuntimeBundleError("resource ownership must be a string")


def _profiles(
    values: Iterable[DeploymentProfile | str],
) -> frozenset[DeploymentProfile]:
    if isinstance(values, str):
        raise RuntimeBundleError("allowed_profiles must be a sequence of profiles")
    normalized: set[DeploymentProfile] = set()
    try:
        for value in values:
            if isinstance(value, DeploymentProfile):
                normalized.add(value)
                continue
            if isinstance(value, str):
                try:
                    normalized.add(DeploymentProfile(value.strip().lower()))
                    continue
                except ValueError as exc:
                    raise RuntimeBundleError(
                        "allowed_profiles must contain only dev or prod"
                    ) from exc
            raise RuntimeBundleError("allowed_profiles must contain only dev or prod")
    except TypeError as exc:
        raise RuntimeBundleError("allowed_profiles must be a sequence of profiles") from exc
    if not normalized:
        raise RuntimeBundleError("allowed_profiles must not be empty")
    return frozenset(normalized)


@dataclass(frozen=True, slots=True)
class ServiceBinding:
    """One logical service's transport location in a bundle manifest."""

    service: str
    protocol: str
    endpoint: str

    def __post_init__(self) -> None:
        object.__setattr__(
            self, "service", _require_text(self.service, label="service")
        )
        object.__setattr__(
            self, "protocol", _require_text(self.protocol, label="protocol")
        )
        object.__setattr__(
            self, "endpoint", _require_text(self.endpoint, label="endpoint")
        )


@dataclass(frozen=True, slots=True)
class AdapterCapability:
    """An adapter guarantee owned by one authoritative state boundary."""

    adapter: str
    state_owner: str
    guarantees: frozenset[str]

    def __post_init__(self) -> None:
        object.__setattr__(
            self, "adapter", _require_text(self.adapter, label="adapter")
        )
        object.__setattr__(
            self,
            "state_owner",
            _require_text(self.state_owner, label="state_owner"),
        )
        guarantees = _text_set(self.guarantees, label="adapter guarantees")
        if not guarantees:
            raise RuntimeBundleError("adapter guarantees must not be empty")
        object.__setattr__(self, "guarantees", guarantees)


@dataclass(frozen=True, slots=True)
class ResourceDeclaration:
    """A resource and the lifecycle authority assigned to the bundle root."""

    resource: str
    ownership: ResourceOwnership
    purpose: str

    def __post_init__(self) -> None:
        object.__setattr__(
            self, "resource", _require_text(self.resource, label="resource")
        )
        object.__setattr__(self, "ownership", _ownership(self.ownership))
        object.__setattr__(
            self, "purpose", _require_text(self.purpose, label="purpose")
        )


@dataclass(frozen=True, slots=True)
class UnsupportedAction:
    """An explicitly fail-closed action and the reason it is unavailable."""

    action: str
    reason: str

    def __post_init__(self) -> None:
        object.__setattr__(self, "action", _require_text(self.action, label="action"))
        object.__setattr__(self, "reason", _require_text(self.reason, label="reason"))


@dataclass(frozen=True, slots=True)
class ActionEligibility:
    """An action, its effect class, and the guarantees it requires."""

    action: str
    effect: ActionEffect
    required_capabilities: frozenset[str] = frozenset()

    def __post_init__(self) -> None:
        object.__setattr__(self, "action", _require_text(self.action, label="action"))
        if not isinstance(self.effect, ActionEffect):
            try:
                object.__setattr__(self, "effect", ActionEffect(self.effect))
            except (TypeError, ValueError) as exc:
                raise RuntimeBundleError(
                    "action effect must be one of: read, write, external"
                ) from exc
        requirements = _text_set(
            self.required_capabilities,
            label="action required_capabilities",
        )
        if self.effect is ActionEffect.EXTERNAL and not requirements:
            raise RuntimeBundleError(
                "external actions must declare at least one required capability"
            )
        object.__setattr__(self, "required_capabilities", requirements)


@dataclass(frozen=True, slots=True)
class RuntimeBundleManifest:
    """Immutable, executable description of one available runtime bundle.

    The registry that contains this manifest is the availability authority.
    A manifest intentionally has no stack-wide durability flag: every adapter
    instead declares its state-owner-specific guarantees.
    """

    bundle: RuntimeBundleId
    revision: str
    services: tuple[ServiceBinding, ...]
    adapter_capabilities: tuple[AdapterCapability, ...]
    action_eligibility: tuple[ActionEligibility, ...]
    unsupported_actions: tuple[UnsupportedAction, ...]
    resources: tuple[ResourceDeclaration, ...]
    allowed_profiles: frozenset[DeploymentProfile]
    readiness_checks: tuple[str, ...]

    def __post_init__(self) -> None:
        object.__setattr__(self, "bundle", _bundle_id(self.bundle))
        object.__setattr__(
            self, "revision", _require_text(self.revision, label="revision")
        )

        services = tuple(self.services)
        if not services:
            raise RuntimeBundleError("services must not be empty")
        if not all(isinstance(service, ServiceBinding) for service in services):
            raise RuntimeBundleError("services must contain ServiceBinding values")
        service_names = tuple(service.service for service in services)
        if len(set(service_names)) != len(service_names):
            raise RuntimeBundleError(
                "services must not declare a logical service twice"
            )
        object.__setattr__(self, "services", services)

        adapters = tuple(self.adapter_capabilities)
        if not adapters:
            raise RuntimeBundleError("adapter_capabilities must not be empty")
        if not all(isinstance(adapter, AdapterCapability) for adapter in adapters):
            raise RuntimeBundleError(
                "adapter_capabilities must contain AdapterCapability values"
            )
        adapter_names = tuple(adapter.adapter for adapter in adapters)
        if len(set(adapter_names)) != len(adapter_names):
            raise RuntimeBundleError(
                "adapter_capabilities must not declare an adapter twice"
            )
        object.__setattr__(self, "adapter_capabilities", adapters)

        eligible_actions = tuple(self.action_eligibility)
        if not all(isinstance(action, ActionEligibility) for action in eligible_actions):
            raise RuntimeBundleError(
                "action_eligibility must contain ActionEligibility values"
            )
        eligible_names = tuple(action.action for action in eligible_actions)
        if len(set(eligible_names)) != len(eligible_names):
            raise RuntimeBundleError("action_eligibility must not contain duplicates")
        manifest_capabilities = self.capabilities
        for action in eligible_actions:
            missing = action.required_capabilities.difference(manifest_capabilities)
            if missing:
                names = ", ".join(sorted(missing))
                raise RuntimeBundleError(
                    f"action '{action.action}' requires undeclared capabilities: {names}"
                )
        object.__setattr__(self, "action_eligibility", eligible_actions)

        unsupported_actions = tuple(self.unsupported_actions)
        if not all(
            isinstance(action, UnsupportedAction) for action in unsupported_actions
        ):
            raise RuntimeBundleError(
                "unsupported_actions must contain UnsupportedAction values"
            )
        unsupported_names = tuple(action.action for action in unsupported_actions)
        if len(set(unsupported_names)) != len(unsupported_names):
            raise RuntimeBundleError("unsupported_actions must not contain duplicates")
        overlap = set(eligible_names).intersection(unsupported_names)
        if overlap:
            names = ", ".join(sorted(overlap))
            raise RuntimeBundleError(
                f"an action cannot be both supported and unsupported: {names}"
            )
        object.__setattr__(self, "unsupported_actions", unsupported_actions)

        resources = tuple(self.resources)
        if not resources:
            raise RuntimeBundleError("resources must not be empty")
        if not all(isinstance(resource, ResourceDeclaration) for resource in resources):
            raise RuntimeBundleError(
                "resources must contain ResourceDeclaration values"
            )
        resource_names = tuple(resource.resource for resource in resources)
        if len(set(resource_names)) != len(resource_names):
            raise RuntimeBundleError("resources must not declare a resource twice")
        object.__setattr__(self, "resources", resources)

        object.__setattr__(self, "allowed_profiles", _profiles(self.allowed_profiles))
        object.__setattr__(
            self,
            "readiness_checks",
            _text_tuple(self.readiness_checks, label="readiness_checks"),
        )

    @property
    def capabilities(self) -> frozenset[str]:
        """Return the union of guarantees declared by the selected adapters."""

        return frozenset(
            guarantee
            for adapter in self.adapter_capabilities
            for guarantee in adapter.guarantees
        )

    @property
    def supported_actions(self) -> frozenset[str]:
        """Return the action names whose effect requirements were declared."""

        return frozenset(action.action for action in self.action_eligibility)

    def eligibility_for(self, action: str) -> ActionEligibility | None:
        """Return the manifest-owned eligibility declaration for an action."""

        for eligibility in self.action_eligibility:
            if eligibility.action == action:
                return eligibility
        return None

    def unsupported_reason(self, action: str) -> str | None:
        """Return an explicit fail-closed reason when the action is declared."""

        for unsupported in self.unsupported_actions:
            if unsupported.action == action:
                return unsupported.reason
        return None


@dataclass(frozen=True, slots=True)
class RuntimeBundleSelection:
    """A caller's exact bundle and capability request.

    Deployment profile is supplied separately to resolution.  ExecutionDomain
    is intentionally not represented here because WorldService remains its
    owner.
    """

    bundle: RuntimeBundleId
    required_capabilities: frozenset[str] = frozenset()
    requested_actions: frozenset[str] = frozenset()

    def __post_init__(self) -> None:
        object.__setattr__(self, "bundle", _bundle_id(self.bundle))
        object.__setattr__(
            self,
            "required_capabilities",
            _text_set(self.required_capabilities, label="required_capabilities"),
        )
        object.__setattr__(
            self,
            "requested_actions",
            _text_set(self.requested_actions, label="requested_actions"),
        )

    @classmethod
    def from_config(
        cls,
        bundle: RuntimeBundleId | str | None,
        *,
        required_capabilities: Iterable[str] = (),
        requested_actions: Iterable[str] = (),
    ) -> "RuntimeBundleSelection":
        """Build a selection from optional user configuration fields."""

        if bundle is None or (isinstance(bundle, str) and not bundle.strip()):
            raise BundleSelectionRequiredError(
                "composition.bundle is required for explicit composition validation"
            )
        return cls(
            bundle=bundle,
            required_capabilities=_text_set(
                required_capabilities, label="required_capabilities"
            ),
            requested_actions=_text_set(requested_actions, label="requested_actions"),
        )


EMPTY_RUNTIME_BUNDLE_REGISTRY: Mapping[RuntimeBundleId, RuntimeBundleManifest] = (
    MappingProxyType({})
)
"""Availability authority until an executable service-boundary bundle is registered.

The documented bundle names are intentionally absent: registering a planned
bundle here would make it appear runnable before its service process,
readiness, and recovery contracts exist.
"""


def resolve_runtime_bundle(
    selection: RuntimeBundleSelection,
    registry: Mapping[RuntimeBundleId, RuntimeBundleManifest],
    *,
    profile: DeploymentProfile,
) -> RuntimeBundleManifest:
    """Return only the exact requested manifest or raise a fail-closed error."""

    manifest = registry.get(selection.bundle)
    if manifest is None:
        raise BundleUnavailableError(
            f"runtime bundle '{selection.bundle.value}' is not registered as executable"
        )
    if manifest.bundle is not selection.bundle:
        raise RuntimeBundleError(
            "runtime bundle registry key does not match its manifest bundle id"
        )
    if profile not in manifest.allowed_profiles:
        allowed = ", ".join(sorted(item.value for item in manifest.allowed_profiles))
        raise BundleProfileMismatchError(
            f"runtime bundle '{manifest.bundle.value}' does not allow profile "
            f"'{profile.value}' (allowed: {allowed})"
        )

    missing_capabilities = selection.required_capabilities.difference(
        manifest.capabilities
    )
    if missing_capabilities:
        missing = ", ".join(sorted(missing_capabilities))
        raise BundleCapabilityUnavailableError(
            f"runtime bundle '{manifest.bundle.value}' lacks capabilities: {missing}"
        )

    unsupported = selection.requested_actions.difference(manifest.supported_actions)
    if unsupported:
        reasons = []
        for action in sorted(unsupported):
            reason = manifest.unsupported_reason(action)
            detail = (
                reason if reason is not None else "action is not declared as supported"
            )
            reasons.append(f"{action}: {detail}")
        raise BundleActionUnsupportedError(
            f"runtime bundle '{manifest.bundle.value}' rejects requested actions: "
            + "; ".join(reasons)
        )

    return manifest


def assert_action_containment(
    lower: RuntimeBundleManifest,
    upper: RuntimeBundleManifest,
) -> None:
    """Require the upper manifest to preserve every lower supported action.

    This is a conformance relation only.  It never authorizes selection-time
    substitution of one bundle for another.
    """

    missing = lower.supported_actions.difference(upper.supported_actions)
    if missing:
        actions = ", ".join(sorted(missing))
        raise BundleContainmentError(
            f"runtime bundle '{upper.bundle.value}' does not preserve actions from "
            f"'{lower.bundle.value}': {actions}"
        )


__all__ = [
    "ActionEffect",
    "ActionEligibility",
    "AdapterCapability",
    "BundleActionUnsupportedError",
    "BundleCapabilityUnavailableError",
    "BundleContainmentError",
    "BundleProfileMismatchError",
    "BundleSelectionRequiredError",
    "BundleUnavailableError",
    "EMPTY_RUNTIME_BUNDLE_REGISTRY",
    "ResourceDeclaration",
    "ResourceOwnership",
    "RuntimeBundleError",
    "RuntimeBundleId",
    "RuntimeBundleManifest",
    "RuntimeBundleSelection",
    "ServiceBinding",
    "UnsupportedAction",
    "assert_action_containment",
    "resolve_runtime_bundle",
]
