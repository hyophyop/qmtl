"""Describe the features of the sent IR and locate the first unmet requirement."""

from dataclasses import dataclass

from qmtl_runtime.transport import Failure

# Negotiation order is independent of traversal and advertisement order.
FEATURES = (
    "strategy@3",
    "strategy-events@1",
    "strategy-reactions@1",
    "operations@1",
    "strategy-call-sharing@1",
    "strategy-bar-age@1",
)
_TERMS = {
    "is_fill": "strategy-reactions@1",
    "op": "operations@1",
    "rangeTicks@2": "strategy-bar-age@1",
}


@dataclass(frozen=True, slots=True)
class Requirement:
    feature: str
    consumer: str | None

    @property
    def stage(self):
        return "operation" if self.feature == "operations@1" else "strategy"

    @property
    def context(self):
        if self.consumer is None:
            return {"port": self.feature}
        return {"port": self.feature, "consumer": self.consumer}


def _visit(expr, path, sites, depth=0):
    if depth > 32 or not isinstance(expr, list) or not expr or not isinstance(expr[0], str):
        raise Failure("invalid_input", stage="strategy")
    tag = expr[0]
    if feature := _TERMS.get(tag):
        sites.setdefault(feature, path)
    # A registration spec is metadata. Only the argument can contain another expression.
    start = 2 if tag == "op" else 1
    for i in range(start, len(expr)):
        if isinstance(expr[i], list):
            _visit(expr[i], f"{path}/{i}", sites, depth + 1)


def required(strategy: dict) -> tuple[Requirement, ...]:
    if strategy.get("ir") == 2:
        return (Requirement("strategy@2", "/ir"),)
    if strategy.get("ir") != 3:
        return ()
    d = strategy.get("decision")
    if not isinstance(d, dict):
        raise Failure("invalid_input", stage="strategy")
    kind = d.get("op")
    sites = {"strategy@3": "/ir"}
    if kind in ("on_close@1", "on_either@1"):
        sites["strategy-events@1"] = "/decision/op"
    if "reset_on_expiry" in d:
        sites["strategy-reactions@1"] = "/decision/reset_on_expiry"
    if "share_calls" in d:
        sites["strategy-call-sharing@1"] = "/decision/share_calls"
    if kind == "handle@1":
        sites["operations@1"] = "/decision/handler"
        inputs = d.get("inputs")
        if not isinstance(inputs, list):
            raise Failure("invalid_input", stage="strategy")
        for i, expr in enumerate(inputs):
            _visit(expr, f"/decision/inputs/{i}", sites)
    else:
        updates = d.get("updates", [])
        if not isinstance(updates, list):
            raise Failure("invalid_input", stage="strategy")
        for i, row in enumerate(updates):
            if not isinstance(row, list) or len(row) != 3:
                raise Failure("invalid_input", stage="strategy")
            _visit(row[2], f"/decision/updates/{i}/2", sites)
        _visit(d.get("output"), "/decision/output", sites)
    return tuple(Requirement(name, sites[name]) for name in FEATURES if name in sites)


def unsupported(missing: frozenset[str], body: dict) -> Requirement | None:
    if "operations@1" in missing and body["op"] in ("operations", "register_operation"):
        return Requirement("operations@1", None)
    dag = body.get("dag")
    strategy = dag.get("strategy") if isinstance(dag, dict) else None
    if not isinstance(strategy, dict) or strategy.get("ir") != 3:
        return None
    return next((use for use in required(strategy) if use.feature in missing), None)
