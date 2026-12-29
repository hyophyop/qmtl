"""Compare executable examples with the ordered guide without evaluating Markdown."""

import re
from pathlib import Path
from textwrap import indent

import pytest

from scripts.authoring_guide_checks import check_declarations


@pytest.mark.parametrize("locale", ["ko", "en"])
@pytest.mark.parametrize(
    "language, source",
    [
        ("python", "examples/python/authoring_guide.py"),
        ("rust", "rust/qmtl-sdk/examples/authoring_guide.rs"),
    ],
)
def test_every_block_is_executed_in_order(locale, language, source):
    guide = Path("docs", locale, "contracts/strategy_authoring.md").read_text()
    blocks = re.findall(rf"^```{language}\n([\s\S]*?)\n```$", guide, re.M)
    assert len(blocks) == 11
    code = Path(source).read_text()
    offset = 0
    for n, block in enumerate(blocks):
        exact = "\n" + indent(block, "    ") + "\n"
        found = code.find(exact, offset)
        assert found >= 0, (language, locale, n, block.splitlines()[0])
        offset = found + len(exact) - 1
    assert code.count("world.submit(") == 1 and code.count("world.register(watch)") == 1


def test_exported_declarations_preserve_their_originals_and_refuse_corrupt_edits():
    import json
    from copy import deepcopy

    from examples.python.authoring_guide import declarations

    plans, _ = declarations()
    wires = {key: json.loads(plan.export()) for key, plan in plans.items()}
    check_declarations(wires)
    edits = [
        ("capped", ["decision", "output", 3, 2, 1], 1),
        ("changed", ["decision", "updates", 1, 1, 0], "lots"),
        ("revised", ["decision", "ttl_ms"], 100),
        ("swapped", ["markets", 0], "X"),
        ("native", ["decision", "handler", 1], True),
        ("observed", ["decision", "handler", 2], "confirm_bid"),
        ("edge", ["decision", "output", 1, 1, 1, 3], 3),
    ]
    for key, path, replacement in edits:
        candidate = deepcopy(wires)
        node = candidate[key]
        for index in path[:-1]:
            node = node[index]
        node[path[-1]] = replacement
        with pytest.raises(AssertionError):
            check_declarations(candidate)


def test_scalar_leaves_and_operation_arguments_do_not_alias_previous_exports():
    from examples.python.authoring_guide import declarations

    plans, _ = declarations()
    for plan in plans.values():
        before = plan.export()
        stack = [plan.wire()]
        while stack:
            node = stack.pop()
            if isinstance(node, dict):
                stack.extend(node.values())
            elif isinstance(node, list):
                stack.extend(node)
                node.clear()
        assert plan.export() == before
