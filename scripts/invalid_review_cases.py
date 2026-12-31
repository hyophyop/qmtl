"""Contradictions in an otherwise valid recording, including superseded deliveries."""

from copy import deepcopy


def invalid_review(response, name):
    changed = deepcopy(response)
    progress = changed["progress"]
    events = progress["trace"]["events"]
    actions = [e["action"] for e in events]
    assert [x[0] for x in actions[:4]] == ["approve", "activate", "apply", "reconcile"]
    assert [x[0] for x in actions[-3:]] == ["stop", "apply", "reconcile"]
    trail = progress["lifecycle"]
    last, decision = trail["application"], progress["decision"]
    match name:
        case "activation_without_approval":
            events[0]["action"] = ["tick", "operator", 1, "early", [], True, True, True, True]
            trail["approval"] = None
            decision.update(reviewer=None, maximum=None, expires=None)
        case "recheck_before_activation":
            actions[1][0] = "recheck"
        case "reconcile_before_apply":
            actions[-1][0], actions[-2][0] = "apply", "reconcile"
            last["applied"], last["reconciled"] = last["reconciled"], last["applied"]
        case "reversed_prior_delivery":
            actions[2][0], actions[3][0] = "reconcile", "apply"
        case "duplicate_apply" | "duplicate_reconcile":
            index = 2 if name == "duplicate_apply" else 3
            events.insert(index, deepcopy(events[index]))
            for event in events[index + 1:]:
                event["revision"] += 1
            decision["revision"] += 1
            decision["target_version"] += 1
            for key in ("committed", "applied", "reconciled"):
                last[key] += 1
        case "wrong_approver":
            actions[1][1] = "another"
        case "wrong_account":
            actions[0][2] = "other"
        case "wrong_maximum":
            actions[0][3] += 1
        case "wrong_expiry":
            actions[0][4] += 1
        case "wrong_stop_scope":
            assert actions[-3][2] == "strategy"
            actions[-3][2] = "account"
        case "resume_after_stop":
            events[1]["action"] = ["stop", "operator", "strategy"]
        case _:
            raise AssertionError(name)
    return changed
