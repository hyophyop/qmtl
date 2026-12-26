"""Paired fault injection on the compiled D3 predicate. Run with uv run --locked.

Do not regenerate fixture expectations here. The first panel is deliberately
bounded. A second panel adds the unseen daily rollover witness after feedback.
"""
from __future__ import annotations

import itertools
import json
import subprocess
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PLAN = json.loads((ROOT / "contracts/d3-impact.json").read_text())
BUDGET = PLAN["budget_seconds_per_check"]
SOURCE = (ROOT / "core/Qmtl/Bar/Eligibility.hs").read_text()
TUPLE = tuple[int, int, bool, int, int, int, bool, bool]


def panel() -> list[TUPLE]:
    # Keep actual D3 cuts at the front of the property grid, then vary evidence
    # independently so a missing conjunct cannot hide behind another failure.
    data = json.loads((ROOT / "contracts/fixtures/d3_boundaries.json").read_text())
    rows = []
    for now, closes, limit, evidence in data["input"]["cases"]:
        required = max((t for t in closes if t <= now), default=None)
        if required is None:
            continue
        for end, received, applied, final in evidence:
            if received is not None:
                rows.append((now, required, limit is None, limit or 0, end, received, applied, final))
    for now, required, exact, age, end, delay, applied, final in itertools.product(
        (59999, 60000, 61999, 62000, 62001, 65000), (0, 60000), (False, True),
        (0, 62000), (0, 60000, 120000), (-1, 0, 1), (False, True), (False, True)
    ):
        if now + delay >= end:
            rows.append((now, required, exact, age, end, now+delay, applied, final))
    return list(dict.fromkeys(rows))


def reference(row: TUPLE) -> bool:
    now, required, exact, age, end, received, applied, final = row
    if not (applied and final) or received > now or required > now:
        return False
    return end == required if exact else now - age <= end <= required


def python_candidate(variant: str, row: TUPLE) -> bool:
    now, required, exact, age, end, received, applied, final = row
    timely = received <= now or variant == "future"
    applied_ok = applied or variant == "queued"
    age_ok = now - end < age if variant == "strict" else now - end <= age
    normal = (end <= required <= now and timely and applied_ok and final and
              (end == required if exact else age_ok))
    if variant == "rollover" and now == 86400000:
        return False
    return normal and variant != "reject_all"


def replace_once(text: str, old: str, new: str) -> str:
    if text.count(old) != 1:
        raise ValueError(f"Mutation point moved: {old}")
    return text.replace(old, new)


def variants() -> dict[str, str]:
    spec, body = SOURCE.split("@-}", 1)
    def implementation(old: str, new: str) -> str:
        return spec + "@-}" + replace_once(body, old, new)

    def contract(structure: str) -> str:
        return structure + "@-}" + body

    return {
        "control": SOURCE,
        "future": implementation("received <= now", "True"),
        "queued": implementation("&& applied &&", "&& True &&"),
        "strict": implementation("now - end <= age", "now - end < age"),
        "reject_all": implementation("end <= required", "False"),
        "rollover": implementation("end <= required", "now /= 86400000 && end <= required"),
        "weak_spec": contract(replace_once(replace_once(spec, "v <=>", "v =>"),
                                          "now - end <= age", "True")),
        "empty_precondition": contract(replace_once(spec, "now:Integer", "now:{i:Integer | i < i}")),
    }


def run(command: list[str], cwd: Path, stdin: str = "", budget: float = BUDGET,
        expected: int = 0) -> tuple[str, float]:
    started = time.monotonic()
    completed = subprocess.run(command, input=stdin, capture_output=True, text=True,
                               cwd=cwd, timeout=budget, check=False)
    elapsed = time.monotonic() - started
    output = completed.stdout + completed.stderr
    if completed.returncode != expected:
        raise RuntimeError(f"unclassified outcome {completed.returncode} for {command}: {output}")
    return output, elapsed


def first_diff(rows: list[TUPLE], actual: list[bool]) -> dict | None:
    for i, (row, got) in enumerate(zip(rows, actual, strict=True)):
        if reference(row) != got:
            return {"rule": PLAN["rule"], "case": i+1, "input": row,
                    "expected": reference(row), "actual": got}
    return None


def experiment(name: str, source: str, rows: list[TUPLE], path: Path) -> dict:
    module = path / "Qmtl/Bar/Eligibility.hs"
    module.parent.mkdir(parents=True)
    module.write_text(source)
    (path / "Main.hs").write_text((ROOT / "test/EligibilityProbe.hs").read_text())
    started = time.monotonic()
    py = [python_candidate(name, x) for x in rows]
    python_time = time.monotonic() - started
    if python_time > BUDGET:
        raise TimeoutError(name)
    compiler = ["ghc-9.14.1", "-v0", "-fforce-recomp"]
    _, build_time = run([*compiler, "-package-env", "-", "-XSafe", "-XNoGeneralizedNewtypeDeriving",
                         "-Werror=incomplete-patterns", "Main.hs", "-o", "probe"], path)
    observed, hs_time = run(["./probe"], path, "".join(f"{row}\n" for row in rows),
                            budget=BUDGET-build_time)
    hs = [{"True": True, "False": False}[x] for x in observed.splitlines()]
    if hs != py:
        raise ValueError(f"mismatched implementation mutant {name}")
    fault = name not in ("control", "weak_spec", "empty_precondition")
    expected = "LIQUID: UNSAFE" if fault else "LIQUID: SAFE"
    result, liquid_time = run([*compiler, "-package-env", "liquidhaskell", "-fno-code",
                               "-fplugin=LiquidHaskell", str(module)], path, expected=int(fault))
    if expected not in result:
        raise RuntimeError(f"proof failed for {name}: {result}")
    initial = first_diff(rows[:-1], hs[:-1])
    after = first_diff(rows, hs)
    if (initial is not None) != (fault and name != "rollover") or (after is not None) != fault:
        raise RuntimeError(f"Unexpected detection for {name}: {initial}, {after}")
    if name in ("control", "weak_spec", "empty_precondition"):
        # Ask the solver about actual calls. This catches both a specification
        # that admits stale data and an unsatisfiable call precondition.
        witnesses = """
{-@ stale :: {v:Bool | not v} @-}
stale :: Bool
stale = eligible 62001 60000 False 62000 0 1000 True True
{-@ valid :: {v:Bool | v} @-}
valid :: Bool
valid = eligible 62000 60000 False 62000 0 1000 True True
"""
        module.write_text(source.replace("(eligible, latest)", "(eligible, latest, stale, valid)") + witnesses)
        bad = name != "control"
        report, cost = run([*compiler, "-package-env", "liquidhaskell", "-fno-code",
                            "-fplugin=LiquidHaskell", str(module)], path, expected=int(bad))
        if ("LIQUID: UNSAFE" if bad else "LIQUID: SAFE") not in report:
            raise RuntimeError(f"witness failed for {name}: {report}")
        print(f"call-site proof: {name}, refused={bad}, {cost:.3f}s")
    return {"variant": name, "seconds": [round(t, 5) for t in
            (python_time, build_time, hs_time, liquid_time)], "first": initial,
            "feedback": after if after != initial else None, "proof": expected}


def main() -> None:
    rows = panel() + [(86400000, 86400000, True, 0, 86400000, 86400000, True, True)]
    print(f"D3 panel={len(rows)-1} + 1 feedback, per-arm budget={BUDGET}s")
    with tempfile.TemporaryDirectory() as temp:
        for name, source in variants().items():
            print(json.dumps(experiment(name, source, rows, Path(temp) / name)), flush=True)


if __name__ == "__main__":
    main()
