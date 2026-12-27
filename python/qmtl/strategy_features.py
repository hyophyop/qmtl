"""Negotiate only features consumed by the submitted graph, before any write."""

FEATURES = (
    "strategy@3",
    "strategy-events@1",
    "strategy-reactions@1",
    "operations@1",
    "strategy-call-sharing@1",
    "strategy-bar-age@1",
)


def _uses(decision: dict, tag: str) -> bool:
    """Only inspect expressions. A state name can also be a valid tag."""

    def contains(expr):
        if not isinstance(expr, list) or not expr:
            return False
        if expr[0] == "op":
            return tag == "op" or contains(expr[2])
        return expr[0] == tag or any(contains(part) for part in expr[1:] if isinstance(part, list))

    if decision.get("op") == "handle@1":
        return any(contains(expr) for expr in decision["inputs"])
    return contains(decision.get("output")) or any(
        contains(expr) for _, _, expr in decision.get("updates", ())
    )


def unsupported(missing: frozenset[str], body: dict) -> tuple[str, str] | None:
    if "operations@1" in missing and body["op"] in ("operations", "register_operation"):
        return "operation", "operations@1"
    dag = body.get("dag")
    strategy = dag.get("strategy") if isinstance(dag, dict) else None
    if not isinstance(strategy, dict) or strategy.get("ir") != 3:
        return None
    if "strategy@3" in missing:
        return "strategy", "strategy@3"
    d = strategy["decision"]
    if "strategy-events@1" in missing and d["op"] in ("on_close@1", "on_either@1"):
        return "strategy", "strategy-events@1"
    if "strategy-reactions@1" in missing and ("reset_on_expiry" in d or _uses(d, "is_fill")):
        return "strategy", "strategy-reactions@1"
    if "operations@1" in missing and (d["op"] == "handle@1" or _uses(d, "op")):
        return "operation", "operations@1"
    if "strategy-call-sharing@1" in missing and "share_calls" in d:
        return "strategy", "strategy-call-sharing@1"
    if "strategy-bar-age@1" in missing and _uses(d, "rangeTicks@2"):
        return "strategy", "strategy-bar-age@1"
    return None
