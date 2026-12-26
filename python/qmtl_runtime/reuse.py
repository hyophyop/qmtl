"""Compare immutable observations without transferring strategy state or funding."""

from .campaign_store import File
from .kernel import Kernel


def observation(file: File, access: dict, owner: str, build: str) -> dict | None:
    evidence = file.evidence
    if evidence["report"]["outcome"] != "candidate":
        return None
    sim = evidence["report"]["simulation"]
    binding = evidence["binding"]
    last = sim["rows"][-1]
    market = binding["load"]["market"]
    positions = dict(last["positions"])
    if market not in positions:
        return None
    permitted = (
        access["read"]
        and access["version"] == binding["revision"]
        and file.custody == owner
        and binding["artifact"] == build
    )
    return {
        "slot": file.slot,
        "graph": binding["graph"],
        "artifact": binding["artifact"],
        "world": binding["world"],
        "domain": binding["execution"],
        "as_of": last["event"]["at"][2],
        "feed": binding["load"]["feed"],
        "market": market,
        "position": positions[market],
        "input": binding["input"],
        "read": permitted,
        "revision": binding["revision"],
        "order": len(sim["rows"]),
    }


def compare(kernel: Kernel, producer: dict, readers: list[tuple[str, dict]]) -> list[dict]:
    decisions = kernel("campaignCompare", producer=producer, readers=[row for _, row in readers])
    return [
        dict(
            run=run,
            snapshot=reader,
            **decision,
            selected=False,
            reason=decision["calculation"]["reason"] or "unverified_savings",
        )
        for (run, reader), decision in zip(readers, decisions, strict=True)
    ]
