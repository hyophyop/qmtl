"""Follow one project from two data runs to recovery of O8 and late F8.

The original owner is a local Python client. A new owner exposes the same
storage to a Rust client over loopback TLS. No network order adapter exists.
"""

from __future__ import annotations

import json

from .campaign_cases import WANT, submission, query
from .mode_checks import EXPECTED, check_trace
from .portfolio_cases import inspect_statement, statement_requests
from .private_ca import issuer
from .sdk_conformance import D1, SAMPLE, Installed, check_output, external, launch, now, elapsed


def operator(install: Installed, client, body):
    request = install.root / "operator.json"
    request.write_text(json.dumps(body))
    return install.invoke(
        [
            install.tools / "qmtl-runtime",
            "review",
            "--control",
            client.control_path,
            "--file",
            request,
        ]
    )["value"]


def form(install, observed, event, *args):
    path = install.root / "observation.json"
    path.write_text(json.dumps(observed))
    return install.invoke([install.tools / "python", "review_form.py", path, event, *args])


def gate(install, client, observed, event, *args):
    body = form(install, observed, event, *args)
    first = operator(install, client, body)
    second = operator(install, client, body)
    assert first == second and first["trade"] is False
    return first


def observation(observed):
    p = observed["progress"]
    assert not p["trading"] and not p["trade"] and not observed["grant"]["trade"]
    return dict(
        run=observed["receipt"]["run"],
        proof=p["proof"],
        state=p["state"],
        revision=p["decision"]["revision"],
        allowed=p["allowed"],
        expires=p["decision"]["expires"],
        goal=p["decision"]["goal"],
        orders=p["orders"],
        stops=p["stops"],
        verified=p["verified"],
        account=p["account"]["summary"] if p["account"] else None,
    )


def exercise(install: Installed, label="transfer"):
    src = install.root / label
    image = install.root / (label + "-backup")
    destination = label + "-new"
    runtime = install.tools / "qmtl-runtime"
    first, correction = statement_requests()
    history = {}
    paused = []
    with launch(install, "qmtl", label) as client:
        ready = client.call("ready")
        pub = client.submit("publish")["receipt"]
        client.operate("lose_response", request_id="analyze")
        missing = client.submit("analyze", expect="outcome_unknown")
        initial = client.call("lookup", request_id="analyze")
        restored = client.submit("analyze")
        assert restored["receipt"] == initial["receipt"]
        done = client.call("wait", request_id="analyze")
        check_output(done["progress"])
        data = check_trace(client, pub["run"], "pseudo-distributed")
        candidate = client.call(**submission("A"))
        assert candidate["progress"]["state"] == "candidate"
        assert candidate["progress"]["simulation"] == WANT["simulation"]
        history["candidate"] = observation(candidate)
        gate(
            install,
            client,
            candidate,
            "approve_A",
            "approve",
            "--account",
            "desk",
            "--maximum",
            "2",
            "--seconds",
            "600",
        )
        approved = client.call(**query(candidate))
        history["approved"] = observation(approved)
        gate(install, client, approved, "activate_A", "activate")
        history["committed"] = observation(client.call(**query(candidate)))
        client.operate("hold_stage", service="dag", stage="first_record")
        started = client.call(**query(candidate, "resume"))
        history["recorded"] = observation(started)
        assert history["recorded"]["account"][:3] == [1, 0, 1]
        assert history["recorded"]["orders"] == WANT["simulation"]["orders"]
        for role in ("dag", "world"):
            began = now()
            client.operate("crash", service=role)
            client.operate("start", service=role)
            off = client.call(**query(candidate))
            verified = client.call(**query(candidate, "resume"))
            gate(install, client, verified, "recover_" + role, "recheck")
            client.operate("hold_stage", service="dag", stage="first_record")
            again = client.call(**query(candidate, "resume"))
            paused.append(
                dict(
                    role=role,
                    elapsed_ms=elapsed(began),
                    off=observation(off),
                    verified=observation(verified),
                    again=observation(again),
                )
            )
        operator(install, client, first)
        before = operator(install, client, inspect_statement())
    start = now()
    install.invoke([runtime, "backup", "--project", src, "--to", image])
    transfer = install.invoke(
        [
            runtime,
            "relocate",
            "--project",
            src,
            "--snapshot",
            image,
            "--to",
            install.root / destination,
        ]
    )["value"]
    assert transfer["prior"] == "retired" and not transfer["trade"]
    tls = issuer(install.root / (label + "-ca"))
    with (
        external(install, destination, options=tls.args()) as (profile, socket),
        launch(install, "qmtl-rs", destination, profile=profile, control_path=socket) as client,
    ):
        new = client.call("ready")
        assert new["artifact"] == ready["artifact"]
        assert client.call("lookup", request_id="analyze")["receipt"] == initial["receipt"]
        assert check_trace(client, pub["run"], "distributed") == data
        for op in ("lookup", "resume", "trace"):
            current = client.call(**query(candidate, op))
            assert current["receipt"] == candidate["receipt"]
            history["transferred_" + op] = observation(current)
        transfer_ms = elapsed(start)
        stop = gate(install, client, current, "stop_A", "stop", "--scope", "account")
        assert stop["pending"] == [candidate["receipt"]["run"]]
        stopped = client.call(**query(candidate, "resume"))
        history["stopped"] = observation(stopped)
        gate(install, client, stopped, "late_A", "notice", "--notice", "F8")
        final = client.call(**query(candidate, "trace"))
        history["late"] = observation(final)
        assert operator(install, client, inspect_statement()) == before
        assert operator(install, client, first)["receipt"] == before["receipt"]
        operator(install, client, correction)
        after = operator(install, client, inspect_statement())
        assert client.call(**query(candidate))["progress"]["account"] == final["progress"]["account"]
    result = dict(
        artifact=ready["artifact"],
        source=pub["run"],
        reader=initial["receipt"]["run"],
        missing=missing["error"],
        data=data,
        history=history,
        crashes=paused,
        transfer_ms=transfer_ms,
        prior=transfer["prior"],
        before=before,
        after=after,
        final_account=final["progress"]["account"],
    )
    verify(result)
    return result


def verify(result):
    assert result["missing"] == "outcome_unknown" and result["source"] != result["reader"]
    assert result["prior"] == "retired" and result["transfer_ms"] > 0
    data = result["data"]
    assert [row["n"] for row in data] == D1["applied"]
    assert [row["row"] for row in data] == SAMPLE["input"]["quotes"]
    assert [row["effect"] for row in data] == [
        list(values)
        for values in zip(D1["applied"], D1["spread_ticks"], D1["mean_numerators"], strict=True)
    ]
    assert all(
        row["generation"] > 0
        and not row["clock_reversal"]
        and all(row[before] <= row[after] for before, after in EXPECTED["causal_edges"])
        for row in data
    )
    assert all(a["generation"] <= b["generation"] for a, b in zip(data, data[1:]))
    history = result["history"]
    assert history["candidate"]["state"] == "candidate" and not history["candidate"]["allowed"]
    assert history["approved"]["state"] == "approved" and not history["approved"]["allowed"]
    assert history["committed"]["state"] == "committed" and not history["committed"]["orders"]
    first = history["recorded"]
    assert first["orders"] == WANT["simulation"]["orders"] and first["account"][:3] == [1, 0, 1]
    assert first["allowed"]
    evidence = list(history.values())
    assert [trial["role"] for trial in result["crashes"]] == ["dag", "world"]
    for report in result["crashes"]:
        off, verified, again = (report[key] for key in ("off", "verified", "again"))
        assert off["state"] == verified["state"] == "recheck_required"
        assert (
            not off["verified"]
            and verified["verified"]
            and not off["allowed"]
            and not verified["allowed"]
        )
        assert again["allowed"] and report["elapsed_ms"] > 0
        assert all(
            row["orders"] == first["orders"]
            and row["account"][:3] == [1, 0, 1]
            and row["expires"] == first["expires"]
            for row in (off, verified, again)
        )
        evidence.extend([off, verified, again])
    assert len({(row["run"], row["proof"]) for row in evidence}) == 1
    for op in ("lookup", "resume", "trace"):
        row = history["transferred_" + op]
        assert not row["allowed"] and row["state"] == "authority_changed"
        assert row["orders"] == first["orders"] and row["account"][:3] == [1, 0, 1]
    for stage in ("stopped", "late"):
        row = history[stage]
        assert not row["allowed"] and row["state"] == "withdrawn" and row["orders"] == first["orders"]
        assert row["stops"][-1]["applied_ns"] and not row["stops"][-1]["pending"]
    assert history["stopped"]["account"][:3] == [1, 0, 1]
    assert history["late"]["account"] == result["final_account"]["summary"]
    account = result["final_account"]
    assert history["late"]["account"] == [1, 1, 0, 99590, 2, 10, -10, 100390]
    assert account["members"] == [dict(slot="A", proof=first["proof"], run=first["run"])]
    assert account["ledger"]["by_owner"] == {"A": [2, -410, 0, 0, 10, -10]}
    assert account["ledger"]["world"] == account["ledger"]["by_owner"]["A"]
    assert not account["ledger"]["outstanding"]
    assert account["allocation"] == dict(by_slot=dict(A=2), charged=2, available=10)
    order, fill = account["links"]
    assert order["run"] == fill["run"] == first["run"]
    assert [order["action"], order["reference"], order["late"]] == ["new", "O8", False]
    assert [fill["action"], fill["reference"], fill["late"]] == ["fill", "F8", True]
    (reserve,) = order["entries"]
    receive, settle = fill["entries"]
    assert reserve[0] == "reserve" and reserve[2:] == ["buy", [["A", 1]], 400, 10]
    assert receive[0] == "fill" and receive[2:] == [reserve[1], 1, 400, 10]
    assert settle[0] == "settle" and settle[2] == receive[1]
    assert order["recorded_ns"] <= history["stopped"]["stops"][-1]["applied_ns"] <= fill["recorded_ns"]
    assert order["version"] == first["revision"] and fill["version"] == history["stopped"]["revision"]

    before, after = result["before"], result["after"]
    assert before["head"] == after["receipt"]["previous"]
    assert before["ledger"]["differences"][-1]["delta"] == [0, 0, 1, 0, 1]
    assert after["ledger"]["differences"][-1]["delta"] == [0] * 5
    assert after["ledger"]["outstanding"] == {"U0": 1} and not after["ledger"]["can_reserve"]

    assert not before["trade"] and not after["trade"]
    assert [before["received"], after["received"], before["unique"], after["unique"]] == [
        15,
        17,
        13,
        15,
    ]
    assert before["domain"] == after["domain"] == "statement"
    assert after["ledger"]["by_owner"]["unassigned"] == [1, -1104, 0, 50, 4, 46]
    assert after["ledger"]["world"] == [5, -4804, 400, 650, 104, 946]
    assert not after["ledger"]["reconciled"] and after["ledger"]["book"][5:7] == [1104, 104]
