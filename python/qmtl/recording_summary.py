"""Read a campaign projection only where the same reply supplies its evidence."""

from qmtl_runtime.comparison_fields import count, name, positive, same_command, tick
from qmtl_runtime.first_result import original_format
from qmtl_runtime.transport import IDENTIFIER


def same_quantity(actual, expected):
    # Null, zero, and false have distinct meanings on the wire.
    return type(actual) is type(expected) and actual == expected


def _simulation(simulation, rows):
    if simulation is None:
        if rows:
            raise ValueError("missing simulation")
        return None, None
    orders = simulation["orders"]
    if not isinstance(orders, list):
        raise ValueError("invalid simulation")
    commands, fills = set(), {}
    for row in rows:
        item, event = row["command"], row["event"]
        if item is not None:
            if not same_command(item, orders[len(commands)]) or item[0] in commands:
                raise ValueError("invalid simulated command")
            commands.add(item[0])
        if event["type"] == "fill":
            key = event["order"], event["id"]
            size = event["lots"]
            if not all(map(name, key)) or not positive(size):
                raise ValueError("invalid simulated fill")
            if key in fills:
                if row["intent"] != "duplicate" or fills[key] != size:
                    raise ValueError("conflicting fill")
            elif row["intent"] == "duplicate":
                raise ValueError("unknown fill")
            fills[key] = size
    if len(orders) != len(commands) or not same_quantity(simulation["new_fills"], len(fills)):
        raise ValueError("invalid simulation counts")
    return len(orders), len(fills)


def _assigned(progress, members):
    runs, slots = set(), set()
    binding = progress["binding"]
    if not isinstance(members, list):
        raise ValueError("invalid members")
    for member in members:
        run, slot = member["run"], member["slot"]
        if (
            not IDENTIFIER.fullmatch(run) or not IDENTIFIER.fullmatch(slot)
            or run in runs or slot in slots
        ):
            raise ValueError("ambiguous assignment")
        if run == binding["run"] and (
            slot != binding["slot"] or member["proof"] != progress["proof"]
        ):
            raise ValueError("wrong assignment")
        runs.add(run)
        slots.add(slot)
    return binding["run"] in runs


def _account(progress):
    account = progress["account"]
    ledger = account["ledger"]
    balances, totals = ledger["book"], account["summary"]
    if not isinstance(balances, list) or not isinstance(totals, list):
        raise ValueError("invalid account")
    reserved, sell = balances[2], balances[3]
    settled = ledger["reconciled"]
    outstanding = ledger["outstanding"]
    if (
        len(balances) != 8 or len(totals) != 8
        or not count(reserved) or not count(sell) or not same_quantity(totals[2], reserved)
        or not isinstance(outstanding, dict)
        or not all(map(positive, outstanding.values()))
        or sum(outstanding.values()) != reserved + sell
        or type(settled) is not bool
        or (settled and (outstanding or not all(same_quantity(n, 0) for n in balances[4:6])))
    ):
        raise ValueError("inconsistent reservations")
    assigned = _assigned(progress, account["members"])
    if not assigned and progress["posted"] and progress["stage"] == "reconciled":
        raise ValueError("missing recording owner")
    if not (assigned and progress["complete"] and settled):
        return reserved, None
    amounts = ledger["by_owner"][progress["binding"]["slot"]]
    if not isinstance(amounts, list) or not all(map(tick, amounts)):
        raise ValueError("invalid attribution")
    _, _, realized, unrealized, cost, net = amounts
    if (
        realized + unrealized - cost != net
        or not tick(totals[6])
        or not same_quantity(totals[6], ledger["world"][5])
    ):
        raise ValueError("inconsistent attribution")
    return reserved, net


def consistent(progress, report):
    if report["action"] != "campaign":
        return "recording" not in report
    guidance = progress.get("next")
    if guidance is not None and (
        not isinstance(guidance, str) or not guidance or guidance != report["next"]
    ):
        return False
    if "posted" not in progress:
        return "recording" not in report and "account" not in progress
    if progress.get("decision") is None:
        return False
    if "recording" not in report:
        return original_format(report)
    rows = progress["rows"]
    simulated, simulated_fills = _simulation(progress["simulation"], rows)
    reserved, net = _account(progress)
    actual = report["recording"]
    return (
        same_quantity(actual["simulated_commands"], simulated)
        and same_quantity(actual["simulated_fills"], simulated_fills)
        and same_quantity(actual["account_reserved_lots"], reserved)
        and same_quantity(actual["confirmed_slot_net"], net)
        and actual["exclusion_estimate"] is None
        and actual["venue_responses"] is None
    )
