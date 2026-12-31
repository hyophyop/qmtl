"""History and first feature uses in a canonical declaration."""

from dataclasses import dataclass

from .operation_rules import Shape
from .transport import Failure

OBSERVED = "operation-observed@1"
AMOUNT_STATE = "strategy-amount-state@1"
OUTPUTS = "strategy-outputs@1"

# Negotiation order is independent of traversal and advertisement order.
FEATURES = (
    "strategy@3",
    "strategy-events@1",
    "strategy-reactions@1",
    "operations@1",
    "strategy-call-sharing@1",
    "strategy-bar-age@1",
    OBSERVED,
    AMOUNT_STATE,
    OUTPUTS,
)
_TERMS = {
    "is_fill": "strategy-reactions@1",
    "op": "operations@1",
    "rangeTicks@2": "strategy-bar-age@1",
}


@dataclass(frozen=True, slots=True)
class Requirements:
    history: int
    uses: tuple[tuple[str, str], ...]


def _visit(expr, path, sites, history, depth=0) -> int:
    if depth > 32:
        raise Failure("buffer_limit", stage="strategy", context={"port": "expression"})
    if not isinstance(expr, list) or not expr or not isinstance(expr[0], str):
        raise Failure("invalid_input", stage="strategy")
    tag = expr[0]
    if tag in ("rangeTicks@1", "rangeTicks@2"):
        if len(expr) < 3 or type(expr[2]) is not int:
            raise Failure("invalid_input", stage="strategy")
        history = max(history, expr[2])
    if (feature := _TERMS.get(tag)) and feature not in sites:
        sites[feature] = "/".join(map(str, path))
    # A registration spec describes the implementation. Only inspect its argument.
    start = 2 if tag == "op" else 1
    for i in range(start, len(expr)):
        if isinstance(expr[i], list):
            history = _visit(expr[i], (*path, i), sites, history, depth + 1)
    return history


def observes(semantic) -> bool:
    return isinstance(semantic, list) and len(semantic) == 4 and semantic[2] == Shape.OBSERVED


def requirements(strategy: dict) -> Requirements:
    d = strategy.get("decision")
    if not isinstance(d, dict):
        raise Failure("invalid_input", stage="strategy")
    kind = d.get("op")
    if strategy.get("ir") == 2:
        return Requirements(60 if kind == "quotes@1" else 0, (("strategy@2", "/ir"),))

    if strategy.get("ir") != 3:
        raise Failure("unsupported_schema", stage="strategy", context={"port": "ir"})
    sites = {"strategy@3": "/ir"}
    history = 0
    if kind in ("on_close@1", "on_either@1"):
        sites["strategy-events@1"] = "/decision/op"
    if "reset_on_expiry" in d:
        sites["strategy-reactions@1"] = "/decision/reset_on_expiry"
    if d.get("alignment") == "same_time_inputs":
        sites[OUTPUTS] = "/decision/alignment"
    if "share_calls" in d:
        sites["strategy-call-sharing@1"] = "/decision/share_calls"

    if kind == "handle@1":
        sites["operations@1"] = "/decision/handler"
        if observes(d.get("handler")):
            sites[OBSERVED] = "/decision/inputs/0"
        inputs = d.get("inputs")
        if not isinstance(inputs, list):
            raise Failure("invalid_input", stage="strategy")
        for i, expr in enumerate(inputs):
            history = _visit(expr, ("/decision/inputs", i), sites, history)
    else:
        updates = d.get("updates", [])
        if not isinstance(updates, list):
            raise Failure("invalid_input", stage="strategy")
        for i, row in enumerate(updates):
            if not isinstance(row, list) or len(row) != 3:
                raise Failure("invalid_input", stage="strategy")
            if isinstance(row[1], list) and AMOUNT_STATE not in sites:
                sites[AMOUNT_STATE] = f"/decision/updates/{i}/1"
            history = _visit(row[2], ("/decision/updates", i, 2), sites, history)
        if "outputs" in d:
            sites.setdefault(OUTPUTS, "/decision/outputs")
            outputs = d["outputs"]
            if not isinstance(outputs, list) or not 1 <= len(outputs) <= 32:
                raise Failure("invalid_input", stage="strategy")
            for i, row in enumerate(outputs):
                if not isinstance(row, list) or len(row) != 3:
                    raise Failure("invalid_input", stage="strategy")
                history = _visit(row[2], ("/decision/outputs", i, 2), sites, history)
        history = _visit(d.get("output"), ("/decision/output",), sites, history)
    return Requirements(history, tuple((name, sites[name]) for name in FEATURES if name in sites))


def history_for(strategy: dict | None) -> int:
    return 0 if strategy is None else requirements(strategy).history
