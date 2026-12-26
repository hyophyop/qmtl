"""No grant may be minted by a successful policy rehearsal."""

import pytest

from qmtl_runtime.config import MODES
from qmtl_runtime.deployment import Deployment
from qmtl_runtime.transport import Failure
from scripts.policy_cases import decisions, exercise


@pytest.mark.parametrize("mode", MODES)
def test_control_cases(tmp_path, kernel_path, mode):
    with Deployment(tmp_path, kernel_path, mode=mode, diagnostics=True) as owner:

        def check(op, **params):
            return owner.operate("world", dict(op=op, **params))

        assert exercise(check) == {"D3": 25, "D4": 4, "D5": 6}
        approved = next(
            sample for rule, sample, e in decisions() if rule == "D4" and e["decision"] == "pass"
        )
        for path, reason in [
            ("evaluation_passed", "evaluation_failed"),
            ("simulation_passed", "simulation_required"),
        ]:
            sample = {**approved, path: False}
            assert check("policy_check", rule="D4", sample=sample)["finding"] == dict(
                decision="block", reason=reason
            )
        malformed = [
            {**approved, "approved_accounts": ["A", "A"]},
            {**approved, "approved_accounts": []},
            {**approved, "execute": True},
            {**approved, "separate_approver": False},
            {**approved, "approver": " "},
            {**approved, "approver": None},
        ]
        for invalid in malformed:
            with pytest.raises(Failure):
                check("policy_check", rule="D4", sample=invalid)
        request = dict(op="policy_check", rule="D4", sample=approved)
        for path in [owner.client(), owner._channel("world")]:
            with pytest.raises(Failure, match="unauthorized"):
                path.call(request)
        assert owner._channel("world").call({"op": "ready"})["trade"] is False
        with pytest.raises(Failure):
            owner._channel("world").call(
                dict(op="admit", world="paper", action="order", subject="researcher")
            )
        with pytest.raises(Failure, match="invalid_clock"):
            check(
                "policy_check",
                rule="D5",
                sample={**next(s for r, s, _ in decisions() if r == "D5"), "applied": 2},
            )
        for skew, reason in [(1, "unbounded_revocation"), (2, "expired")]:
            case = next(s for r, s, _ in decisions() if r == "D5")
            result = check("policy_check", rule="D5", sample={**case, "skew": skew})["finding"]
            assert result["reason"] == reason
    owner = Deployment(tmp_path, kernel_path, mode=mode, diagnostics=False)
    with owner:
        with pytest.raises(Failure, match="forbidden"):
            owner.operate("world", request)
