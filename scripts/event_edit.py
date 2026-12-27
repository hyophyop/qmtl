"""Exercise public read, edit, construction and export paths without a service."""

import argparse
import json
import time
from dataclasses import replace
from pathlib import Path

from qmtl import Expression, lots, read_strategy, ticks
from qmtl_runtime.transport import encode

from .event_cases import FORMS, INPUT, original

SUITES = {
    "events": ("A", "M", "registered"),
    "reactions": ("ordinary", "full"),
    "named": ("bars30", "bars60"),
    "state": ("saved", "crowded"),
    "features": ("mixed", "names", "wide"),
}


def materialize(directory, suite):
    from examples.python.event_rules import edit

    if suite == "features":
        from .feature_sites_cases import WANT, declarations

        for name in SUITES["features"]:
            key = "mixed" if name == "wide" else name
            rule = declarations()[key]
            if name == "wide":
                for i in range(30):
                    rule["decision"]["updates"].append([f"s{i:02d}", False, ["bool", True]])
            (directory / name).write_bytes(encode(rule))
            (directory / (name + ".edited")).write_bytes(encode(WANT["uses"][key]))
        return

    if suite == "state":
        from .state_edit_cases import declaration

        for name, extra in zip(SUITES[suite], (0, 30), strict=True):
            for suffix, stage in (("", "original"), (".edited", "edited")):
                raw = declaration(stage)
                writes = raw["decision"]["updates"]
                writes.extend([f"s{i:02d}", False, ["bool", True]] for i in range(extra))
                (directory / (name + suffix)).write_bytes(encode(raw))
        return

    if suite == "named":
        path = Path(__file__).resolve().parents[1] / "contracts/fixtures/composition.json"
        expected = json.loads(path.read_bytes())["input"]["strategy"]
        width = expected["decision"]["output"][1][1][2][1]
        assert width == ["rangeTicks@1", ["read", "X.minute"], 30]
        for count in (30, 60):
            width[2] = count
            (directory / f"bars{count}").write_bytes(str(count).encode("ascii"))
            (directory / f"bars{count}.edited").write_bytes(encode(expected))
        return

    if suite == "reactions":
        from .reaction_cases import declaration

        many = declaration()
        for i in range(29):
            many["decision"]["updates"].append([f"s{i:02d}", False, ["is_fill"]])
        programs = dict(ordinary=declaration(), full=many)
    else:
        programs = {**FORMS, "registered": original("registered")}
    for name, raw in programs.items():
        source = encode(raw)
        (directory / name).write_bytes(source)
        rule = read_strategy(source)
        changed = rule.reset_on_expiry("cold") if suite == "reactions" else edit(rule)
        (directory / (name + ".edited")).write_bytes(changed.export())


def revise(source, name):
    rule = read_strategy(source)
    if name in ("ordinary", "full"):
        changed = rule.reset_on_expiry("cold")
    elif name == "A":
        changed = rule.with_target_fallback(lots(1))
    elif name == "M":
        changed = rule.offset_bids(ticks(1))
    else:
        changed = replace(
            rule, operation=replace(rule.operation, ticks=Expression.read(INPUT["filter"]["edit"]))
        )
    return changed.export()


def report(directory, expected_size):
    for language in ("py", "rs"):
        for build in ("original", "candidate"):
            times = []
            sizes = []
            for k in range(1, 5):
                log = (directory / f"{language}-{build}-{k}").read_text().splitlines()
                if len(log) != 2 * 2112:
                    raise ValueError("incomplete log")
                for j in range(2112):
                    i, size, before = map(int, log[2 * j].split())
                    elapsed = int(log[2 * j + 1])
                    if i != j or size != expected_size or not 0 < before <= elapsed:
                        raise ValueError("bad sample")
                    if i >= 64:
                        times.append(elapsed)
                        sizes.append(size)
            times.sort()
            print(
                json.dumps(
                    dict(
                        language=language,
                        build=build,
                        n=len(times),
                        total_ns=sum(times),
                        bytes=sum(sizes),
                        **{
                            f"p{q}_ns": times[(q * len(times) + 99) // 100 - 1]
                            for q in (50, 95, 99, 100)
                        },
                    )
                )
            )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("rounds", type=int, nargs="?")
    parser.add_argument("--suite", choices=SUITES, default="events")
    parser.add_argument("--report", action="store_true")
    args = parser.parse_args()
    if args.rounds == 0:
        materialize(args.folder, args.suite)
        return
    names = SUITES[args.suite]
    cases = [
        (name, (args.folder / name).read_bytes(), (args.folder / (name + ".edited")).read_bytes())
        for name in names
    ]
    if args.report:
        return report(args.folder, sum(len(src) + len(out) for _, src, out in cases))
    if args.rounds is None or args.rounds < 0:
        parser.error("pass the number of rounds or --report")
    if args.suite == "named":
        from examples.python.composition import named
    elif args.suite == "state":
        from examples.python.event_rules import edit_state
    elif args.suite == "features":
        from qmtl import explain
    for i in range(args.rounds):
        start = time.perf_counter_ns()
        size = 0
        for name, source, expected in cases:
            if args.suite == "named":
                output = named(int(source)).export()
            elif args.suite == "state":
                output = edit_state(read_strategy(source)).export()
            elif args.suite == "features":
                output = encode(explain(read_strategy(source))["required_features"])
            else:
                output = revise(source, name)
            if output != expected:
                raise ValueError(name)
            size += len(source) + len(output)
        print(i, size, time.perf_counter_ns() - start, flush=True)
        print(time.perf_counter_ns() - start)


if __name__ == "__main__":
    main()
