"""Independent checks of the optional recording policy. All clocks are input data."""

from copy import deepcopy
from fractions import Fraction
from itertools import product

import pytest

from qmtl_runtime.kernel import Kernel
from qmtl_runtime.transport import Failure, encode
from scripts.dispatch_cases import case

DATA, WANT = case("maximum_diversification")
SAMPLE = DATA["sample"]
SCALE = 10**12


@pytest.fixture
def assess(kernel_path):
    with Kernel(kernel_path) as kernel:

        def read(**changes):
            return kernel("diversification", **(SAMPLE | changes))

        yield read


def three(result, expected, weights):
    assert result["status"] == "optimal"
    assert result["trade"] is False and result["fallback"] is None and result["reason"] is None
    assert result["limits"] == expected["limits"]
    assert result["turnover"] == expected["turnover"]
    assert result["previous"] == SAMPLE["previous"]
    assert result["estimator"] == "sample@1" and result["objective"] == "mdp@1"
    assert result["owners"] == ["A", "B", "C"]
    assert result["window"] == [0, 120] and result["source"] == 8 and result["policy"] == 2
    assert sum(weights) == 1 and min(weights) >= 0
    for key in ("continuous", "assigned"):
        row = result[key]
        for seen, weight in zip(row["weights_e12"], weights, strict=True):
            assert abs(seen - weight * SCALE) <= WANT["max_weight_error_e12"]
        assert row["variance_e12"] == int(Fraction(*expected["variance"]) * SCALE)
        assert row["concentration_e12"] == int(sum(x * x for x in weights) * SCALE)
        assert float(Fraction(*expected["dr_squared"])) == pytest.approx(
            (row["dr_e12"] / SCALE) ** 2, abs=1e-10
        )
        assert row["risk_e12"] ** 2 <= Fraction(*expected["variance"]) * SCALE**2
        assert (row["risk_e12"] + 1) ** 2 > Fraction(*expected["variance"]) * SCALE**2


def test_exact_correlation_and_constrained_ratio(assess):
    weights = [Fraction(*w) for w in WANT["weights"]]
    first = assess()
    three(first, WANT, weights)
    cap = WANT["capped"]
    capped = assess(caps=[1050, 1050, cap["cap_C"]])
    three(capped, cap, [Fraction(3, 10), Fraction(3, 10), Fraction(4, 10)])
    assert assess(turnover=70)["limits"] == cap["limits"]
    assert assess(turnover=0)["limits"] == WANT["zero_turnover"]
    assert assess(groups=[DATA["group"]])["limits"] == WANT["group_limits"]
    assert assess(previous=[3, 3, 4], turnover=10, caps=[10] * 3)["limits"] == WANT["ten_units"]


def test_independent_risk_search_and_stable_ties(assess):
    # Grid 210 contains both 35ths and tenths. The equal-sigma numerator is
    # constant. Compare integer quadratic forms, independent of the solver.
    def risk(a, b, c):
        return 10 * (a * a + b * b + c * c) + 18 * a * b + 2 * (a + b) * c

    for cap in (210, 84):
        choices = ((a, 210 - a - c, c) for a, c in product(range(211), range(cap + 1)) if a + c <= 210)
        best = min(choices, key=lambda w: risk(*w))
        result = assess(caps=[1050, 1050, cap * 5])
        assert [5 * w for w in best] == result["limits"]
        assert risk(*best) < risk(70, 70, 70)
    rotated = [2, 1, 0]
    reverse = assess(
        owners=["C", "B", "A"],
        previous=[4, 3, 3],
        caps=[10] * 3,
        series=[SAMPLE["series"][i] for i in rotated],
    )
    assert reverse["limits"] == WANT["ten_units"][::-1]


def pair():
    return dict(
        owners=["A", "B"], previous=[525, 525], caps=[1050, 1050], series=deepcopy(SAMPLE["series"][:2])
    )


def test_income_cannot_replace_risk_or_become_a_ledger_posting(assess):
    options = pair()
    for row in options["series"][0]["periods"]:
        row[3] = 105 + 2 * (row[3] - 5)
    result = assess(**options)
    assert result["limits"] == WANT["double_A_with_B"]
    options = pair()
    for row in options["series"][1]["periods"]:
        row[3] = 10 - row[3]
    negative = assess(**options)
    assert negative["limits"] == [525, 525]
    assert (negative["continuous"]["dr_e12"] / SCALE) ** 2 == pytest.approx(
        float(Fraction(*WANT["negative_AB_dr_squared"])), abs=1e-9
    )


@pytest.mark.parametrize("variant", sorted(set(WANT["hold"]) - {"fallback"}))
def test_invalid_evidence_preserves_limits(assess, variant):
    problem = deepcopy(SAMPLE)
    rows = problem["series"][1]["periods"]
    match variant:
        case "missing":
            rows.pop(2)
        case "misaligned":
            rows[1][0] += 1
        case "short":
            for history in problem["series"]:
                del history["periods"][3:]
        case "stale":
            problem["cut"] += 1
        case "future":
            rows[-1][2] = problem["cut"] + 1
        case "zero":
            for row in rows:
                row[3] = 5
        case "duplicate":
            problem["series"][1]["periods"] = problem["series"][0]["periods"]
        case "caps":
            problem["caps"] = [300] * 3
        case "risk":
            problem["risk_bps"] = 0
        case "simulated":
            problem["series"][0]["source"] = "simulation"
        case "currency":
            problem["series"][0]["currency"] = "EUR"
        case "capital":
            problem["series"][0]["capital"] += 1
        case "cost":
            rows[0][4] += 48
        case _:
            raise AssertionError(variant)
    held = assess(**problem)
    assert held["status"] == "held" and held["reason"] == WANT["hold"][variant]
    assert held["fallback"] == WANT["hold"]["fallback"] and held["trade"] is False
    assert held["limits"] == held["previous"] == problem["previous"]
    assert held["assigned"] is None and held["continuous"] is None
    assert held["turnover"] == 0


def cycle(ident="P", sample=SAMPLE, version=7, account_version=11):
    ref = {k: sample[k] for k in DATA["plan"]["binding"]}
    budget = sum(sample["previous"])
    common = dict(id=ident, target=budget, allocation_version=version, account_version=account_version)
    return (
        dict(common, kind="plan", sample=sample),
        dict(common, kind="approve", binding=ref, maximum=budget),
        dict(common, kind="apply", binding=ref),
    )


def recorded(engine, *events, **options):
    return engine("allocationSeries", plan=DATA["plan"] | options, events=events)["frames"]


def test_no_policy_shortcut_or_detached_approval(engine):
    proposal, approval, apply = cycle()
    with pytest.raises(Failure, match="missing_approval"):
        recorded(engine, proposal, apply)
    with pytest.raises(Failure, match="outside_approval"):
        recorded(engine, proposal, approval | dict(maximum=1049))
    with pytest.raises(Failure, match="version_conflict"):
        recorded(engine, proposal, approval, dict(kind="cancel"), apply)
    with pytest.raises(Failure, match="request_conflict"):
        recorded(engine, proposal, proposal | dict(sample=SAMPLE | dict(turnover=40)))
    with pytest.raises(Failure, match="obligation_mismatch"):
        recorded(engine, *cycle(sample=SAMPLE | dict(previous=[351, 349, 350])))
    with pytest.raises(Failure, match="target_mismatch"):
        recorded(engine, proposal | dict(target=1049))
    with pytest.raises(Failure, match="incompatible_schema"):
        recorded(engine, proposal, initial_limits=[349] * 3)
    with pytest.raises(Failure, match="unsupported_schema"):
        recorded(engine, proposal, operation="allocation@1")
    with pytest.raises(Failure, match="unsupported_schema"):
        recorded(engine, *cycle(sample=SAMPLE | dict(objective="best_return")))
    with pytest.raises(Failure, match="incompatible_schema"):
        recorded(engine, *cycle(sample=SAMPLE | dict(policy=1)))
    with pytest.raises(Failure, match="invalid_scope"):
        recorded(engine, *cycle(sample=SAMPLE | dict(groups=[[["A", "outside"], 450]])))


def test_bad_new_evidence_blocks_prior_uninstalled_authorization(engine):
    plan, approve, old = cycle()
    hold, attempt, apply = cycle("S", SAMPLE | dict(source_revision=9, cut=126))
    before = [plan, approve, hold]
    frozen = recorded(engine, *before)[-1]
    assert frozen["result"] == "held" and frozen["proposal"]["reason"] == "stale_input"
    assert frozen["receipt"] is None and frozen["installed_limits"] == [350] * 3
    assert frozen["summary"] == [7, 1050, 0, 320, 730, 0]
    for event in (attempt, apply):
        with pytest.raises(Failure, match="outside_approval"):
            recorded(engine, *before, event)
    with pytest.raises(Failure, match="stale_input"):
        recorded(engine, *before, old)
    repaired = cycle("R", SAMPLE | dict(source_revision=10, cut=126, ttl=6))
    assert recorded(engine, *before, *repaired)[-1]["installed_limits"] == WANT["limits"]


@pytest.mark.parametrize("mode", ["pseudo-distributed", "distributed"])
def test_approved_sleeves_survive_restart_and_replay_without_releasing_an_order(
    tmp_path, kernel_path, mode
):
    from qmtl_runtime.deployment import Deployment

    with Deployment(tmp_path, kernel_path, mode=mode, diagnostics=True) as owner:

        def operate(action, **extra):
            return owner.operate("world", dict(op="portfolio", action=action, **extra))

        def submit(**extra):
            return operate("allocation", account="desk", **extra)

        def record(key, event, **extra):
            return submit(request=key, event=event, **extra)

        preview = operate("diversification", input=SAMPLE)
        assert preview["trial"] and not preview["trade"]
        p, approve, apply = cycle()
        draft = record("start", p, plan=DATA["plan"])["frame"]
        assert draft["installed_limits"] == [350] * 3
        assert draft["proposal"] == preview["result"] | {"id": "P", "target": 1050}
        authorized = record("approve", approve)
        owner.stop("world", crash=True)
        owner.start("world")
        assert submit() == authorized | {"cache": "replay"}
        first = record("install", apply)["frame"]
        assert first["installed_limits"] == WANT["limits"]
        assert first["summary"] == [8, 1050, 0, 320, 730, 0]
        assert first["excess"] == [50, 0, 0] and not first["trade"]
        assert first["receipt"]["id"] == "P" and first["account_version"] == 12
        # A cancellation request cannot free capital. A partial fill changes
        # its representation, not its owner. Only confirmation releases the rest.
        cancel = record("withdraw", dict(kind="cancel"))["frame"]
        assert cancel["excess"] == [50, 0, 0]
        fill = dict(kind="trade", id="fill", size=15)
        trade = record("fill", fill)["frame"]
        assert trade["summary"][2:4] == [15, 305] and trade["excess"] == [50, 0, 0]
        assert record("again", fill)["frame"]["result"] == "duplicate"
        restored = record("confirmed", dict(kind="confirm", cumulative=15))["frame"]
        assert restored["excess"] == [0, 0, 0]
        assert restored["summary"][2:4] == [15, 0]
        assert restored["account_version"] == 15
        q = SAMPLE | dict(source_revision=9, caps=[1050, 1050, 420], previous=WANT["limits"])
        for key, event in zip(("next", "approved_Q", "applied_Q"), cycle("Q", q, 8, 15), strict=True):
            last = record(key, event)["frame"]
        assert last["installed_limits"] == WANT["capped"]["limits"]
        assert last["summary"] == [9, 1050, 15, 0, 1035, 0]
        owner.stop("world", crash=True)
        owner.start("world")
        repeated = record("install", apply)
        assert repeated["original"] == first and repeated["frame"] == last
        again = record("apply_P", apply)["frame"]
        assert again["installed_limits"] == last["installed_limits"]
        assert again["receipt"] == first["receipt"] and again["summary"] == last["summary"]


def test_forward_seal_and_independent_exclusion_replays(engine):
    from scripts.diversification_comparison import compare

    sealed, expected = case("diversification_forward")
    assert sealed["contract"].startswith("913fffc5")
    state = int(sealed["contract"][:8], 16)
    for period in sealed["quotes"]:
        for index, quote in enumerate(period):
            state = (1664525 * state + 1013904223) % 2**32
            assert quote == (950 + state % 101 if index % 2 == 0 else 940 + state % 151)
    assert compare(engine) == expected


def test_multiple_overlapping_caps_and_previous_limits(assess):
    # The optimum has A+C and B+C both tight. Multiple copies of one
    # constraint or one binding cut in another order cannot change it.
    caps = [[["A", "C"], 700], [["B", "C"], 700]]
    for groups in [caps, caps[::-1], caps * 2]:
        constrained = assess(groups=groups, previous=[310, 360, 380], turnover=40)
        assert constrained["limits"] == [350] * 3 and constrained["turnover"] == 40
        assert assess(groups=groups, previous=[310, 360, 380], turnover=39)["reason"] == "infeasible"
    assert assess(groups=[[["A", "B"], 400], [["B", "C"], 400]])["reason"] == "infeasible"


def test_flat_and_nearly_singular_are_not_independence(assess):
    options = pair()
    for i, row in enumerate(options["series"][0]["periods"]):
        row[3] *= 10**8
        options["series"][1]["periods"][i][3] = row[3] + (i == 3)
    result = assess(**options)
    assert result["reason"] == "unstable_covariance"
    assert result["limits"] == [525] * 2


def test_public_dates_and_schema_are_checked_before_optimization(assess):
    with pytest.raises(Failure, match="unsupported_schema"):
        assess(estimator="estimated_elsewhere")
    with pytest.raises(Failure, match="incompatible_schema"):
        assess(owners=["A", "B", "B"])
    with pytest.raises(Failure, match="incompatible_schema"):
        assess(source_revision=0)
    assert assess(series=SAMPLE["series"][:-1])["reason"] == "missing_input"
    assert assess(series=SAMPLE["series"][::-1])["reason"] == "invalid_scope"
    assert assess(window=[0, 121])["reason"] == "unaligned_period"
    assert assess(cut=119)["reason"] == "future_input"
    assert assess(window=[1, 120])["reason"] == "unaligned_period"


EVIDENCE, EXPECTED = case("operator_evidence")
WIDE = EVIDENCE["allocation"]


def independent_sleeves(count, periods=None):
    length = 2 * count if periods is None else periods
    names = [f"S{i:02d}" for i in range(count)]
    tapes = []
    for i, name in enumerate(names):
        # One opposite pair of deviations per sleeve, zero cross-products.
        rows = []
        for n in range(length):
            change = WIDE["opposite_shocks"][n % 2] if n // 2 == i else 0
            rows.append([10 * n, 10 * n + 10, 10 * n + 12, WIDE["gross"] + change, WIDE["fee"]])
        tapes.append(dict(owner=name, source="recording", currency="USD", capital=WIDE["capital"], periods=rows))
    return dict(owners=names, series=tapes, risk_bps=50, window=[0, 10 * length], cut=10 * length + 5)


def large_sample(periods):
    return SAMPLE | independent_sleeves(WIDE["strategies"], periods) | dict(
        previous=WIDE["initial"], caps=WIDE["caps"], turnover=WIDE["turnover"]
    )


@pytest.mark.parametrize("periods", WIDE["period_counts"])
def test_sixteen_independent_sleeves_with_eight_binding_caps(assess, periods):
    result = assess(**large_sample(periods))
    assert result["status"] == "optimal"
    assert result["limits"] == EXPECTED["allocation"]["limits"]
    assert result["turnover"] == EXPECTED["allocation"]["turnover"] and sum(result["limits"]) == 1600


@pytest.mark.parametrize("mode", EVIDENCE["modes"])
def test_record_full_history_after_preview_and_replay_without_releasing_excess(tmp_path, kernel_path, mode):
    from qmtl_runtime.deployment import Deployment

    sample = large_sample(max(WIDE["period_counts"]))
    proposal, approval, apply = cycle(sample=sample)
    config = DATA["plan"] | dict(
        limit=proposal["target"], initial_limits=sample["previous"], binding=approval["binding"],
        reserved=WIDE["reserved"],
    )
    assert EXPECTED["control_bytes"] < len(encode(proposal)) < EXPECTED["message_bytes"]
    with Deployment(tmp_path, kernel_path, mode=mode, diagnostics=True) as owner:
        def operate(**args):
            return owner.operate("world", dict(op="portfolio", action="allocation", account="desk", **args))

        expected = EXPECTED["allocation"]
        preview = owner.operate("world", dict(op="portfolio", action="diversification", input=sample))
        saved = operate(plan=config, request="first", event=proposal)
        assert saved["frame"]["installed_limits"] == WIDE["initial"]
        assert saved["frame"]["proposal"] == preview["result"] | {"id": "P", "target": config["limit"]}
        owner.stop("world", crash=True)
        owner.start("world")
        assert operate() == saved | {"cache": "replay"}
        with pytest.raises(Failure, match="missing_approval"):
            operate(request="install", event=apply)
        assert operate(request="ok", event=approval)["frame"]["result"] == "approved"
        refreshed = operate(request="install", event=apply)
        frame = refreshed["frame"]
        assert frame["installed_limits"] == expected["limits"]
        assert frame["excess"] == expected["excess"] and not frame["trade"]
        assert frame["receipt"] == {key: expected[key] for key in ("summary", "account_version")} | {"id": "P"}
        assert operate(evict=True) == refreshed | {"cache": "replay"}
        assert operate(request="install", event=apply) == refreshed | {"cache": "replay"}
        assert operate(request="first", event=proposal)["original"] == saved["frame"]


def test_tied_remainders_cannot_overrun_a_group(assess):
    # The continuous solution is 1.5, 1.5, 3.5, 3.5 units. Both residual
    # units would go to the first two names and exceed their combined cap.
    previous = [1, 2, 3, 4]
    response = assess(
        **independent_sleeves(4),
        previous=previous,
        caps=[10] * 4,
        turnover=10,
        groups=[[["S00", "S01"], 3]],
    )
    assert response["reason"] == "rounding_violation"
    assert response["limits"] == previous and response["fallback"] == "preserve"


def test_nonnegative_boundary_can_exclude_one_sleeve(assess):
    # Two independent returns, plus their sum with smaller idiosyncratic
    # residual. The third volatility gives no incentive to hold their mix.
    sample = independent_sleeves(3)
    a, b, c = [t["periods"] for t in sample["series"]]
    for first, second, third in zip(a, b, c, strict=True):
        third[3] = 50 + first[3] - 50 + second[3] - 50 + (third[3] - 50) // 10
    response = assess(**sample)
    assert response["limits"] == [525, 525, 0]
    assert response["continuous"]["weights_e12"] == [SCALE // 2, SCALE // 2, 0]
