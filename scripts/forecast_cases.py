"""Public experiment inputs independent of either SDK or the kernel implementation."""

from __future__ import annotations

from copy import deepcopy
from hashlib import sha256
import json

from .dispatch_cases import case

DATA, WANT = case("forecast")
DENIED = dict(WANT["blocked"])
HELD = dict(WANT["plans"])


def digest(value) -> str:
    raw = json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return sha256(raw.encode()).hexdigest()


def training(revised=False):
    sample = deepcopy({**DATA["series"], **DATA["fit"]})
    if revised:
        new = DATA["correction"]
        sample["version"] = new["version"]
        sample["quotes"][new["quote"][0] - 1] = new["quote"].copy()
    return sample


def decision(model, *, version=1):
    return deepcopy({**DATA["series"], **DATA["forecast"], "version": version, "model": model})


def grading(prediction, *, version=1):
    return deepcopy({**DATA["series"], **DATA["grade"], "version": version, "prediction": prediction})


def spread_case(model, spread):
    sample = decision(model)
    # Keep the same immutable series. Reserve sequence 12 for the grade.
    steps = spread + 1
    sample["quote"][0] += steps
    for n in (1, 2, 3):
        sample["quote"][n] += steps * 50
    sample["quote"][5] = sample["quote"][4] + spread
    sample["cut_ms"] += steps * 50
    sample["account"]["observed_ms"] += steps * 50
    sample["policy"]["order"]["expires_ms"] += steps * 50
    del sample["account"]["orders"]["standing"]
    return sample


def plans(model):
    def change_order(**changes):
        sample = decision(model)
        sample["account"]["orders"]["standing"].update(changes)
        return sample

    missing = decision(model)
    del missing["policy"]["size"], missing["account"]["orders"]["standing"]
    mixed = change_order(lots=1)
    mixed["account"]["orders"]["fills"] += 1
    met = decision(model)
    met["account"]["position"]["lots"] = 8
    del met["account"]["orders"]["standing"]
    hold = spread_case(model, 3)
    hold["account"]["orders"]["standing"] = change_order(status="unknown")["account"]["orders"][
        "standing"
    ]
    return {
        "no_size": missing,
        "unknown_order": change_order(status="unknown"),
        "opposite": change_order(side="sell"),
        "expired_unconfirmed": change_order(expires_ms=DATA["forecast"]["cut_ms"]),
        "different_fill_cut": mixed,
        "fully_covered": change_order(lots=5),
        "excess": change_order(lots=6),
        "different_terms": change_order(ticks=101),
        "at_target": met,
        "uncertain_hold": hold,
    }


def after_fill(model):
    new = decision(model)
    state = new["account"]
    state["position"].update(lots=4, fills=6)
    state["orders"]["fills"] = 6
    state["orders"]["standing"]["lots"] = 1
    return new


def before_receipt(model, forecast):
    for expression in DATA["delayed"]:
        yield "direct_or_nested_label", {**training(), "feature": expression}
    yield "training_before_575", {**training(), "completed_ms": 574}
    yield "cut_at_target", {**decision(model), "cut_ms": 650}
    bad = decision(model)
    bad["policy"]["order"]["kind"] = "market"
    yield "order_type", bad
    bad = decision(model)
    bad["policy"]["order"]["ticks"] = 0
    yield "nonpositive_limit", bad
    yield "early_grade", {**grading(forecast), "cut_ms": 654}
    late = decision(model)
    late["account"]["observed_ms"] = 611
    yield "unavailable_account", late
    late = decision(model)
    late["quote"][3] = 611
    yield "unavailable_quote", late
    late = training()
    late["quotes"][0][3] = 150
    yield "unapplied_training_origin", late
    bad = decision(model)
    bad["policy"]["decrease_bps"] = 6500
    yield "invalid_thresholds", bad
    bad = decision(model)
    bad["policy"]["order"]["expires_ms"] = bad["cut_ms"]
    yield "stale_limit", bad


def after_receipt(model, forecast, late):
    def unknown(ref):
        return dict(ref, digest="0" * 64)

    yield "wrong_model_digest", decision(unknown(model))
    yield "model_finished_after_cut", decision(late)
    yield "different_edition", decision(model, version=2)
    bad = training()
    bad["quotes"][1] = DATA["correction"]["quote"].copy()
    yield "changed_quote_same_version", bad
    yield "unseen_feature", spread_case(model, 5)
    wrong = grading(forecast)
    wrong["quote"][0] += 1
    yield "wrong_grade_target", wrong
    yield "wrong_prediction_digest", grading(unknown(forecast))
    wrong = spread_case(model, 6)
    wrong["quote"][1] += 1
    yield "different_grid", wrong


def primary_results():
    data = DATA["fit"]
    fit = {k: data[k] for k in ("method", "feature", "completed_ms", "horizon_ms")}
    fit.update({k: WANT[k] for k in ("labels", "buckets", "last_available_ms")})
    sample = DATA["forecast"]
    forecast = dict(
        origin=sample["quote"][0],
        cut_ms=sample["cut_ms"],
        target_ms=WANT["grade"]["target_ms"],
        feature_ticks=1,
        reason=None,
        **{k: WANT[k] for k in ("score", "direction", "target", "intent", "proposal")},
    )
    return {"fit": fit, "forecast": forecast, "grade": WANT["grade"]}


def check_chain(chain, artifact):
    reference = None
    for stage, make in (("fit", training), ("forecast", decision), ("grade", grading)):
        sample = make(reference) if reference else make()
        receipt = chain[stage]["receipt"]
        progress = chain[stage]["progress"]
        trace = progress["trace"]
        binding = trace["binding"]
        assert trace["input"] == sample
        assert binding == dict(
            artifact=artifact,
            project=receipt["project"],
            subject=binding["subject"],
            world="research",
            run=receipt["run"],
            plan=receipt["plan"],
        )
        assert binding["subject"] == chain["fit"]["progress"]["trace"]["binding"]["subject"]
        plan = {k: sample[k] for k in ("kind", "ir", "market", "series", "version")}
        if stage == "forecast":
            plan["model"] = reference
        elif stage == "grade":
            plan["prediction"] = reference
        plan["input"] = digest(sample)
        assert receipt["plan"] == plan and receipt["graph"] == digest(plan)
        request = trace["request"]
        assert request["run"] == receipt["run"] and request["artifact"] == artifact
        assert 0 < request["accepted_ns"] <= request["durable_ns"]
        assert trace["current_artifact"] == artifact
        assert receipt["artifact"] == artifact and receipt["action"] == stage
        assert receipt["accepted"] and progress["complete"] and progress["state"] == "complete"
        assert progress["trading"] is False and progress["orders"] == []
        result = progress["result"]
        assert result == primary_results()[stage], (stage, result)
        reference = progress["reference"]
        assert reference == dict(
            run=receipt["run"], digest=digest(dict(binding=binding, result=result))
        )
        grant = chain[stage]["grant"]
        assert grant["read"] is True and grant["trade"] is False
        assert grant["action"] == "lookup" and grant["world"] == receipt["world"] == "research"
        assert grant["domain"] == "research_data" and grant["version"] > 0
    assert len({value["receipt"]["run"] for value in chain.values()}) == 3
