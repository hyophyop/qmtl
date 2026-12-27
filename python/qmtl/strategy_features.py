"""Describe the features of the sent IR and locate the first unmet requirement."""

from dataclasses import dataclass

from qmtl_runtime.requirements import FEATURES as FEATURES, requirements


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


def unsupported(missing: frozenset[str], body: dict) -> Requirement | None:
    if "operations@1" in missing and body["op"] in ("operations", "register_operation"):
        return Requirement("operations@1", None)
    dag = body.get("dag")
    strategy = dag.get("strategy") if isinstance(dag, dict) else None
    if not isinstance(strategy, dict) or strategy.get("ir") != 3:
        return None
    if "strategy@3" in missing:
        return Requirement("strategy@3", "/ir")
    for name, site in requirements(strategy).uses:
        if name in missing:
            return Requirement(name, site)
    return None
