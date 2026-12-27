"""Drive the unpacked Python and Rust authors with a separate local operator."""

import json
import shutil
import time

from .campaign_cases import review
from .campaign_checks import operator_review
from .market_cases import DATA, WANT, sample
from .sdk_conformance import ROOT, Installed, control, emit, external


def market_review_checks(install: Installed):
    py = [install.tools / "python", "market_review.py"]
    rs = [install.tools / "qmtl-market-review"]
    shutil.copy2(ROOT / "examples/python/market_review.py", install.root / py[-1])
    tape = install.root / "pair.json"
    tape.write_text(json.dumps(sample()["recording"]))
    for cmd in (py, rs):
        assert install.invoke([*cmd, "-", "declare", "-", "-"]) == sample()["strategy"]
    rows = []
    for writer, reader, role in ((py, rs, "dag"), (rs, py, "world")):
        key = f"pair_{role}"
        with external(install, key) as (profile, path):

            def invoke(cmd, action, suffix=""):
                return install.invoke([*cmd, profile, action, tape, key + suffix])

            def decide(current, action, *, expect=None, **changes):
                request = review(current, action, key + action, **changes)
                result = operator_review(install, path, request, expect=expect)
                if not expect:
                    assert result == operator_review(install, path, request)

            ready = invoke(writer, "ready")
            assert ready == invoke(reader, "ready")
            assert ready["review_capabilities"] == [name for name, _ in WANT["ports"]]
            assert ready["warmup_for"] == WANT["ready"]["warmup_for"]
            plan = invoke(writer, "explain")
            assert plan["history"] == WANT["ready"]["history"]
            assert [[c["capability"], c["port"]] for c in plan["review"]] == WANT["ports"]
            evaluation = invoke(writer, "evaluate", "eval")
            simulation = invoke(reader, "simulate", "sim")
            draft = invoke(writer, "campaign")
            for answer in (evaluation, simulation, draft):
                assert answer["receipt"]["graph"] == plan["graph"]
                assert answer["progress"]["rows"] == draft["progress"]["rows"]
                assert not answer["summary"]["live"]
                for field, value in WANT["summary"].items():
                    assert answer["summary"][field] == value
            rows.append(draft["progress"]["rows"])
            assert draft["progress"]["first_difference"] is None
            assert evaluation["summary"]["hypothetical"] == len(WANT["orders"])
            assert simulation["progress"]["orders"] == WANT["orders"]
            assert draft["progress"]["simulation"]["orders"] == WANT["orders"]
            assert draft["progress"]["state"] == "candidate" and not draft["progress"]["orders"]
            decide(draft, "activate", expect="missing_approval")
            decide(
                draft,
                "approve",
                account=DATA["account"],
                maximum=WANT["peak"],
                expires=time.time_ns() + 300_000_000_000,
            )
            approved = invoke(reader, "lookup")
            assert not approved["progress"]["allowed"] and not approved["progress"]["posted"]
            decide(approved, "activate")
            control(path, "hold_stage", service="dag", stage="first_record")
            first = invoke(writer, "resume")
            assert first["progress"]["posted"] == WANT["postings"][:2]
            assert first["progress"]["account"]["summary"] == WANT["first_record"]
            control(path, "crash", service=role)
            control(path, "start", service=role)
            control(path, "hold_stage", service="dag", stage=None)
            lost = invoke(reader, "lookup")
            assert lost["progress"]["state"] == "recheck_required"
            assert not lost["progress"]["allowed"] and not lost["progress"]["verified"]
            checked = invoke(reader, "resume")
            assert checked["progress"]["verified"] and not checked["progress"]["allowed"]
            assert checked["progress"]["posted"] == first["progress"]["posted"]
            decide(checked, "recheck")
            final = invoke(reader, "resume")
            actual = final["progress"]
            assert actual["complete"] and not actual["trade"]
            assert actual["orders"] == WANT["orders"] and actual["posted"] == WANT["postings"]
            assert actual["account"]["summary"] == WANT["account"]
            assert final["summary"]["recording"]["confirmed_slot_net"] is None
            assert final["summary"]["recording"]["exclusion_estimate"] is None
            assert actual["account"]["ledger"]["cash_available"] == WANT["cash_available"]
            assert actual["applied_positions"] == WANT["last"]
            assert final["receipt"] == draft["receipt"]
            assert invoke(writer, "resume") == final

    assert rows[0] == rows[1]
    capabilities = [c for c, _ in WANT["ports"] if c != "partial_quotes"]
    options = ["--review-capabilities", *capabilities]
    with external(install, "partial", options=options) as (profile, _):
        for cmd in (py, rs):
            error = install.invoke([*cmd, profile, "explain", tape, "denied"])
            assert error == {
                "error": "unsupported_capability",
                "context": {"capability": "partial_quotes", "port": "output.partial"},
            }
    emit(
        stage="market_review",
        inputs=len(rows[0]),
        first_difference=None,
        recoveries=2,
        orders=len(WANT["orders"]),
        fills=WANT["new_fills"],
        trade=False,
    )
