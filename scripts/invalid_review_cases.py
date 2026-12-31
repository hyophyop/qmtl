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
        case "early_activation":
            events[1]["env"]["now"] = events[0]["env"]["now"] - 1
        case "earlier_stop_delivery":
            events[-2]["env"]["now"] = events[-3]["env"]["now"] - 1
        case "missing_stop_clock":
            del events[-1]["env"]["now"]
        case "boolean_stop_clock":
            events[-1]["env"]["now"] = False
        case "changed_approver_role" | "changed_author_role":
            progress["review_scope"][name.removeprefix("changed_")] = "reader"
        case "wrong_generation":
            events[3]["env"]["generation"] = "other"
        case "empty_generation":
            events[0]["env"]["generation"] = ""
        case "owner_absent" | "build_changed" | "no_read" | "review_disabled":
            key = {"owner_absent": "owner", "build_changed": "build", "no_read": "read", "review_disabled": "review"}
            events[2]["env"][key[name]] = False
        case "bad_evidence_type":
            events[2]["env"]["read"] = 1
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


def _control(response, name):
    changed = deepcopy(response)
    events = changed["progress"]["trace"]["events"]
    match name:
        case "equal_clocks":
            events[1]["env"]["now"] = events[0]["env"]["now"]
        case "new_stop_owner":
            events[-1]["env"]["generation"] = "new"
        case "revoked_during_stop":
            events[-2]["env"]["read"] = False
        case "earlier_review":
            events[0]["env"].pop("review", None)
        case _:
            raise AssertionError(name)
    return changed


def _insert(response, index, steps, observations):
    """Move the references with the original stop. Only the prefix is under test."""
    changed = deepcopy(response)
    progress = changed["progress"]
    events = progress["trace"]["events"]
    at = index if index > 0 else len(events) + index
    trail = progress["lifecycle"]
    for pos, step in enumerate(steps, at):
        event = deepcopy(events[pos - 1])
        if step == "approve":
            event["action"] = events[0]["action"].copy()
            trail["approval"] = pos + 2
        elif step in ("activate", "recheck"):
            event["action"] = [step, "operator"]
        else:
            cut, *rest = observations[step]
            event["action"] = ["tick", "operator", cut, "scope", *rest]
        events.insert(pos, event)
    for revision, event in enumerate(events, 1):
        event["revision"] = revision
    progress["decision"]["revision"] = len(events) + 1
    progress["decision"]["target_version"] += len(steps)
    for key in ("committed", "applied", "reconciled"):
        trail["application"][key] += len(steps)
    return changed


def _selection(response, row):
    """Keep the selection and approval. Update both copies of each assessment fact."""
    outcome, data, verdict, simulated, difference, unsupported = row
    body = deepcopy(response)
    p = body["progress"]
    p.update(evaluation=outcome, first_difference=difference)
    p["support"]["finding"] = unsupported
    p["lifecycle"].update(data=data, evaluation=verdict)
    if data == "missing":
        p["history"]["missing"] = [1]
    if data == "unconfirmed":
        del p["history"]["cut"]
    if not simulated:
        p["lifecycle"]["simulation"] = p["simulation"] = None
    return body


def review_paths(response, data, expected):
    for name, row in data["selected_replies"].items():
        yield name, _selection(response, row), name in expected["readable_selections"]
    for name in expected["readable_controls"]:
        yield name, _control(response, name), True
    assert data["review_paths"].keys() == expected["readable_paths"].keys()
    for name, (index, steps) in data["review_paths"].items():
        body = _insert(response, index, steps, data["observations"])
        yield name, body, expected["readable_paths"][name]
