"""Alter one observation, population or identity at a time in the M7 comparison."""

import gzip
import json

import pytest

from scripts import recording_cost, repeat_cost
from scripts.repeat_cost import repeated_recordings, repeated_studies
from scripts.verify_product import REVIEW, paired_cost, read, study_tail


@pytest.fixture(scope="module")
def encoded():
    return gzip.decompress((REVIEW / "cost/raw.json.gz").read_bytes())


@pytest.mark.parametrize("group", ["recording", "study"])
@pytest.mark.parametrize("change", ["order", "missing", "load"])
def test_complete_alternating_comparison(encoded, group, change):
    blocks = json.loads(encoded)[group]
    match change:
        case "order":
            blocks["blocks"][0], blocks["blocks"][1] = blocks["blocks"][1], blocks["blocks"][0]
        case "missing":
            blocks["blocks"].pop()
        case "load":
            blocks["blocks"][-1]["load"][-1] = -1
    with pytest.raises(ValueError):
        recording_cost.validate(blocks)


@pytest.mark.parametrize(
    "change", ["events", "frame", "outbound", "counter", "clock", "populations", "revision"]
)
def test_decisions_and_observations_are_bound_to_their_episode(encoded, change):
    recording = json.loads(encoded)["recording"]
    timing = recording["blocks"][1]["timing"]
    path = recording_cost.SPEC["paths"][0]
    samples = timing["samples"]
    case = timing["cases"][path]
    match change:
        case "events":
            case["events"].reverse()
        case "frame":
            case["frames"][0]["extra"] = True
        case "outbound":
            samples[-1][-1] = "0" * 64
        case "counter":
            recording["volumes"]["candidate"][path][-1][-1] += 1
        case "clock":
            samples[0][3] = samples[0][2] - 1
        case "populations":
            samples.pop()
        case "revision":
            for block in recording["blocks"]:
                block["timing"]["revision"] = recording_cost.BEFORE
    with pytest.raises(ValueError):
        recording_cost.recording(recording)


@pytest.mark.parametrize("change", ["body", "artifact", "lookup", "burst", "clock"])
def test_sdk_comparison_requires_payloads_answers_and_all_three_operations(encoded, change):
    raw = json.loads(encoded)["study"]
    measurement = raw["volumes"]["candidate"]
    bursts = raw["blocks"]
    artifacts = {key: v["artifact"] for key, v in raw["volumes"].items()}
    match change:
        case "body":
            measurement["volumes"][-1][0] -= 1
        case "artifact":
            measurement["artifact"] = "0" * 64
        case "lookup":
            bursts[0]["answers"] = "0" * 64
        case "burst":
            bursts[-1]["times"].pop()
        case "clock":
            bursts[1]["times"][0][0] = bursts[0]["times"][-1][1] - 1
    with pytest.raises(ValueError):
        recording_cost.study_cost.compare(raw, artifacts, recording_cost.SPEC["order"])


@pytest.mark.parametrize("field", ["revision", "artifact", "kernel"])
def test_different_installed_build_cannot_inherit_the_comparison(field):
    cost = read(REVIEW / "cost/observed.json")
    version = read(REVIEW / "observed.json")["version"]
    cost["candidate"][field] = "f" * len(cost["candidate"][field])
    with pytest.raises(AssertionError):
        paired_cost(cost, version)


@pytest.mark.parametrize(
    "change",
    ["start", "overlap", "first", "same_project", "scope", "volume", "checks", "burst", "result"],
)
def test_followup_requires_new_complete_runs_against_the_original_builds(change, encoded):
    cost = read(REVIEW / "cost/observed.json")
    initial = json.loads(encoded)["study"]
    samples = json.loads(gzip.decompress((REVIEW / "cost/repeat.json.gz").read_bytes()))
    match change:
        case "start":
            samples.pop()
        case "overlap":
            samples[1] = samples[0]
        case "first":
            samples[0] = initial
        case "same_project":
            # Reusing a pair with fresh clock intervals must not count as a new session.
            samples[1]["volumes"] = samples[0]["volumes"]
            for left, right in zip(samples[0]["blocks"], samples[1]["blocks"], strict=True):
                right["answers"] = left["answers"]
        case "scope":
            samples[0]["volumes"]["candidate"]["artifact"] = cost["base"]["artifact"]
        case "volume":
            cost["study"]["base"]["body"]["total"] += 1
        case "checks":
            cost["study"]["base"]["admissions"]["connections"] -= 1
        case "burst":
            samples[0]["blocks"].pop()
        case "result":
            samples[0]["blocks"][0]["answers"] = "0" * 64
    with pytest.raises(ValueError):
        repeated_studies(samples, cost, initial)


@pytest.mark.parametrize("change", ["short", "first", "eight", "different_group", "clock", "body"])
def test_more_studies_never_reuse_a_project_or_measurement(change, encoded):
    previous = [
        json.loads(encoded)["study"],
        *repeat_cost.read(REVIEW / "cost/repeat.json.gz"),
    ]
    cost = read(REVIEW / "cost/observed.json")
    sessions = repeat_cost.read(REVIEW / "cost/tail.json.gz")

    def repeat_project(source, later):
        # Retain valid fresh clocks and matching responses for the duplicated project.
        later["volumes"] = source["volumes"]
        for old, new in zip(source["blocks"], later["blocks"], strict=True):
            new["answers"] = old["answers"]

    match change:
        case "short":
            sessions.pop()
        case "first":
            repeat_project(previous[0], sessions[8])
        case "eight":
            repeat_project(previous[4], sessions[16])
        case "different_group":
            repeat_project(sessions[1], sessions[21])
        case "clock":
            sessions[8]["blocks"][0]["times"][0][0] = sessions[7]["blocks"][-1]["times"][-1][1]
        case "body":
            sessions[-1]["volumes"]["candidate"]["confirmations"][1][1] += 1
    with pytest.raises(ValueError):
        study_tail(sessions, cost, previous)


@pytest.mark.parametrize("build", ["base", "candidate"])
@pytest.mark.parametrize(
    "change", ["short", "connection", "request", "headers", "body", "overflow", "type"]
)
@pytest.mark.parametrize("link,occupied", [("admissions", "occupied"), ("confirmations", "busy")])
def test_every_read_and_its_http_framing_must_be_present(build, change, link, occupied, encoded):
    proof = json.loads(encoded)["study"]["volumes"][build]
    rows = proof[link]
    full = proof[occupied]
    match change:
        case "short":
            rows.pop()
            full.pop()
        case "connection":
            rows[-1][0] ^= 1
        case "request":
            rows[-1][1] += 1
            full[-1][1] += 1
        case "headers":
            rows[1][2] -= 1
            full[1][2] -= 1
        case "body":
            rows[6][3] += 1
            full[6][3] += 1
        case "overflow":
            full[-1][0] = 0
        case "type":
            full[0][0] = True
    with pytest.raises(ValueError):
        if link == "admissions":
            recording_cost.study_cost.admissions(proof, build)
        else:
            recording_cost.study_cost.volume(proof, proof["artifact"], build)


@pytest.mark.parametrize(
    "change", ["missing", "earlier", "reused", "artifact", "kernel", "order", "host"]
)
def test_extra_recordings_keep_the_original_inputs_and_measure_new_intervals(change, encoded):
    initial = json.loads(encoded)["recording"]
    cost = read(REVIEW / "cost/observed.json")
    sessions = json.loads(gzip.decompress((REVIEW / "cost/dispatch.json.gz").read_bytes()))
    match change:
        case "missing":
            sessions.pop()
        case "earlier":
            sessions[0] = initial
        case "reused":
            sessions[1] = sessions[0]
        case "artifact" | "kernel":
            for block in sessions[0]["blocks"]:
                if block["build"] == "candidate":
                    block["timing"][change] = "0" * 64
        case "order":
            sessions[0]["blocks"].reverse()
        case "host":
            for block in sessions[0]["blocks"]:
                block["timing"]["platform"] = "other"
    with pytest.raises(ValueError):
        repeated_recordings(sessions, cost, initial)


def test_rereading_complete_series_never_starts_another_build_or_overwrites(tmp_path, monkeypatch):
    root = REVIEW / "cost"
    originals = {}
    for name in ("repeat", "dispatch", "raw"):
        file = name + ".json.gz"
        originals[file] = (root / file).read_bytes()
        (tmp_path / file).write_bytes(originals[file])

    def unexpected_capture(*_args):
        pytest.fail("must reuse verified comparisons")

    monkeypatch.setattr(recording_cost, "capture", unexpected_capture)
    results = repeat_cost.comparisons(tmp_path, read(root / "observed.json"), base=tmp_path)
    assert set(results) == {"followup", "dispatch"}
    assert originals == {p.name: p.read_bytes() for p in tmp_path.iterdir()}
