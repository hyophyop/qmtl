"""Package-level conformance across the full research matrix."""

import argparse
from pathlib import Path
from .campaign_trial import capture
from .sdk_conformance import (
    install,
    read_json,
    control,
    emit,
    installed_examples,
    documented_commands,
    profile_isolation,
)
from .lifetime_checks import cancelled
from .mode_checks import matrix
from .world_checks import accepted_run_checks, world_checks
from .request_recovery_checks import request_recovery_checks
from .composition_checks import composition_checks
from .operation_checks import operation_checks
from .authoring_guide_checks import authoring_guide_checks
from .market_review_checks import market_review_checks
from .event_checks import event_checks
from .event_output_checks import event_output_checks
from .market_role_checks import market_role_checks
from .aligned_output_checks import aligned_output_checks
from .bar_age_checks import bar_age_checks
from .state_edit_checks import state_edit_checks
from .feature_sites_checks import feature_sites_checks
from .trace_comparison_checks import trace_comparison_checks
from .optional_input_checks import optional_input_checks
from .first_result_checks import first_result_checks
from .reaction_checks import reaction_checks
from .amount_state_checks import amount_state_checks
from .sharing_checks import sharing_checks


def main():
    if not __debug__:
        raise RuntimeError("Do not disable the contract assertions")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    reports = parser.add_mutually_exclusive_group()
    reports.add_argument("--campaign-only", type=Path)
    reports.add_argument(
        "--market-review", type=Path,
        help="Test installed SDK review and record the synthetic workload in a new directory",
    )
    reports.add_argument("--product-raw", type=Path, help=argparse.SUPPRESS)
    parser.add_argument("--retain-packages", type=Path, help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.retain_packages and not args.product_raw:
        parser.error("Retain packages only for a product review.")
    install_env = install(args.root.resolve())
    if args.market_review:
        from .latency_run import record

        market_review_checks(install_env)
        record(args.market_review, ["review"], install_env.root)
        return
    if args.campaign_only:
        capture(install_env, args.campaign_only.resolve())
        return
    if args.product_raw:
        from .product_trial import acquire, freeze

        initial = freeze(install_env, args.retain_packages)
    matrix(install_env)
    for sdk in ("qmtl", "qmtl-rs"):
        for during in (True, False):
            cancelled(install_env, sdk, read_json, control, during_start=during)
        emit(sdk=sdk, stage="cancel", during_start=True, after_ready=True)
    installed_examples(install_env)
    world_checks(install_env)
    request_recovery_checks(install_env)
    authoring_guide_checks(install_env)
    accepted_run_checks(install_env)
    composition_checks(install_env)
    operation_checks(install_env)
    market_review_checks(install_env)
    event_checks(install_env)
    event_output_checks(install_env)
    market_role_checks(install_env)
    aligned_output_checks(install_env)
    reaction_checks(install_env)
    amount_state_checks(install_env)
    bar_age_checks(install_env)
    state_edit_checks(install_env)
    feature_sites_checks(install_env)
    trace_comparison_checks(install_env)
    optional_input_checks(install_env)
    first_result_checks(install_env)
    sharing_checks(install_env)
    documented_commands(install_env)
    profile_isolation(install_env)
    emit(stage="passed")
    if args.product_raw:
        acquire(install_env, args.product_raw.resolve(), initial)


if __name__ == "__main__":
    main()
