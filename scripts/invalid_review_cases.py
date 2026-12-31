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


def approval_limits(response, data, expected):
    """Even identical maximums in all three places must fit the simulated demand."""
    for maximum in data["approval_limits"]:
        changed = deepcopy(response)
        p = changed["progress"]
        for event in p["trace"]["events"]:
            if event["action"][0] == "approve":
                event["action"][3] = maximum
        p["decision"]["maximum"] = p["review_scope"]["maximum"] = maximum
        yield changed, maximum in expected["readable_limits"]
    for case in data["invalid_loads"]:
        changed = deepcopy(response)
        p = changed["progress"]
        match case:
            case "missing":
                del p["rows"]
            case "empty":
                p["rows"] = []
            case "boolean_used":
                p["rows"][0]["used"] = False
            case "negative_reserved":
                p["rows"][0]["reserved"] = -1
            case "sum_overflow":
                p["rows"][-1].update(used=2**63 - 1, reserved=2**63 - 1)
            case "later_peak":
                p["rows"][-1].update(used=1, reserved=2)
            case _:
                raise AssertionError(case)
        yield changed, False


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


def _action(step, observations, approval):
    if step == "approve":
        return approval.copy()
    if step in ("activate", "recheck"):
        return [step, "operator"]
    if step in ("apply", "reconcile"):
        return [step]
    cut, *rest = observations[step]
    return ["tick", "operator", cut, "scope", *rest]


def _active_claim(response, actions):
    """Keep the reconciled status and advance the references, even on a hold."""
    changed = deepcopy(response)
    progress = changed["progress"]
    events = progress["trace"]["events"]
    trail, decision = progress["lifecycle"], progress["decision"]
    assert progress["allowed"] and decision["active"] and decision["phase"] == "reconciled"
    for action in actions:
        revision = len(events) + 1
        events.append(dict(events[-1], action=action, revision=revision, cause=f"cut_{revision}"))
        decision["revision"] = revision + 1
        match action[0]:
            case "approve":
                trail["approval"] = revision + 1
            case "activate" | "recheck":
                decision["target_version"] = trail["application"]["committed"] = revision + 1
            case "apply":
                trail["application"]["applied"] = revision + 1
            case "reconcile":
                trail["application"]["reconciled"] = revision + 1
    return changed


def active_paths(response, data, expected):
    events = response["progress"]["trace"]["events"]
    original = events[0]["action"]
    for name, steps in data["active_paths"].items():
        actions = (_action(step, data["observations"], original) for step in steps)
        yield name, _active_claim(response, actions), name in expected["readable_active"]
    _, *signals = data["observations"]["ready"]
    for length in data["active_lengths"]:
        ticks = (["tick", "operator", cut, "scope", *signals] for cut in range(1, length - len(events) + 1))
        yield length, _active_claim(response, ticks), length in expected["readable_lengths"]


def _insert(response, index, steps, observations):
    """Move the references with the original stop. Only the prefix is under test."""
    changed = deepcopy(response)
    progress = changed["progress"]
    events = progress["trace"]["events"]
    at = index if index > 0 else len(events) + index
    trail = progress["lifecycle"]
    for pos, step in enumerate(steps, at):
        event = deepcopy(events[pos - 1])
        event["action"] = _action(step, observations, events[0]["action"])
        if step == "approve":
            trail["approval"] = pos + 2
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
