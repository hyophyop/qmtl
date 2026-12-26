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


def main():
    if not __debug__:
        raise RuntimeError("Do not disable the contract assertions")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--campaign-only", type=Path)
    args = parser.parse_args()
    install_env = install(args.root.resolve())
    if args.campaign_only:
        capture(install_env, args.campaign_only.resolve())
        return
    matrix(install_env)
    for sdk in ("qmtl", "qmtl-rs"):
        for during in (True, False):
            cancelled(install_env, sdk, read_json, control, during_start=during)
        emit(sdk=sdk, stage="cancel", during_start=True, after_ready=True)
    installed_examples(install_env)
    documented_commands(install_env)
    profile_isolation(install_env)
    emit(stage="passed")


if __name__ == "__main__":
    main()
