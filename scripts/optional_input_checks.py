"""Round-trip an optional input, its build and a pending result across installed SDKs."""

import shutil

from .event_checks import clients, store
from .feature_sites_checks import limited_peer
from .optional_input_cases import DATA, WANT, absence, bars, declaration, verify
from .sdk_conformance import ROOT, Installed, control, emit, external
from .sharing_cases import without_calls


def optional_input_checks(install: Installed):
    folder = install.root / "observed"
    folder.mkdir()
    runners = clients(install)
    shutil.copy2(ROOT / "examples/python/optional_input.py", install.root / "optional_input.py")
    authors = ([install.tools / "python", "optional_input.py"], [install.tools / "qmtl-observed"])
    required = store(folder, "required", declaration("required"))
    optional = store(folder, "optional", declaration())
    day = store(folder, "day", bars.tape())
    none = store(folder, "absent", absence("no_close"))
    stage, feature, where = WANT["registration"]
    with limited_peer(folder / "unsupported", [feature]) as (profile, _):
        for author, runner in zip(authors, runners, strict=True):
            assert install.invoke([*author, profile, "register"]) == dict(
                error="unsupported_capability",
                stage=stage,
                context=dict(port=feature, consumer=where),
            )
            assert install.invoke(
                [*runner, profile, "check", optional, "-", "unsupported"]
            ) == dict(
                error="unsupported_capability",
                stage=stage,
                port=feature,
                consumer=WANT["uses"][-1][1],
            )
    with limited_peer(folder / "no_submit", [feature]) as (profile, _):
        for runner in runners:
            for mode in ("check", "check_async"):
                assert install.invoke(
                    [*runner, profile, mode, optional, "-", "unsupported"]
                ) == dict(
                    error="unsupported_capability",
                    stage=stage,
                    port=feature,
                    consumer=WANT["uses"][-1][1],
                )

    bindings = []
    recoveries = []
    for i, author in enumerate(authors):
        with external(install, f"observed{i}") as (profile, service):
            writer, reader = runners[i], runners[1 - i]
            binding = install.invoke([*author, profile, "register"])
            assert binding["semantic"] == DATA["observed"]
            bindings.append(binding)
            imported = install.invoke([*authors[1 - i], profile, "read"])
            assert (
                imported["strategy"] == declaration()
                and imported["required_features"] == WANT["uses"]
            )
            assert imported == install.invoke([*writer, "-", "explain", optional, "-", "-"])

            def run(client, mode, source, data, key):
                return install.invoke([*client, profile, mode, source, data, key])

            old = run(writer, "evaluate", required, day, "old")
            new = run(reader, "evaluate", optional, day, "new")
            verify(old["progress"]["rows"], "required")
            verify(new["progress"]["rows"])
            assert old["receipt"]["graph"] != new["receipt"]["graph"]
            assert run(writer, "evaluate", required, day, "new")["error"] == "request_conflict"
            assert run(writer, "evaluate", optional, day, "new") == new
            baseline = run(writer, "evaluate", optional, none, "absent")["progress"]
            for n, stop in enumerate(DATA["stops"]):
                control(service, "hold_stage", service="dag", stage=stop)
                paused = run(reader, "simulate", optional, none, stop)
                cut = paused["progress"]
                assert not cut["complete"] and len(cut["rows"]) == n
                control(service, "crash", service="dag")
                control(service, "start", service="dag")
                completed = run(writer, "recover", optional, none, stop)
                assert completed == run(reader, "recover", optional, none, stop)
                assert completed["receipt"] == paused["receipt"]
                result = completed["progress"]
                assert result["complete"] and not result["trading"]
                assert not result["trace"]["pending"] and result["rows"][:n] == cut["rows"]
                assert without_calls(result["rows"]) == without_calls(baseline["rows"])
                assert result["orders"] == baseline["hypothetical"]
                calls = [c for row in result["rows"] for c in row.get("calls", [])]
                assert calls[0]["arguments"][1] == ["missing", "closed.minute", 60000]
                keys = [c["key"] for c in calls]
                assert len(calls) == len(set(keys)) == len(WANT["calls"])
                assert cut["trace"]["pending"] == keys[: 1 - n]
                recoveries.append([n, len(keys), len(result["orders"])])
    assert bindings[0] == bindings[1]
    emit(
        stage="optional_input",
        build=bindings[0]["build"],
        recoveries=recoveries,
        refusals=8,
        trade=False,
    )
