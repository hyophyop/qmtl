"""Reproduce all three research requests using only installed clients."""

from __future__ import annotations

from .dispatch_cases import case
from .forecast_cases import (
    DATA,
    WANT,
    DENIED,
    HELD,
    training,
    decision,
    grading,
    plans,
    spread_case,
    before_receipt,
    after_receipt,
    after_fill,
    check_chain,
)
from .sdk_conformance import emit


def typed(install, sdk, path, target):
    command = (
        [install.tools / "python", "forecast.py"]
        if sdk == "qmtl"
        else [install.tools / "qmtl-forecast"]
    )
    trail = install.invoke([*command, path, target])
    artifact = trail["fit"]["receipt"]["artifact"]
    check_chain(trail, artifact)
    emit(stage="typed_forecast", sdk=sdk, path=path, artifact=artifact, chain=trail)


def exercise(client, ready):
    assert "forecast@1" in ready["features"]
    assert all(ready["actions"][action] == "ready" for action in ("fit", "forecast", "grade"))
    assert ready["forecast"]["trade"] is False
    assert ready["forecast"]["max_quotes"] == 256

    def submit(key, sample, expected=None):
        response = client.call("submit", request_id="study-" + key, dag=sample, expect=expected)
        if expected:
            return response
        assert response["receipt"]["action"] == sample["kind"]
        assert response["receipt"]["artifact"] == ready["artifact"]
        assert response["grant"]["trade"] is False and response["grant"]["read"] is True
        progress = response["progress"]
        assert progress["trading"] is False and progress["orders"] == []
        return progress

    def complete(key, sample):
        progress = submit(key, sample)
        assert progress["state"] == "complete" and progress["complete"], progress
        return progress

    # The same unclaimed key can be corrected in either installed SDK.
    ports, locations = case("forecast_ports")
    for expr, port in zip(ports["expressions"], locations["ports"], strict=True):
        refusal = submit("ports", {**training(), "feature": expr}, locations["error"])
        assert refusal["context"] == {"source": locations["source"], "port": port}
    client.call("lookup", request_id="study-ports", expect="not_found")
    permitted = complete("ports", {**training(), "feature": ports["legal"]})
    accepted = complete("nested", decision(permitted["reference"]))
    assert accepted["result"]["score"]["rate"] == locations["legal_rate"]

    model = complete("fit", training())["reference"]
    forecast = complete("forecast", decision(model))["reference"]
    complete("grade", grading(forecast))
    assert complete("fit", training())["reference"] == model
    submit("fit", training(revised=True), "request_conflict")
    late = complete("late", {**training(), "completed_ms": 611})["reference"]

    failures = []
    for n, (name, sample) in enumerate(before_receipt(model, forecast)):
        key = f"reject-{n}"
        result = submit(key, sample, DENIED[name])
        assert result["stage"] and result["next"]
        client.call("lookup", request_id="study-" + key, expect="not_found")
        failures.append([name, "before", result["stage"], result["error"]])
    for n, (name, sample) in enumerate(after_receipt(model, forecast, late)):
        key = f"blocked-{n}"
        held = submit(key, sample)
        assert held["complete"] is False and held["state"] == DENIED[name], (name, held)
        assert held["stage"] and held["next"] and "reference" not in held and "result" not in held
        assert client.call("lookup", request_id="study-" + key)["progress"] == held
        failures.append([name, "after", held["stage"], held["state"]])

    def predict(key, sample):
        return complete(key, sample)["result"]

    outcomes = []
    for index, (spread, probability, direction, target, side, lots) in enumerate(
        WANT["by_spread_without_orders"]
    ):
        sample = spread_case(model, spread)
        result = predict(f"spread-{index}", sample)
        assert result["score"]["rate"] == probability
        assert result["direction"] == direction and result["target"] == target
        expected = dict(sample["policy"]["order"], side=side, lots=lots) if lots else None
        assert result["intent"] == result["proposal"] == expected
        assert result["reason"] == ("hold" if not lots else None)
        sent = result["proposal"]
        outcomes.append(
            [
                result["feature_ticks"],
                result["score"]["rate"],
                result["direction"],
                result["target"],
                sent["side"] if sent else None,
                sent["lots"] if sent else 0,
            ]
        )
    ties = []
    for i, (floor, lower, upper, expected) in enumerate(DATA["threshold_ties"]):
        sample = spread_case(model, 3)
        sample["policy"].update(flatten_bps=floor, decrease_bps=lower, increase_bps=upper)
        result = predict(f"threshold-{i}", sample)
        assert result["direction"] == expected
        ties.append(result["direction"])
    blocked = {}
    for name, sample in plans(model).items():
        result = predict(name, sample)
        assert result["proposal"] is None and result["reason"] == HELD[name], (name, result)
        if name == "different_fill_cut":
            assert result["intent"] is None and result["target"] is None
        if name in ("fully_covered", "opposite", "excess", "different_terms"):
            assert result["intent"] == WANT["intent"]
        blocked[name] = result["reason"]
    assert blocked == HELD
    later = predict("partial", after_fill(model))
    assert later["intent"]["lots"] == WANT["after_one_fill"]["intent"]
    assert later["proposal"] == WANT["proposal"]

    revised = complete("revised", training(revised=True))["reference"]
    version = DATA["correction"]["version"]
    update = complete("correction", decision(revised, version=version))
    amended = complete("corrected-grade", grading(update["reference"], version=version))
    assert model["digest"] != revised["digest"] and forecast["digest"] != update["reference"]["digest"]
    new = update["result"]
    assert new["proposal"] is None and new["reason"] == "reconciliation_required"
    corrected = dict(
        direction=new["direction"],
        rate=new["score"]["rate"],
        target=new["target"],
        brier=amended["result"]["brier"],
    )
    assert corrected == WANT["corrected"]
    return dict(
        chain=inspect(client, ready["artifact"]),
        blocked=blocked,
        corrected=corrected,
        directions=outcomes,
        ties=ties,
        failures=failures,
        partial=later["proposal"],
    )


def inspect(client, artifact):
    chain = {
        kind: client.call("trace", request_id="study-" + kind) for kind in ("fit", "forecast", "grade")
    }
    check_chain(chain, artifact)
    return chain


def restarted(client, mode, artifact, previous):
    after = inspect(client, artifact)
    assert after == previous["chain"]
    for report in after.values():
        receipt = report["receipt"]
        old = client.call("resume", run=receipt["run"])
        assert old["receipt"] == receipt
        assert old["progress"] == {k: v for k, v in report["progress"].items() if k != "trace"}
    checks = dict(artifact=artifact, restart=True, **previous)
    verify(checks, artifact)
    emit(stage="forecast", sdk=client.sdk, mode=mode, **checks)
    return {key: value for key, value in checks.items() if key != "chain"}


def verify(evidence, artifact):
    assert evidence["artifact"] == artifact and evidence["restart"]
    check_chain(evidence["chain"], artifact)
    assert evidence["corrected"] == WANT["corrected"]
    assert evidence["blocked"] == HELD
    assert evidence["directions"] == WANT["by_spread_without_orders"]
    assert evidence["ties"] == [row[-1] for row in DATA["threshold_ties"]]
    assert evidence["partial"] == WANT["proposal"]
    ref = {"run": "a" * 32, "digest": "1" * 64}
    expected = [
        [name, where, DENIED[name]]
        for where, trials in (
            ("before", before_receipt(ref, ref)),
            ("after", after_receipt(ref, ref, ref)),
        )
        for name, _ in trials
    ]
    assert {row[0] for row in expected} == set(DENIED)
    assert all(stage for _, _, stage, _ in evidence["failures"])
    assert [[n, pos, code] for n, pos, _, code in evidence["failures"]] == expected
