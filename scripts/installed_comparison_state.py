"""Compare the same two installed handles again after a contradictory reply."""

from collections import Counter
import json
from pathlib import Path
import subprocess

from installed_wait_deadline import connected, peer
from qmtl import Failure, Recording, evaluate, read_strategy, simulate
from qmtl_runtime.transport import encode
from comparison_state_cases import edits, reverse, sides, verify


def recorded(world, spec, name):
    a, b, tape = sides(spec, name)
    runs = [
        world.submit(read_strategy(encode(raw)), data=Recording(tape), action=mode).wait()
        for raw, mode in ((a, evaluate), (b, simulate))
    ]
    left, right = runs
    report = left.compare(right)
    verify(spec, name, report)
    assert right.compare(left) == reverse(report)
    return left, right, report


def responses(spec, channel, world):
    script, batches, expected = [], [], []

    def respond(body, reply):
        script.append((body, dict(ok=True, value=reply), 0))

    health = dict(op="health")
    respond(health, channel.call(health))
    for name in spec["input"]["cases"]:
        left, right, report = recorded(world, spec, name)
        for handle in (left, right):
            lookup = dict(op="lookup", run=handle.run)
            respond(lookup, channel.call(lookup))
        changes = list(edits(spec, name, report))
        batches.append([str(left.reference()), str(right.reference()), len(changes) + 2])
        # Reuse these handles on both sides, including a clean reply after the last error.
        for label, item in [(None, report), *changes, (None, report)]:
            for a, b, reply in ((left, right, item), (right, left, reverse(item))):
                respond(dict(op="compare", world="paper", left=a.run, right=b.run), reply)
                expected.append((label, reply))
    labels = sorted(key for key, _ in expected if key)
    assert labels == sorted(list(spec["input"]["reports"]) * 2)
    return batches, script, expected


def python_reads(path, batches, asynchronous):
    replies = []
    with connected(path, asynchronous) as (world, invoke):
        for a, b, count in batches:
            left, right = invoke(world.reopen(a)), invoke(world.reopen(b))
            for _ in range(count):
                for first, second in ((left, right), (right, left)):
                    try:
                        replies.append(invoke(first.compare(second)))
                    except Failure as error:
                        replies.append(error.code)
    return replies


def outcomes(replies, expected):
    changed = Counter()
    restored = 0
    for actual, (label, reply) in zip(replies, expected, strict=True):
        if label is None:
            assert actual == reply
            restored += 1
        elif actual == reply:
            changed["accepted"] += 1
        else:
            assert isinstance(actual, str), label
            changed[actual] += 1
    return restored, dict(sorted(changed.items()))


def replay(folder, rust, batches, script, expected):
    profile = folder / "comparison.json"
    for lang in ("python", "rust"):
        for asynchronous in (False, True):
            with peer(profile, script) as calls:
                if lang == "python":
                    replies = python_reads(profile, batches, asynchronous)
                else:
                    mode = "comparison_async" if asynchronous else "comparison"
                    result = subprocess.run(
                        [rust, profile, mode, "batch"], input=encode(batches),
                        capture_output=True, check=True, timeout=60,
                    )
                    replies = json.loads(result.stdout)
            ordinary, changed = outcomes(replies, expected)
            assert not list(folder.glob(".qmtl-requests-*"))
            yield dict(
                stage="comparison_state", language=lang, asynchronous=asynchronous,
                lookups=2 * len(batches), comparisons=len(expected), normal=ordinary,
                altered=changed, request_bytes=sum(x for x, _, _ in calls),
                response_bytes=sum(y for _, y, _ in calls), trade=False,
            )


def check_comparison_state(folder, rust, channel, world):
    spec = json.loads(Path(__file__).with_name("comparison_state.json").read_bytes())
    for result in replay(folder, rust, *responses(spec, channel, world)):
        assert result["altered"] == {
            spec["expected"]["invalid"]: 2 * len(spec["input"]["reports"])
        }, result
        print(json.dumps(result), flush=True)
