"""M4 service upgrade rehearsal. Requires the complete repository history."""

from __future__ import annotations

import argparse
from contextlib import closing
from hashlib import sha256
import json
import os
from pathlib import Path
import platform
import sqlite3
import subprocess
import sys
import tempfile
from time import monotonic, monotonic_ns, sleep

BASELINE = "31d0532a3ed8647a9562b51bcfce3cab38d46f32"
ROOT = Path(__file__).resolve().parents[1]


def read(*cmd, cwd=ROOT):
    return subprocess.check_output(cmd, cwd=cwd, text=True).strip()


def trace(owner):
    call = owner.client().call
    deadline = monotonic() + 15
    while monotonic() < deadline:
        result = call({"op": "trace", "request_id": "analyze"})
        if result["progress"]["trace"]["complete_evidence"]:
            return result
        sleep(0.05)
    raise TimeoutError("incomplete application or storage")


def schemas(root):
    result = {}
    for role in ("world", "events", "dag", "gateway"):
        path = (root / role / "state.sqlite").as_uri() + "?mode=ro"
        with closing(sqlite3.connect(path, uri=True)) as db:
            result[role] = db.execute("select schema_no from identity").fetchone()[0]
    return result


def old_process(root, exe, op):
    from qmtl_runtime.deployment import Deployment
    from qmtl_runtime.transport import Failure
    from qmtl_runtime.journal import SCHEMA

    assert SCHEMA == 2
    if op == "seed":
        dags = json.loads((ROOT / "contracts/fixtures/data_dag.json").read_bytes())["input"]
        with Deployment(root, exe, mode="pseudo-distributed") as owner:
            for key in ("publish", "analyze"):
                owner.client().call(dict(op="submit", request_id=key, world="research", dag=dags[key]))
            return trace(owner)
    try:
        with Deployment(root, exe, mode="pseudo-distributed"):
            raise AssertionError("rollback reopened a migrated journal")
    except Failure as failure:
        assert failure.code == "configuration_mismatch"
        return {"reason": failure.code, "stage": failure.stage}


def legacy(source):
    source.mkdir()
    export = subprocess.check_output(
        [
            "git",
            "archive",
            BASELINE,
            "python",
            "core",
            "app",
            "test",
            "qmtl-core.cabal",
            "cabal.project",
            "cabal.project.freeze",
        ],
        cwd=ROOT,
    )
    subprocess.run(["tar", "-x", "-f", "-"], cwd=source, input=export, check=True)
    subprocess.run(
        ["cabal", "build", "--offline", "exe:qmtl-kernel"], cwd=source, stdout=sys.stderr, check=True
    )
    return Path(read("cabal", "list-bin", "exe:qmtl-kernel", cwd=source))


def check(directory, path):
    from qmtl_runtime.deployment import Deployment
    from qmtl_runtime.journal import SCHEMA
    from qmtl_runtime.transport import Failure

    source = directory / "M4"
    old = legacy(source)
    project = directory / "runs"

    def old_client(action):
        output = subprocess.check_output(
            [
                sys.executable,
                "-P",
                Path(__file__).resolve(),
                "--legacy",
                action,
                "--project",
                project,
                "--kernel",
                old,
            ],
            cwd=source,
            env={**os.environ, "PYTHONPATH": str(source / "python"), "QMTL_KERNEL": str(old)},
        )
        return json.loads(output)

    def elapsed(ns):
        return (monotonic_ns() - ns) // 1000

    initial = old_client("seed")
    before = schemas(project)
    assert set(before.values()) == {2}

    class StopAfterEvents(Deployment):
        def start(self, role):
            if role == "dag":
                raise Failure("cancelled", stage="cut")
            super().start(role)

    start = monotonic_ns()
    try:
        with StopAfterEvents(project, path, mode="distributed"):
            raise AssertionError("missed migration cut")
    except Failure as failure:
        assert failure.code == "cancelled" and failure.stage == "cut"
    delay = elapsed(start)
    middle = schemas(project)
    assert middle == {"world": SCHEMA, "events": SCHEMA, "dag": 2, "gateway": 2}
    partial_rollback = old_client("refuse")
    assert schemas(project) == middle
    start = monotonic_ns()
    with Deployment(project, path, mode="distributed") as active:
        after = trace(active)
        restored = elapsed(start)
        left, right = [a["progress"]["trace"] for a in (initial, after)]
        assert initial["receipt"] == after["receipt"]
        assert left["events"] == right["events"]
        assert left["current_artifact"] != right["current_artifact"]
        assert right["applied"] == right["ack"] == 20
        assert not active.client().call(dict(op="ready"))["trading"]
        current = active.kernel
        active.stop("world")
        active.kernel = old
        try:
            active.start("world")
            raise AssertionError("mixed build accepted")
        except Failure as error:
            assert error.code == "configuration_mismatch"
            mixed = {"code": error.code, "stage": error.stage}
        active.kernel = current
        active.start("world")
        assert trace(active)["receipt"] == initial["receipt"]
    final = schemas(project)
    assert set(final.values()) == {SCHEMA}
    rollback = old_client("refuse")
    assert schemas(project) == final
    return dict(
        baseline=BASELINE,
        revision=read("git", "rev-parse", "HEAD"),
        platform=platform.platform(),
        baseline_kernel=sha256(old.read_bytes()).hexdigest(),
        kernel=sha256(path.read_bytes()).hexdigest(),
        old_artifact=left["current_artifact"],
        new_artifact=right["current_artifact"],
        before=before,
        partial=middle,
        final=final,
        partial_rollback=partial_rollback,
        rollback=rollback,
        mixed_build=mixed,
        receipt_matching=True,
        history_matching=True,
        applied=right["applied"],
        ack=right["ack"],
        interrupted_after_us=delay,
        restored_us=restored,
        generations=[left["generation"], right["generation"]],
        trade=False,
    )


def main():
    if not __debug__:
        raise RuntimeError("rehearsal requires assertions")
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--legacy", choices=["seed", "refuse"])
    p.add_argument("--project", type=Path)
    p.add_argument("--kernel", type=Path)
    options = p.parse_args()
    if options.legacy:
        print(json.dumps(old_process(options.project, options.kernel, options.legacy)))
    else:
        path = options.kernel or Path(os.environ["QMTL_KERNEL"])
        with tempfile.TemporaryDirectory() as folder:
            print(json.dumps(check(Path(folder).resolve(), path), sort_keys=True, indent=2))


if __name__ == "__main__":
    main()
