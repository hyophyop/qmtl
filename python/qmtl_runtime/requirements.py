"""Derive closed-bar history from an already checked declaration."""


def history_for(strategy: dict | None) -> int:
    if strategy is None:
        return 0
    decision = strategy["decision"]
    if decision["op"] == "quotes@1":
        return 60
    if decision["op"] not in ("compose@1", "handle@1"):
        return 0

    def counts(t):
        if t[0] in ("rangeTicks@1", "rangeTicks@2"):
            yield t[2]
        for child in t[1:]:
            if isinstance(child, list):
                yield from counts(child)

    expressions = (
        decision["inputs"]
        if decision["op"] == "handle@1"
        else [decision["output"], *(v for _, _, v in decision["updates"])]
    )
    return max((n for e in expressions for n in counts(e)), default=0)
