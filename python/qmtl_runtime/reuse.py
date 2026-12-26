"""Compare immutable observations without transferring strategy state or funding."""

from .campaign_store import File
from .kernel import Kernel


def observation(file: File, access: dict, owner: str, build: str) -> dict | None:
    evidence = file.evidence
    if evidence["report"]["outcome"] != "candidate":
        return None
    sim = evidence["report"]["simulation"]
    binding = evidence["binding"]
    quotes = [r["event"] for r in sim["rows"] if r["event"]["type"] == "quote"]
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
        "as_of": sim["rows"][-1]["event"]["at"][2],
        "feed": binding["load"]["feed"],
        "market": binding["load"]["market"],
        "position": quotes[-1]["seq"],
        "input": binding["input"],
        "read": permitted,
        "revision": binding["revision"],
        "order": len(sim["rows"]),
    }


def compare(kernel: Kernel, producer: dict, reader: dict) -> dict:
    same = dict(producer=producer, reader=reader)
    public = kernel("campaignShare", **same, private=False)
    private = kernel("campaignShare", **same, private=True)
    return {
        "calculation": public,
        "strategy_state": private,
        "selected": False,
        "reason": public["reason"] or "unverified_savings",
    }
