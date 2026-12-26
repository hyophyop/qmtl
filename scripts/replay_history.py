"""Compare the historical Kafka conversion, cache and skip branch in isolation.

Requires local Git history through BASE. No imports from the old SDK, brokers,
network calls or environment-dependent metrics. Do not use this as a throughput test.
"""
from __future__ import annotations

import ast
import json
import subprocess
import tempfile
from pathlib import Path
from types import SimpleNamespace
from typing import Any

BASE = "1fd37df7ac6ca0896abfd1a915040ff009acbb77"
ROOT = Path(__file__).resolve().parents[1]


def historical_ast(path: str) -> ast.Module:
    contents = subprocess.check_output(
        ["git", "show", f"{BASE}:qmtl/runtime/sdk/{path}"], cwd=ROOT, text=True
    )
    return ast.parse(contents)


def methods(path: str, owner: str, names: set[str]) -> type:
    module = historical_ast(path)
    cls, = [x for x in module.body if isinstance(x, ast.ClassDef) and x.name == owner]
    selected = [x for x in cls.body if isinstance(x, ast.FunctionDef) and x.name in names]
    if len(selected) != len(names):
        raise ValueError(path)
    namespace = {"Any": Any}
    exec(compile(ast.Module(body=selected, type_ignores=[]), path, "exec"), namespace)
    return type(owner, (), {name: namespace[name] for name in names})


def legacy(rows: list[list[int]]) -> list[int]:
    # Extract the assignment at the recorded revision, including integer division
    # behavior. Seed one buffer exactly as _ensure_buffer would on the first row.
    assignment, = [stmt for stmt in ast.walk(historical_ast("runner.py"))
                   if isinstance(stmt, ast.Assign) and stmt.lineno == 406]
    convert = compile(ast.Expression(assignment.value), "runner.py", "eval")
    cache = methods("cache.py", "NodeCache", {"append", "missing_flags"})()
    cache._last_ts = {("X", 1): None}
    cache._missing = {}
    cache._ensure_buffer = lambda *_: SimpleNamespace(append=lambda *_: None)
    node = methods("nodes/mixins.py", "NodeFeedMixin", {"_is_missing"})()
    node.cache = cache
    out = []
    for row in rows:
        ts = eval(convert, {"msg": SimpleNamespace(timestamp=row[1])})
        cache.append("X", 1, ts, row)
        if not node._is_missing("X", 1, "skip"):
            out.append(row[0])
    return out


def main() -> None:
    fixture = json.loads((ROOT / "contracts/fixtures/first_run.json").read_text())
    inputs = fixture["input"]
    expected = fixture["expected"]["applied"]
    quotes = inputs["quotes"]
    with tempfile.TemporaryDirectory() as work:
        binary = str(Path(work) / "probe")
        subprocess.run(["ghc-9.14.1", "-package-env", "-", "-v0", "-icore",
                        "-outputdir", work, "test/ReplayProbe.hs", "-o", binary],
                       cwd=ROOT, check=True)
        for interval in (50, inputs["variants"]["control_interval_ms"]):
            rows = [[n, quotes[0][1] + (n-1)*interval, b, a] for n, _, b, a in quotes]
            old = legacy(rows)
            actual = subprocess.check_output([binary], text=True,
                input="".join(f"{tuple(row)}\n" for row in rows))
            new = list(map(int, actual.splitlines()))
            first = next((q for q in rows if (q[0] in old) != (q[0] in new)), None)
            print(json.dumps({"rule": "TIME-OBSERVATION", "interval_ms": interval,
                "historical": old, "current": new, "first": first,
                "previous": rows[rows.index(first)-1] if first and first != rows[0] else None}))
            if new != expected or old != ([1] if interval == 50 else expected):
                raise ValueError("unexplained historical difference")


if __name__ == "__main__":
    main()
