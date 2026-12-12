from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest
import yaml

from qmtl.foundation.config import (
    DeploymentProfile,
    RuntimeCompositionConfig,
    load_config,
)
from qmtl.foundation.config_validation import validate_runtime_composition
from qmtl.foundation.runtime_bundle import (
    AdapterCapability,
    ActionEffect,
    ActionEligibility,
    BundleActionUnsupportedError,
    BundleCapabilityUnavailableError,
    BundleContainmentError,
    BundleProfileMismatchError,
    BundleUnavailableError,
    ResourceDeclaration,
    ResourceOwnership,
    RuntimeBundleError,
    RuntimeBundleId,
    RuntimeBundleManifest,
    RuntimeBundleSelection,
    ServiceBinding,
    UnsupportedAction,
    assert_action_containment,
    resolve_runtime_bundle,
)


def _manifest(
    bundle: RuntimeBundleId = RuntimeBundleId.LOCAL_LITE,
    *,
    actions: frozenset[str] = frozenset({"strategy.submit"}),
    unsupported: tuple[UnsupportedAction, ...] = (),
    capabilities: frozenset[str] = frozenset(
        {"submission.idempotency", "gateway.accept"}
    ),
    profiles: frozenset[DeploymentProfile] = frozenset({DeploymentProfile.DEV}),
) -> RuntimeBundleManifest:
    return RuntimeBundleManifest(
        bundle=bundle,
        revision="test-v1",
        services=(
            ServiceBinding(
                service="gateway",
                protocol="http",
                endpoint="http://127.0.0.1:8000",
            ),
            ServiceBinding(
                service="worldservice",
                protocol="http",
                endpoint="http://127.0.0.1:8001",
            ),
            ServiceBinding(
                service="dagmanager",
                protocol="grpc",
                endpoint="127.0.0.1:50051",
            ),
        ),
        adapter_capabilities=(
            AdapterCapability(
                adapter="gateway-state",
                state_owner="Gateway submission workflow",
                guarantees=capabilities,
            ),
        ),
        action_eligibility=tuple(
            ActionEligibility(
                action=action,
                effect=ActionEffect.WRITE,
                required_capabilities=(
                    frozenset({"submission.idempotency"})
                    if action == "strategy.submit"
                    else frozenset()
                ),
            )
            for action in actions
        ),
        unsupported_actions=unsupported,
        resources=(
            ResourceDeclaration(
                resource="gateway-process",
                ownership=ResourceOwnership.OWNED,
                purpose="service lifecycle",
            ),
            ResourceDeclaration(
                resource="shared-redis",
                ownership=ResourceOwnership.BORROWED,
                purpose="externally managed cache",
            ),
        ),
        allowed_profiles=profiles,
        readiness_checks=("gateway health", "worldservice health", "dagmanager health"),
    )


def test_composition_config_is_separate_from_profile_and_execution_domain(
    tmp_path: Path,
) -> None:
    config_path = tmp_path / "qmtl.yml"
    config_path.write_text(
        yaml.safe_dump(
            {
                "profile": "prod",
                "connectors": {"execution_domain": "live"},
                "composition": {
                    "bundle": "local-lite",
                    "required_capabilities": ["submission.idempotency"],
                },
            }
        )
    )

    config = load_config(str(config_path))

    assert config.profile is DeploymentProfile.PROD
    assert config.connectors.execution_domain == "live"
    assert config.composition.bundle == "local-lite"
    assert config.composition.required_capabilities == ["submission.idempotency"]
    assert "composition" in config.present_sections


def test_composition_config_rejects_execution_domain_as_a_bundle_field(
    tmp_path: Path,
) -> None:
    config_path = tmp_path / "qmtl.yml"
    config_path.write_text(
        yaml.safe_dump(
            {
                "composition": {
                    "bundle": "local-lite",
                    "execution_domain": "live",
                }
            }
        )
    )

    with pytest.raises(
        TypeError, match="unexpected keyword argument 'execution_domain'"
    ):
        load_config(str(config_path))


def test_exact_bundle_resolution_never_substitutes_another_bundle() -> None:
    registry = {
        RuntimeBundleId.SINGLE_HOST_FULL: _manifest(RuntimeBundleId.SINGLE_HOST_FULL)
    }
    selection = RuntimeBundleSelection(bundle=RuntimeBundleId.LOCAL_LITE)

    with pytest.raises(BundleUnavailableError, match="local-lite"):
        resolve_runtime_bundle(selection, registry, profile=DeploymentProfile.DEV)


def test_resolution_enforces_profile_capability_and_action_eligibility() -> None:
    manifest = _manifest(
        unsupported=(
            UnsupportedAction(
                action="external.order",
                reason="external effects are not qualified",
            ),
        ),
    )
    registry = {RuntimeBundleId.LOCAL_LITE: manifest}

    resolved = resolve_runtime_bundle(
        RuntimeBundleSelection(
            bundle=RuntimeBundleId.LOCAL_LITE,
            required_capabilities=frozenset({"submission.idempotency"}),
            requested_actions=frozenset({"strategy.submit"}),
        ),
        registry,
        profile=DeploymentProfile.DEV,
    )

    assert resolved is manifest

    with pytest.raises(
        BundleProfileMismatchError, match="does not allow profile 'prod'"
    ):
        resolve_runtime_bundle(
            RuntimeBundleSelection(bundle=RuntimeBundleId.LOCAL_LITE),
            registry,
            profile=DeploymentProfile.PROD,
        )

    with pytest.raises(BundleCapabilityUnavailableError, match="activation.recovery"):
        resolve_runtime_bundle(
            RuntimeBundleSelection(
                bundle=RuntimeBundleId.LOCAL_LITE,
                required_capabilities=frozenset({"activation.recovery"}),
            ),
            registry,
            profile=DeploymentProfile.DEV,
        )

    with pytest.raises(
        BundleActionUnsupportedError, match="external effects are not qualified"
    ):
        resolve_runtime_bundle(
            RuntimeBundleSelection(
                bundle=RuntimeBundleId.LOCAL_LITE,
                requested_actions=frozenset({"external.order"}),
            ),
            registry,
            profile=DeploymentProfile.DEV,
        )


def test_manifest_rejects_ambiguous_actions_and_missing_resource_declarations() -> None:
    with pytest.raises(RuntimeBundleError, match="both supported and unsupported"):
        _manifest(
            unsupported=(
                UnsupportedAction(
                    action="strategy.submit",
                    reason="contradictory fixture",
                ),
            )
        )

    with pytest.raises(RuntimeBundleError, match="resources must not be empty"):
        replace(_manifest(), resources=())

    with pytest.raises(RuntimeBundleError, match="requires undeclared capabilities"):
        replace(
            _manifest(),
            action_eligibility=(
                ActionEligibility(
                    action="world.apply",
                    effect=ActionEffect.WRITE,
                    required_capabilities=frozenset({"activation.recovery"}),
                ),
            ),
        )

    with pytest.raises(RuntimeBundleError, match="external actions must declare"):
        ActionEligibility(
            action="external.order",
            effect=ActionEffect.EXTERNAL,
        )


def test_action_containment_is_a_conformance_check_not_a_selection_fallback() -> None:
    local = _manifest(RuntimeBundleId.LOCAL_LITE)
    full = _manifest(
        RuntimeBundleId.SINGLE_HOST_FULL,
        actions=frozenset({"strategy.submit", "world.apply"}),
    )

    assert_action_containment(local, full)

    with pytest.raises(BundleContainmentError, match="world.apply"):
        assert_action_containment(full, local)


def test_composition_validation_is_fail_closed_until_a_manifest_is_registered() -> None:
    config = RuntimeCompositionConfig(bundle="local-lite")

    unavailable = validate_runtime_composition(
        config,
        profile=DeploymentProfile.DEV,
    )
    assert unavailable["bundle"].severity == "error"
    assert "not registered as executable" in unavailable["bundle"].hint

    available = validate_runtime_composition(
        RuntimeCompositionConfig(
            bundle="local-lite",
            requested_actions=["strategy.submit"],
        ),
        profile=DeploymentProfile.DEV,
        registry={RuntimeBundleId.LOCAL_LITE: _manifest()},
    )

    assert {issue.severity for issue in available.values()} == {"ok"}
    assert "1 owned, 1 borrowed" in available["resources"].hint


def test_composition_validation_reports_invalid_capability_lists_without_fallback() -> None:
    config = RuntimeCompositionConfig(bundle="local-lite")
    config.required_capabilities = None  # type: ignore[assignment]

    issues = validate_runtime_composition(config, profile=DeploymentProfile.DEV)

    assert issues["bundle"].severity == "error"
    assert "required_capabilities must be a sequence of strings" in issues["bundle"].hint
