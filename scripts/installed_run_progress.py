"""Run independent paper observations against installed SDKs through a read-only peer."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

from installed_wait_deadline import connected, peer
from qmtl import Failure, Quotes, campaign, simulate
from qmtl_runtime.authoring import summary
from qmtl_runtime.transport import encode


def python_reads(profile, batches, asynchronous):
    with connected(profile, asynchronous) as (world, invoke):

        def observe(call):
            try:
                current = invoke(call())
            except Failure as error:
                return error.code
            return [current.run, current.summary()]

        results = []
        for token, count in batches:
            results.append(observe(lambda: world.reopen(token)))
            original = invoke(world.reopen(token))
            for _ in range(count):
                results.append(observe(lambda: original.wait(timeout=0, stage="accepted")))
            results.append(observe(lambda: original.wait(timeout=0, stage="reconciled")))
            results.append(observe(lambda: original.wait(timeout=0, stage="accepted")))
        return results


def observation(base, case, columns, guidance):
    """Preserve the receipt and grant, and let both reports carry the same fields."""
    _, state, stage, complete, allowed, decision, phase = case
    progress = dict(
        state=state, stage=stage, complete=complete, allowed=allowed, orders=[], trading=False
    )
    if guidance is not None:
        progress["next"] = guidance
    if phase is not None:
        progress["phase"] = phase
    if decision is not None:
        source = base["progress"]
        progress.update(
            trade=False,
            binding=source["binding"],
            proof=source["proof"],
            decision={**source["decision"], **dict(zip(columns, decision, strict=True))},
        )
    return {**base, "progress": progress, "summary": summary(base["receipt"], progress)}


def scenario(channel, handles, spec):
    data, want = spec["input"], spec["expected"]
    health = dict(op="health")
    script = [(health, dict(ok=True, value=channel.call(health)), 0)]
    batches, expected = [], []
    for action, handle in handles.items():
        lookup = dict(op="lookup", run=handle.run)
        actual = channel.call(lookup)
        assert actual["receipt"]["action"] == action
        cases = [(k, row) for k, row in data["cases"].items() if row[0] == action]
        invalid = [
            (key, progress, report)
            for key, progress, report in data["evidence"].values()
            if data["cases"][key][0] == action
        ]
        batches.append([str(handle.reference()), len(cases) + len(invalid)])

        def add(payload):
            script.append((lookup, dict(ok=True, value=payload), 0))

        def synthetic(name):
            return observation(
                actual, data["cases"][name], data["decision_columns"], data["guidance"].get(name)
            )

        # Try to promote acceptance at initial reopen and again during a targeted wait.
        impossible = synthetic("false_reconciliation")
        add(impossible)
        expected.append("invalid_response")
        add(actual)
        for name, row in cases:
            add(synthetic(name))
            expected.append(
                [handle.run, *row[1:4]] if name in want["observe"] else "invalid_response"
            )
        for name, progress, report in invalid:
            payload = synthetic(name)
            payload["progress"].update(progress)
            payload["summary"].update(report)
            add(payload)
            expected.append("invalid_response")
        add(impossible)
        expected.append("invalid_response")
        add(actual)
        current = actual["progress"]
        expected.append([handle.run, current["state"], current["stage"], current["complete"]])
    assert sum(n for _, n in batches) == len(data["cases"]) + len(data["evidence"])
    return batches, script, expected


def check_progress(folder, rust, channel, world, fixture):
    spec = json.loads(Path(fixture).read_bytes())
    maker = Quotes("X", 5, 12, 2, 1)
    recording = world.submit(maker, action=simulate, request_id="probe-record")
    handles = dict(
        simulate=recording,
        evaluate=world.submit(maker, request_id="probe-evaluate"),
        withdraw=recording.withdraw(request_id="probe-stop"),
        campaign=world.submit(maker, action=campaign("demo", "review"), request_id="probe-review"),
    )
    batches, script, expected = scenario(channel, handles, spec)
    check_batches(
        folder,
        rust,
        batches,
        script,
        expected,
        stage="run_progress",
        observations=len(spec["expected"]["observe"]),
        contradictions=len(spec["expected"]["invalid_response"]),
        invalid_evidence=len(spec["expected"]["invalid_evidence"]),
    )


def observed_replies(script, batches):
    replies = iter(script)
    next(replies)  # Initial health check.
    for _, count in batches:
        yield next(replies)
        next(replies)  # Establish the handle used by the remaining waits.
        for _ in range(count + 2):
            yield next(replies)
    assert next(replies, None) is None


def observations(results, script, batches, *, allow_prior):
    for result, (_, reply, _) in zip(results, observed_replies(script, batches), strict=True):
        if isinstance(result, str) or (allow_prior and len(result) == 4):
            # Historical Rust probes only returned the execution stage.
            yield result
            continue
        run, summary = result
        assert encode(summary) == encode(reply["value"]["summary"])
        yield [run, summary["state"], summary["stage"], summary["complete"]]


def read_batches(folder, rust, batches, script, *, allow_prior=False):
    profile = folder / "progress.json"
    for language in ("python", "rust"):
        for asynchronous in (False, True):
            with peer(profile, script) as calls:
                if language == "python":
                    report = python_reads(profile, batches, asynchronous)
                else:
                    mode = "progress_async" if asynchronous else "progress"
                    result = subprocess.run(
                        [rust, profile, mode, "batch"],
                        input=encode(batches),
                        capture_output=True,
                        check=True,
                        timeout=60,
                    )
                    report = json.loads(result.stdout)
            assert not list(folder.glob(".qmtl-requests-*"))
            yield list(observations(report, script, batches, allow_prior=allow_prior)), dict(
                language=language,
                asynchronous=asynchronous,
                lookups=len(calls) - 1,
                request_bytes=sum(x for x, _, _ in calls),
                response_bytes=sum(y for _, y, _ in calls),
                changes=0,
                trade=False,
            )


def check_batches(folder, rust, batches, script, expected, **metrics):
    for report, details in read_batches(folder, rust, batches, script):
        for n, (outcome, wanted) in enumerate(zip(report, expected, strict=True)):
            assert outcome == wanted, (details, n, outcome, wanted)
        print(
            json.dumps(
                dict(
                    **metrics,
                    **details,
                    additional_refusals=2 * len(batches),
                    restored=len(batches),
                )
            ),
            flush=True,
        )
