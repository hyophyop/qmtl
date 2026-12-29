"""Register across language boundaries and lose the DAG before/after the first result."""

import json
import shutil

from .sdk_conformance import FIXTURES, ROOT, Installed, control, emit, external


def binding_checks(install: Installed):
    case = json.loads((FIXTURES / "operation_bindings.json").read_bytes())
    want = case["expected"]
    expected = dict(
        bindings=[
            dict(semantic=program, build=build)
            for program, build in zip(case["input"]["programs"], want["builds"], strict=True)
        ],
        results=want["results"],
    )
    # Exercise the compile-fail examples in the distributed crate, offline.
    install.run(
        [
            "cargo",
            "test",
            "--locked",
            "--offline",
            "--doc",
            "--manifest-path",
            install.root / "qmtl-sdk-0.1.0" / "Cargo.toml",
            "--target-dir",
            install.root / "target",
            "--",
            "operation",
        ]
    )
    with external(install, "bindings") as (profile, _):
        py = install.invoke(
            [install.tools / "python", "-I", ROOT / "scripts/operation_binding_cases.py", profile],
            stdin=case,
        )
        rs = install.invoke([install.tools / "qmtl-world-check", profile, "bindings", "verify"])
    for result in (py, rs):
        assert json.dumps(result, sort_keys=True) == json.dumps(expected, sort_keys=True)
    emit(
        stage="operation_bindings",
        declarations=len(expected["bindings"]),
        results=sum(map(len, want["results"])),
        requests=want["requests_on_rejection"],
        trade=False,
    )


def operation_checks(install: Installed):
    binding_checks(install)
    case = json.loads((FIXTURES / "operations.json").read_bytes())
    data, want = case["input"], case["expected"]
    expected = json.loads((FIXTURES / "strategy_authoring.json").read_bytes())["expected"]
    events = [
        dict(type="quote", market=m, session="day", seq=n, at=[t] * 3, bid=b, ask=a)
        for m, n, t, b, a in data["books"]
    ]
    tape = dict(
        schema=1,
        history=[],
        events=events,
        config=dict(cut=0, inventory=1, capacity=4, first_order=8, max_age=100, policy_end=10000),
    )
    shutil.copy2(ROOT / "examples/python/operations.py", install.root / "operations.py")
    py = [install.tools / "python", "operations.py"]
    rs = [install.tools / "qmtl-operations"]
    files = []
    artifacts = []
    graphs = []
    for i, (writer, reader) in enumerate(((py, rs), (rs, py))):
        with external(install, f"ops{i}") as (profile, path):
            key = f"answer{i}"
            folder = install.root / key
            folder.mkdir()
            (folder / "arguments").write_text(json.dumps(data["floor"]))
            (folder / "books").write_text(json.dumps(tape))

            def invoke(cmd, action):
                return install.invoke([*cmd, profile, action, folder, key])

            assert invoke(writer, "write") == {"saved": 4}
            files.append([(folder / n).read_bytes() for n in ("half", "one", "third", "two")])
            assert invoke(writer, "vectors") == {k: want[k] for k in ("half", "third")}
            artifacts.append(invoke(writer, "register")["builds"])
            control(path, "crash", service="gateway")
            control(path, "start", service="gateway")
            results = invoke(reader, "execute")["results"]
            graphs.append([run["graph"] for run in results])
            for n, run in enumerate(results):
                r = run["result"]
                rows = r["rows"]
                assert r["complete"] and not r["trading"] and r["hypothetical"] == []
                calls = [c for row in rows for c in row.get("calls", [])]
                assert all(c["operation"] == data["programs"][n] for c in calls)
                assert len({c["key"] for c in calls}) == len(calls)
                if n % 2:
                    assert [row["intent"] for row in rows] == expected["confirmed_results"]
                    assert len(calls) == want["calls"]
                    assert [row["lots"] for row in rows if row["intent"] == "bid"] == [
                        1 + n // 2
                    ] * 2
                else:
                    assert [row["intent"] for row in rows] == want["intents"]
                    assert [
                        row["calls"][0]["result"] if row.get("calls") else None for row in rows
                    ] == (
                        want["edge"]
                        if n == 0
                        else [None, -1, None, None, None, 0, None, 0, None, 1]
                    )
            control(path, "hold_stage", service="dag", stage=("first_call", "first_result")[i])
            before = invoke(reader, "pause")
            first = before["result"]
            assert len(first["rows"]) == i and not first["complete"]
            assert len(first["trace"]["pending"]) == 1 - i
            control(path, "crash", service="dag")
            control(path, "start", service="dag")
            after = invoke(writer, "resume")
            assert after["run"] == before["run"] and invoke(reader, "resume") == after
            final = after["result"]
            assert final["complete"] and not final["trace"]["pending"]
            assert final["rows"][:i] == first["rows"]
            if i == 0:
                assert first["trace"]["pending"] == [final["rows"][0]["calls"][0]["key"]]
            assert final["orders"] == results[3]["result"]["orders"] and len(final["orders"]) == 2
            assert final["snapshot"] == results[3]["result"]["snapshot"]
    assert files[0] == files[1] and artifacts[0] == artifacts[1]
    assert graphs[0] == graphs[1] and len(set(graphs[0])) == 4
    emit(
        stage="operations",
        exchanges=2,
        graphs=4,
        bytes=list(map(len, files[0])),
        pending=1,
        accepted=1,
        trade=False,
    )
