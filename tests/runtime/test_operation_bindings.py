"""Operation declaration must preserve the computation a strategy author wrote."""

from __future__ import annotations

import builtins
import json
from functools import wraps
from pathlib import Path
from types import FunctionType

import pytest
from qmtl import Failure, Full, Missing, Observed, Ready, Ticks, operation

from scripts.operation_binding_cases import ExtraLot, extra_tick, functions, verify

CASE = json.loads(Path("contracts/fixtures/operation_bindings.json").read_bytes())
DATA, WANT = CASE["input"], CASE["expected"]
declare = operation("desk.half_edge", version=1)


def by_name(x: Ticks) -> Ticks:
    return Ticks(x.value // 2)


def by_builtin(
    previous: bool, eligible: Observed[bool], price: Ticks
) -> tuple[bool, Full]:
    if isinstance(eligible, Missing):
        return False, Full.empty()
    ok = eligible.value
    desired = Full.bid("buy", price, 1) if previous and ok else Full.empty()
    return ok, desired


def refuse(source):
    with pytest.raises(Failure) as err:
        declare(source)
    f = err.value
    assert [f.code, f.stage, f.context["port"]] == WANT["rejected"]["python"]


def trap(*_):
    raise AssertionError("A declaration must not call user code")


@pytest.mark.parametrize(
    "source",
    [
        functions(trap, Full, Missing, isinstance)[0],
        functions(Ticks, ExtraLot, Missing, isinstance)[1],
        functions(Ticks, Full, Ready, isinstance)[2],
        functions(Ticks, Full, Missing, trap)[2],
        functions(Ticks, ExtraLot, Missing, isinstance)[2],
        FunctionType(by_name.__code__, {"Ticks": trap}),
        FunctionType(by_name.__code__, {}),
        FunctionType(
            by_builtin.__code__, {"Missing": Missing, "Full": Full, "isinstance": trap}
        ),
        FunctionType(
            by_builtin.__code__,
            {"Missing": Missing, "Full": Full, "__builtins__": {"isinstance": trap}},
        ),
    ],
)
def test_reject_foreign_or_missing_bindings_without_executing_them(source):
    refuse(source)


def test_dont_follow_a_wrapper_to_another_functions_source():
    @wraps(by_name)
    def altered(x):
        return extra_tick(x.value // 2)

    assert altered(Ticks(-3)) == Ticks(-1)
    refuse(altered)


def test_empty_cells_and_later_rebinding_have_distinct_outcomes():
    import qmtl

    Ticks = qmtl.Ticks

    def local(x: Ticks) -> Ticks:
        return Ticks(x.value // 2)

    sealed = declare(local)
    Ticks = trap
    refuse(local)
    del Ticks
    refuse(local)
    assert sealed(qmtl.Ticks(-3)) == qmtl.Ticks(-2)


def test_globals_restore_the_real_builtin_and_do_not_override_a_closure():
    table = dict(Full=Full, Missing=Missing, isinstance=builtins.isinstance)
    global_fn = FunctionType(by_builtin.__code__, table)
    local_fn = functions(Ticks, Full, Missing, isinstance)[2]
    local_with_other_globals = FunctionType(
        local_fn.__code__,
        dict(Full=None, Missing=Ready, isinstance=trap),
        closure=local_fn.__closure__,
    )
    for fn in (global_fn, local_with_other_globals):
        assert (
            operation("lab.watch", version=1)(fn).spec.binding()["build"]
            == WANT["builds"][2]
        )


def test_reject_first_then_declare_and_register_the_same_name_and_version(world):
    _, w = world
    report = verify(w, CASE)
    assert report["results"] == WANT["results"]
    assert [r["semantic"] for r in report["bindings"]] == DATA["programs"]
    assert [r["build"] for r in report["bindings"]] == WANT["builds"]
