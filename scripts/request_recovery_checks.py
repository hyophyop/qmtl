"""Verify uncertain requests with only installed clients and read-only observations."""

import json
import shutil
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

from .sdk_conformance import (
    FIXTURES,
    Installed,
    control,
    emit,
    external,
    read_json,
)
from .trace_comparison_checks import readers
from .world_checks import clients, lose

AUTHOR = json.loads((FIXTURES / "strategy_authoring.json").read_bytes())
SPEC = json.loads((FIXTURES / "request_recovery.json").read_bytes())
SOURCE, WANT = SPEC["input"], SPEC["expected"]


def after_acceptance(install, python, rust):
    recipe = AUTHOR["input"]["recovery"]
    expected = AUTHOR["expected"]["recovery"]
    key = recipe["id"]
    with external(install, "lost-evaluation") as (profile, path):
        control(path, "hold_stage", service="gateway", stage="accepted")
        lost = lose(install, python, profile, path, key, "lose_evaluation")
        assert control(path, "lose_response", fault="finish") == {"matches": 1}
        control(path, "crash", service="gateway")
        control(path, "start", service="gateway")
        original, retry = install.invoke([*rust, profile, "explicit", key])
        assert original == retry
        assert original["action"] == "evaluate" and original["data"] == "day1@7"
        assert original["request_id"] == key and original["live"] is False
        events = [
            ["outcome_unknown", lost],
            ["found", original["run"]],
            ["original_receipt", retry["run"]],
            install.invoke([*python, profile, "worker", key]),
            install.invoke([*rust, profile, "revision", key]),
            install.invoke([*python, profile, "timeout", key]),
        ]
        control(path, "permission", read=False)
        assert install.invoke([*rust, profile, "denied", key]) == {"denied": True}
        events.append(["read_revoked"])
        assert events == [
            [original["run"] if item == recipe["run"] else item for item in event]
            for event in expected["responses"]
        ], events
        return len(events)


def preserve(install, python, profile, path, keys):
    with subprocess.Popen(
        [*python, profile, "stage", json.dumps(keys)],
        cwd=install.root,
        env=install.env,
        stdout=subprocess.PIPE,
        stdin=subprocess.PIPE,
    ) as client:
        try:
            assert read_json(client) == ["day1@7"] * len(keys)
            for read in (False, True):
                control(path, "permission", read=read)
            output, _ = client.communicate(b"submit\n", timeout=60)
            assert client.returncode == 0 and sorted(keys) == json.loads(output)
        finally:
            if client.poll() is None:
                client.kill()


def snapshot(root):
    return {
        path.relative_to(root): (path.stat().st_mode, path.read_bytes())
        for path in root.glob(".qmtl-requests-*/*.qref")
    }


def before_acceptance(install, python, profile, control_path, scratch):
    clients = readers(install)
    observations = {}
    keys = {label: SOURCE["request"] if label == "data" else label for label in SOURCE["other"]}

    def device(name):
        folder = scratch / name
        folder.mkdir(mode=0o700)
        return shutil.copy2(profile, folder / "paper.json")

    local = device("original")
    other = device("submitter")
    blank = device("empty")
    preserve(install, python, local, control_path, list(keys.values()))
    (folder,) = local.parent.glob(".qmtl-requests-*")

    def reference(key):
        return folder / (key.encode().hex() + ".qref")

    def check(label, path, key):
        before = snapshot(path.parent)
        results = [
            install.invoke([*cmd, mode, path, key]) for cmd in clients for mode in ("sync", "async")
        ]
        assert snapshot(path.parent) == before
        assert all(result == results[0] for result in results)
        result = results[0]
        observations[label] = result.get("error", result.get("data"))
        assert observations[label] == WANT["cases"][label], (label, observations[label])
        if "error" not in result:
            assert result["request_id"] == key and result["live"] is False
        return result

    key = keys["data"]
    saved = reference(key)
    original = saved.read_bytes()
    check("before", local, key)
    saved.write_bytes(original[:-1])
    check("before_damaged", local, key)
    saved.write_bytes(original)
    receipts = {}
    for label, edit in SOURCE["other"].items():
        args = [keys[label], SOURCE["local"] | edit]
        receipts[label] = install.invoke([*python, other, "other", json.dumps(args)])
    control(control_path, "crash", service="gateway")
    control(control_path, "start", service="gateway")

    for label in ("data", "action", "plan", "placement"):
        check(label, local, keys[label])
    same = keys["same"]
    assert check("alias", local, same) == check("same", other, same) == receipts["same"]
    assert check("empty", blank, key) == receipts["data"]
    foreign = blank.parent / (".qmtl-requests-" + "0" * 64)
    foreign.mkdir(mode=0o700)
    (foreign / saved.name).write_bytes(b"torn")
    assert check("other_scope", blank, key) == receipts["data"]

    saved.write_bytes(original[:-1])
    assert check("other_id", local, same) == receipts["same"]
    match = reference(same)
    match.chmod(0o644)
    check("unreadable", local, same)
    match.chmod(0o600)
    match.write_bytes(b"torn")
    check("damaged", local, same)
    control(control_path, "permission", read=False)
    check("revoked", other, key)
    check("revoked_damaged", local, same)
    assert observations == WANT["cases"]
    return len(observations)


def request_recovery_checks(install: Installed):
    python, rust = clients(install)
    events = after_acceptance(install, python, rust)
    with external(install, "uncertain") as (profile, path):
        with TemporaryDirectory(dir=install.root) as folder:
            cases = before_acceptance(install, python, profile, path, Path(folder))
    emit(stage="request_recovery", cases=cases, lookups=4 * cases, events=events, trade=False)
