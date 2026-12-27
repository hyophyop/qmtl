"""Recover with the base reader after exiting with or without all optional changes."""

import pytest

from scripts.network_recovery import POINTS, trial


@pytest.mark.parametrize("point", POINTS)
def test_early_exit_does_not_change_a_selection_or_reopen_a_send(tmp_path, kernel_path, point):
    reference = None
    for method in ("off", "all"):
        folder = tmp_path / method
        folder.mkdir()
        evidence = trial(method, point, folder, kernel_path)
        assert evidence["setup_to_exit_ns"] > 0 and evidence["recover_check_ns"] > 0
        assert evidence["bytes"] == (0 if point == "consumed" else 331)
        assert evidence["reserved"] == 4 and evidence["action"] == "reconcile"
        assert len(set(evidence["market"])) == 2
        facts = (evidence["market"], evidence["account"])
        if reference is not None:
            assert facts == reference
        reference = facts
