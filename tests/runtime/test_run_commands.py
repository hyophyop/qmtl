"""Do not surface a plausible count alongside mismatched command evidence."""

from copy import deepcopy

import pytest
from qmtl import Failure, Recording, evaluate, read_strategy, simulate
from qmtl.run_progress import commands_match
from qmtl.session import _validated_run
from qmtl_runtime.transport import encode

from scripts.run_command_cases import bundle, invalid, projections

SPEC = bundle()


@pytest.mark.parametrize("action", ["evaluate", "simulate"])
@pytest.mark.parametrize("name", ["amount", "pair"])
def test_every_observed_prefix_including_an_empty_journal(name, action):
    for progress in projections(SPEC, name, action):
        assert commands_match(action, progress)
        other = "orders" if action == "evaluate" else "hypothetical"
        assert not commands_match(action, {**progress, other: [["C1", "cancel", "O0"]]})
    cases = dict(invalid(SPEC, name, action, progress))
    for label, changed in cases.items():
        assert not commands_match(action, changed), label
    assert commands_match(action, progress)


def test_missing_list_on_empty_prefix_and_multiple_references_to_an_existing_order():
    assert commands_match("simulate", {"orders": []})
    assert not commands_match("simulate", {})
    for x in (True, 1.0):
        for side in ("row", "list"):
            row = ["O1", "new", "X", 1, 1]
            listed = row.copy()
            (row if side == "row" else listed)[3] = x
            assert not commands_match("simulate", {"rows": [dict(command=row)], "orders": [listed]})
    rows = [dict(command=cmd) for cmd in [["M9", "amend", "P7", 5], ["C10", "cancel", "P7"]]]
    assert commands_match("simulate", dict(rows=rows, orders=[row["command"] for row in rows]))
    for key in ("rows", "hypothetical", "orders"):
        assert not commands_match("simulate", {key: None})


@pytest.mark.parametrize("tick", [-(2**63), 2**63 - 1])
def test_wire_limits_hold_on_either_side_of_the_journal(tick):
    item = ["X" * 80, "new", "_Y-0", tick, 2**64 - 1]

    def accepts(command):
        return commands_match(
            "simulate", dict(orders=[command], rows=[dict(command=command.copy())])
        )

    assert accepts(item)
    for field, wrong in (
        (0, "X" * 81),
        (2, "M."),
        (3, -(2**63) - 1),
        (3, 2**63),
        (4, 0),
        (4, 2**64),
    ):
        edited = item.copy()
        edited[field] = wrong
        assert not accepts(edited)


def test_session_checks_the_response_before_returning_a_result_to_any_reader(world):
    _, paper = world
    for action, mode in (("evaluate", evaluate), ("simulate", simulate)):
        rejected = []
        for name, (raw, tape) in SPEC["recordings"].items():
            handle = paper.submit(
                read_strategy(encode(raw)), data=Recording(tape), action=mode
            ).wait()
            request = dict(op="lookup", run=handle.run)
            reply = paper._session.lookup(run=handle.run)
            project = reply["receipt"]["project"]
            before = deepcopy(reply)
            valid = reply["progress"]
            entries = SPEC["expected"]["rows"][name]
            journal = SPEC["input"]["projections"][action]
            assert [
                [i, row["command"]] for i, row in enumerate(valid["rows"], 1) if row["command"]
            ] == entries
            assert valid[journal] == [cmd for _, cmd in entries]
            for label, wrong in invalid(SPEC, name, action, valid):
                report = {
                    **reply["summary"],
                    "commands": len(wrong["orders"]),
                    "hypothetical": len(wrong["hypothetical"]),
                }
                with pytest.raises(Failure, match=SPEC["expected"]["invalid"]):
                    _validated_run(
                        {**reply, "progress": wrong, "summary": report}, request, project
                    )
                rejected.append(label)
            assert _validated_run(reply, request, project) == before
            assert handle.result() == valid
        assert sorted(rejected) == sorted(SPEC["expected"]["first_difference"])
