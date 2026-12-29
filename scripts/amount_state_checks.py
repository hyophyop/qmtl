"""Both installed SDKs own the same typed updates, edits and recovery cuts."""

from .amount_state_cases import WANT, declaration, invalid, tape, verify
from .event_checks import clients, store
from .feature_sites_checks import limited_peer
from .sdk_conformance import Installed, control, emit, external
from .trace_comparison_cases import summary
from .trace_comparison_checks import readers


def amount_state_checks(install: Installed):
    py, rs = clients(install)
    observers = readers(install)
    folder = install.root / "amount"
    folder.mkdir()
    data = store(folder, "recording", tape())
    for case, code, port in WANT["invalid"]:
        path = store(folder, case, invalid(case))
        for cmd in (py, rs):
            assert install.invoke([*cmd, "-", "read", path, "-", "-"]) == dict(
                error=code, port=port
            ), case
    feature, site = WANT["features"][-1]
    unsupported = store(folder, "unsupported", declaration())
    with limited_peer(folder / "gateway", {feature}) as (profile, _):
        for cmd in (py, rs):
            for mode in ("check", "check_async"):
                reply = install.invoke([*cmd, profile, mode, unsupported, "-", "unsupported"])
                assert reply == dict(
                    error="unsupported_capability", stage="strategy", port=feature, consumer=site
                ), reply
    cuts = []
    for i, (writer, reader) in enumerate(((py, rs), (rs, py))):
        with external(install, f"units{i}") as (profile, service):

            def run(cmd, action, source="-", key="baseline"):
                return install.invoke([*cmd, profile, action, source, data, key])

            original = run(writer, "amount_state")
            assert original == declaration()
            path = store(folder, f"before{i}", original)
            assert run(reader, "read", path) == original
            assert run(reader, "explain", path)["required_features"] == WANT["features"]
            altered = run(reader, "edit_amount", path)
            assert altered == declaration("edit")
            edited = store(folder, f"after{i}", altered)
            assert run(writer, "read", edited) == altered

            baseline = run(writer, "evaluate", path)
            assert run(reader, "evaluate", path)["receipt"] == baseline["receipt"]
            after = run(reader, "evaluate", edited, "edited")
            assert baseline["receipt"]["graph"] != after["receipt"]["graph"]
            verify(baseline["progress"]["rows"])
            verify(after["progress"]["rows"], edited=True)
            for cmd in observers:
                for mode in ("sync", "async"):
                    report = install.invoke([*cmd, mode, profile, "baseline", "edited"])
                    assert summary(report) == WANT["compare"]

            for stage, n in (("first_record", 2), ("first_expiry", 7)):
                control(service, "hold_stage", service="dag", stage=stage)
                running = run(reader, "simulate", path, stage)
                prefix = running["progress"]
                assert not prefix["complete"] and len(prefix["rows"]) == n
                control(service, "crash", service="dag")
                control(service, "start", service="dag")
                restored = run(writer, "recover", path, stage)
                assert restored["receipt"] == running["receipt"]
                assert run(reader, "recover", path, stage) == restored
                final = restored["progress"]
                assert final["complete"] and not final["trading"]
                assert final["rows"][:n] == prefix["rows"]
                assert final["rows"] == baseline["progress"]["rows"]
                assert final["orders"] == baseline["progress"]["hypothetical"]
                cuts.append([n, len(final["rows"]), len(final["orders"])])

    emit(
        stage="amount_state",
        unsupported=4,
        cuts=cuts,
        comparisons=8,
        refusals=2 * len(WANT["invalid"]),
        trade=False,
    )
