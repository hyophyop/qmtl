"""Contradictions in an otherwise valid recording, including superseded deliveries."""

from copy import deepcopy


def expires_at(response, index):
    """An expiry at exactly one recorded step, independent of the reader's clock."""
    changed = deepcopy(response)
    progress = changed["progress"]
    events = progress["trace"]["events"]
    assert events[0]["action"][0] == "approve"
    for now, event in enumerate(events, start=1):
        event["env"]["now"] = now
    expiry = events[index]["env"]["now"]
    events[0]["action"][4] = expiry
    progress["decision"]["expires"] = progress["review_scope"]["expires"] = expiry
    return changed


def invalid_review(response, name):
    if name.startswith("expired_on_"):
        return expires_at(response, ("approval", "activation", "apply", "reconcile").index(name[11:]))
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
        case "duplicate_apply" | "duplicate_reconcile" | "alter_renewal":
            index = {"duplicate_apply": 2, "duplicate_reconcile": 3, "alter_renewal": 0}[name]
            events.insert(index, deepcopy(events[index]))
            if name == "alter_renewal":
                events[0]["action"][3] += 1
                trail["approval"] += 1
            for event in events[index + 1:]:
                event["revision"] += 1
            decision["revision"] += 1
            decision["target_version"] += 1
            for key in ("committed", "applied", "reconciled"):
                last[key] += 1
        case "shift_approval":
            actions[0][3] += 1
            decision["maximum"] += 1
        case "change_actor":
            actions[0][1] = actions[1][1] = decision["reviewer"] = "another"
        case "scope_maximum" | "scope_expires":
            progress["review_scope"][name[6:]] += 1
        case "scope_account" | "scope_run" | "scope_approver":
            progress["review_scope"][name[6:]] = "other"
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
