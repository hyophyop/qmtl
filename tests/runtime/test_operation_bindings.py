"""Operation declaration must preserve the computation a strategy author wrote."""

from __future__ import annotations

import ast
import builtins
import inspect
import json
from copy import deepcopy
from functools import wraps
from pathlib import Path
from types import FunctionType

import pytest
from qmtl import Failure, Full, Missing, Ready, Ticks, operation
from qmtl.operations import _same_syntax

from scripts.operation_binding_cases import (
    ExtraLot,
    by_builtin,
    by_name,
    extra_tick,
    functions,
    required,
    verify,
)

CASE = json.loads(Path("contracts/fixtures/operation_bindings.json").read_bytes())
DATA, WANT = CASE["input"], CASE["expected"]
declare = operation("desk.half_edge", version=1)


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
        FunctionType(by_builtin.__code__, {"Missing": Missing, "Full": Full, "isinstance": trap}),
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
    local = functions(Ticks, Full, Missing, isinstance)[0]
    saved = declare(local)
    (cell,) = local.__closure__
    cell.cell_contents = trap
    refuse(local)
    del cell.cell_contents
    refuse(local)
    assert saved(Ticks(-3)) == Ticks(-2)


def test_declaration_does_not_run_custom_lookup_code():
    class Dynamic(dict):
        def __getitem__(self, key):
            if key == "Ticks":
                trap()
            return super().__getitem__(key)

    refuse(FunctionType(by_name.__code__, Dynamic(Ticks=Ticks)))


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
        assert operation("lab.watch", version=1)(fn).spec.binding()["build"] == WANT["builds"][2]


def test_reject_first_then_declare_and_register_the_same_name_and_version(world):
    _, w = world
    report = verify(w, CASE)
    assert report["results"] == WANT["results"]
    assert [r["semantic"] for r in report["bindings"]] == DATA["programs"]
    assert [r["build"] for r in report["bindings"]] == WANT["builds"]


def test_equivalent_whitespace_is_allowed_but_body_changes_are_rejected():
    def same(delta: Ticks) -> Ticks:
        return Ticks((delta.value) // 0x2)

    def wrong_field(x: Ticks) -> Ticks:
        return Ticks(x.other // 2)

    def wrong_type(x: Ticks) -> Ticks:
        return Ticks(x.value // True)

    def extra_argument(x: Ticks) -> Ticks:
        return Ticks(x.value // 2, x)

    def extra_branch(prev: bool, ok: bool, price: Ticks) -> tuple[bool, Full]:
        desired = Full.bid("buy", price, 1) if prev and ok and prev else Full.empty()
        return ok, desired

    def different_slot(prev: bool, ok: bool, price: Ticks) -> tuple[bool, Full]:
        desired = Full.bid("sell", price, 1) if prev and ok else Full.empty()
        return ok, desired

    assert declare(same) == declare(by_name)
    for source in (wrong_field, wrong_type, extra_argument, extra_branch, different_slot):
        with pytest.raises(Failure, match="unsupported_operation") as exc:
            declare(source)
        assert exc.value.stage == "operation" and exc.value.context["port"] == "body"


@pytest.mark.parametrize("fn", [by_name, required, by_builtin])
def test_syntax_comparison_matches_the_old_tree_dump_for_single_field_edits(fn):
    tree = ast.parse(inspect.getsource(fn))
    original = ast.Module(body=tree.body[0].body, type_ignores=[])
    expected = ast.dump(original)
    candidate = ast.increment_lineno(deepcopy(original), 23)
    assert _same_syntax(candidate, original)
    edits = (None, True, 1, 1.0, "", "other", [], [ast.Return()], ast.Name(id="x", ctx=ast.Load()))
    for node in list(ast.walk(candidate)):
        for field, value in ast.iter_fields(node):
            for replacement in edits:
                setattr(node, field, replacement)
                assert _same_syntax(candidate, original) == (ast.dump(candidate) == expected)
            setattr(node, field, value)
