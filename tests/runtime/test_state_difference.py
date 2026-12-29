"""Enumerate the possible first differing snapshots without using the reader's tests."""

from itertools import product

from qmtl_runtime.private_state import first_difference


def flag(initial):
    return dict(ir=3, decision=dict(op="handle@1", state=["f", initial]))


def next_states(state):
    version, _ = state
    return (state, (version + 1, False), (version + 1, True))


def snapshot(state):
    version, flag_value = state
    return dict(version=version, values=dict(f=flag_value))


def test_first_snapshot_pair_must_have_an_equal_history():
    for a, b in product((True, False), repeat=2):
        previous = {((0, a), (0, b))}
        for row in range(1, 6):
            possible = {
                (x, y)
                for old_x, old_y in previous
                for x in next_states(old_x)
                for y in next_states(old_y)
            }
            candidates = list(product(range(row + 2), (False, True)))
            for x, y in product(candidates, repeat=2):
                if x == y:
                    continue
                first = dict(row=row, left=snapshot(x), right=snapshot(y))
                assert first_difference(flag(a), flag(b), first) == ((x, y) in possible), (
                    a, b, first
                )
            previous = {(x, y) for x, y in possible if x == y}


def test_the_same_name_can_hold_different_units_on_the_two_sides():
    def declaration(unit):
        return dict(ir=3, decision=dict(op="compose@1", updates=[["f", [unit, 0], [unit, 1]]]))

    a, b = declaration("ticks"), declaration("lots")
    x, y = snapshot((0, ["ticks", 0])), snapshot((0, ["lots", 0]))
    assert first_difference(a, b, dict(row=1, left=x, right=y))
    assert not first_difference(a, b, dict(row=2, left=x, right=y))
    assert not first_difference(a, b, None)
