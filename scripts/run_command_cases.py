"""Build public recording inputs and altered replies from the independent command cases."""

import json
from copy import deepcopy
from pathlib import Path


def bundle():
    from . import amount_state_cases as amount
    from .market_cases import sample

    case = Path(__file__).resolve().parents[1] / "contracts" / "fixtures" / "run_commands.json"
    spec = json.loads(case.read_bytes())
    pair = sample()
    spec["recordings"] = {
        "amount": [amount.declaration(), amount.tape()],
        "pair": [pair["strategy"], pair["recording"]],
    }
    return spec


def projections(spec, case, action):
    source = dict(spec["expected"]["rows"][case])
    key = spec["input"]["projections"][action]
    for stop, count in zip(
        spec["input"]["prefixes"][case], spec["expected"]["prefix_counts"][case], strict=True
    ):
        rows = [dict(command=source.get(i)) for i in range(1, stop + 1)]
        commands = [cmd for i, cmd in source.items() if i <= stop]
        assert len(commands) == count
        progress = dict(rows=rows, orders=[], hypothetical=[])
        progress[key] = deepcopy(commands)
        yield progress


def invalid(spec, name, action, body):
    """Change a copy only. The original response must be usable on the next read."""
    key = spec["input"]["projections"][action]
    positions = [i for i, _ in spec["expected"]["rows"][name]]
    for label, (source, row, site, command) in spec["input"]["edits"].items():
        if name != source:
            continue
        changed = deepcopy(body)
        if site in ("row", "both"):
            changed["rows"][row - 1]["command"] = command
        if site in ("list", "both"):
            changed[key][positions.index(row)] = command
        yield label, changed
    if name == "amount":
        for label in spec["input"]["other"]:
            changed = deepcopy(body)
            i = spec["expected"]["first_difference"][label] - 1
            match label:
                case "missing_field":
                    del changed["rows"][i]["command"]
                case "non_object":
                    changed["rows"][i] = []
                case "reordered":
                    changed[key].reverse()
                case "empty_list_and_zero_count":
                    changed[key] = []
                case _:
                    raise AssertionError(label)
            yield label, changed
