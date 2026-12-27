"""Both arms can be ineligible. No median, missing window or partial cost may override a hold."""


import pytest

from scripts.network_adoption import BOUNDS, evaluate, verify_run
from scripts.network_encoding import METHODS, corpus, counters


def reading(cpu):
    return dict(
        commands=1,
        issued=1,
        commands_late=0,
        by_reader={"A": dict(late=0), "B": dict(late=0)},
        decisions_late=0,
        waits=0,
        recovery=0,
        owners=1,
        requests=0,
        ready_peak=0,
        peak_bytes=100,
        cpu_ns=[cpu] * 3,
        misses=0,
        end=0,
    )


def test_off_observe_and_applied_are_charged_once():
    off, watch, candidate = map(reading, [100, 104, 101])

    def check():
        return evaluate("burst-shared", off, watch, candidate, 100)

    result = check()
    assert result["decision"] == "keep" and result["gain"] == -1
    assert result["observation_cpu_ns"] == [4] * 3
    assert result["apply_minus_observe_cpu_ns"] == [-3] * 3
    candidate["cpu_ns"] = [90, 90, 99]
    assert check()["decision"] == "switch" and check()["gain"] == 1
    candidate["by_reader"]["B"]["late"] = 1
    assert check()["decision"] == "reject" and check()["failed"] == ["B"]
    off["commands_late"] = 1
    assert check()["decision"] == "hold" and check()["gain"] is None


@pytest.mark.parametrize(
    "item,value",
    [
        ("issued", 0),
        ("misses", 1),
        ("end", 1),
        ("requests", 1),
        ("ready_peak", BOUNDS["max_ready_waiters"] + 1),
        ("owners", 3),
        ("recovery", 1),
        ("waits", 1),
        ("peak_bytes", BOUNDS["max_process_rss_bytes"] + 1),
        ("cpu_ns", [0, 0, BOUNDS["max_cpu_ns_per_trial"] + 1]),
    ],
)
def test_cheaper_unreconciled_or_unbounded_trial_fails(item, value):
    on = reading(50)
    on[item] = value
    result = evaluate("normal-4", reading(100), None, on, 100)
    assert result["decision"] == "reject" and result["gain"] is None


def test_ready_histogram_and_lifecycle_must_cover_the_work():
    sample = dict(
        method="ready",
        setup_ns=200,
        close_ns=100,
        whole_ns=1300,
        row=dict(base=1, finished=2, lanes={"A": dict(rows=[[]], entries=2)}),
        ready=dict(sizes={"1": 2}, peak=0, commits=2),
    )
    verify_run(sample)
    for key, value in (
        ("setup_ns", 201),
        ("close_ns", 100.0),
        ("method", "off"),
        ("ready", dict(sizes={"1": 1}, peak=0, commits=1)),
        ("ready", dict(sizes={"5": 1}, peak=0, commits=1)),
        ("ready", dict(sizes={"2": 2}, peak=1, commits=1)),
    ):
        with pytest.raises(ValueError):
            verify_run({**sample, key: value})


def test_direct_encoding_skips_only_the_redundant_named_mapping():
    off, direct = [counters(fn, corpus()) for fn in METHODS.values()]
    assert off["mappings"] == 2 and direct["mappings"] == 0
    assert off["shallow_bytes"] > direct["shallow_bytes"] == 0
    for key in ("stored_bytes", "sha256"):
        assert off[key] == direct[key]
