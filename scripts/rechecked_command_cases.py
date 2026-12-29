"""Assemble a claimed review history independently of the SDK readers."""

from copy import deepcopy


def observation(source, data, name):
    trace, stage, n, count, change = data["cases"][name]
    p = deepcopy(source)
    actions = {
        "approve": ["approve", "operator", "joint", 3, 9999999999],
        "activate": ["activate", "operator"],
        "apply": ["apply"],
        "reconcile": ["reconcile"],
        "recheck": ["recheck", "operator"],
        "stop": ["stop", "operator", "strategy"],
    }
    events = [
        dict(action=actions[verb], proof=p["proof"], revision=i)
        for i, verb in enumerate(data["traces"][trace], 1)
    ]
    p.update(state=stage, stage=stage, complete=False, allowed=False)
    p["trace"] = dict(events=events)
    decision = p["decision"]
    decision.update(
        phase=stage,
        reason=None,
        goal="record",
        active=False,
        revision=len(events) + 1,
        target_version=len(events) + (stage == "committed"),
    )
    posted = p["posted"] = deepcopy(data["posted"][:n])
    orders = p["orders"] = deepcopy(data["orders"][:count])
    rows = p["rows"]
    match change:
        case None:
            pass
        case "append_cancel" | "other_cancel_target":
            entry, command = deepcopy(data["cancel"])
            rows[2]["command"] = command
            # Keep the synthetic simulation consistent with the extra row command.
            if p.get("simulation") is not None:
                p["simulation"]["orders"].insert(1, command)
            orders.append(command)
            posted.append(entry)
            if change == "other_cancel_target":
                entry[3] = "O9"
        case "foreign_reconcile":
            events[3]["proof"] = "another_proof"
        case "revision_gap":
            events[3]["revision"] += 1
        case "past_decision":
            decision["revision"] -= 1
        case "other_target":
            decision["target_version"] += 1
        case "row_zero":
            posted[1][0] = 0
        case "boolean_size":
            posted[1][4] = True
        case "other_market":
            orders[0][2] = "Y"
        case "other_amend_price":
            posted[3][4] += 1
        case "reverse_commands":
            orders.reverse()
        case "duplicate_id":
            posted[3][2] = orders[1][0] = rows[3]["command"][0] = "O8"
        case "no_action":
            events[0].pop("action")
        case "truncate_post":
            posted[1] = posted[1][:2]
        case _:
            raise ValueError(change)
    return p
