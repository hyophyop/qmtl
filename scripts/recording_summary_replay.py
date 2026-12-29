"""Compare campaign summaries on the same paper inputs and a read-only port."""

import argparse
from collections import Counter
import json
from hashlib import sha256
from pathlib import Path
import tempfile

from installed_recording_summary import capture, earlier, script_for
from installed_run_progress import read_batches
from qmtl import Failure, Session
from qmtl.session import _validated_run
from qmtl.world import _run
from run_row_sweep import BOUNDARIES, changes
from qmtl_runtime.deployment import Deployment
from qmtl_runtime.owner import kernel_path, profile
from qmtl_runtime.transport import encode
from scripts.recording_summary_cases import bundle


def recorded(spec):
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        with Deployment(root / "project", kernel_path(), mode="distributed", diagnostics=True) as owner:
            path = root / "connect.json"
            path.write_bytes(encode(profile(owner.client(), owner.mode)))
            path.chmod(0o600)
            with Session.connect(path) as session:
                return capture(owner, session.world("paper"), spec)


def classify(results, expected):
    counts = Counter()
    accepted = []
    for (key, good), got in zip(expected, results, strict=True):
        if key is None:
            assert got == good
            counts["normal"] += 1
        elif got == good:
            accepted.append(".".join(key))
            counts["accepted"] += 1
        elif key[0] == "wait" and got == "timeout":
            counts["timeout"] += 1
        else:
            assert got == "invalid_response", (key, got)
            counts[got] += 1
    return dict(outcomes=dict(counts), accepted=accepted)


# Exercise the source fields behind otherwise well-formed summary counters.
RELATED = {
    "missing_plan": ["draft", "progress.simulation.orders"],
    "bad_simulated_size": ["draft", "progress.simulation.orders.0.4", True],
    "other_simulated_order": ["draft", "progress.simulation.orders.2.0", "O11"],
    "duplicate_simulated_order": ["draft", "progress.simulation.orders.2.0", "O8"],
    "conflicting_size": ["draft", "progress.rows.6.event.lots", 2],
    "extra_fill_id": ["draft", "progress.rows.6.event.id", "F9"],
    "missing_release_size": ["zero", "progress.posted.4.3", None],
    "wrong_release_size": ["zero", "progress.posted.4.3", 1],
    "wrong_release_row": ["zero", "progress.posted.4.0", 2],
    "wrong_fill_row": ["pending", "progress.posted.4.0", 7],
    "other_fill_target": ["pending", "progress.posted.4.3", "O10"],
    "prior_fill": ["pending", "progress.posted.4.0", 1],
    "missing_pending": ["pending", "progress.account.ledger.outstanding", {}],
    "wrong_debt": ["settled", "progress.account.ledger.book.5", 1],
    "wrong_receivable": ["settled", "progress.account.ledger.book.4", 1],
    "wrong_world": ["settled", "progress.account.summary.6", 91],
    "wrong_slot_shape": ["settled", "progress.account.ledger.by_owner.main", [90]],
    "amount_overflow": ["settled", "progress.account.ledger.by_owner.main.2", 1 << 63],
    "owner_absent": ["settled", "progress.account.members", []],
    "missing_advice": ["draft", "summary.next"],
}


def variants(actual):
    p, summary = actual["progress"], actual["summary"]
    for record in changes(summary["recording"]):
        yield dict(actual, summary=dict(summary, recording=record))
    for key in ("simulation", "account", "posted", "next"):
        for value in BOUNDARIES:
            yield dict(actual, progress=dict(p, **{key: value}))
    account = p["account"]
    for ledger in changes(account["ledger"]):
        yield dict(actual, progress=dict(p, account=dict(account, ledger=ledger)))
    for index, posting in enumerate(p["posted"]):
        for i in range(len(posting)):
            for value in BOUNDARIES:
                journal = p["posted"].copy()
                journal[index] = [*posting[:i], value, *posting[i + 1:]]
                yield dict(actual, progress=dict(p, posted=journal))


def sweep(label, reply):
    receipt = reply["receipt"]
    key = dict(op="lookup", run=receipt["run"])
    outcomes = bytearray()
    for edited in variants(reply):
        for data in (edited, earlier(edited)):
            try:
                _run(None, _validated_run(data, key, receipt["project"]))
            except Failure as failure:
                assert failure.code == "invalid_response"
                outcomes.append(0)
            else:
                outcomes.append(1)
    return dict(
        case=label, observations=len(outcomes), accepted=sum(outcomes),
        digest=sha256(outcomes).hexdigest(),
    )


def compare(reader, spec, data):
    batches, script, expected = script_for(spec, *data)
    with tempfile.TemporaryDirectory() as tmp:
        for report, details in read_batches(Path(tmp), reader, batches, script):
            print(json.dumps(dict(**details, **classify(report, expected))), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("sample", type=Path, help="Temporary file in a private directory")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--capture", action="store_true")
    group.add_argument("--sweep", action="store_true")
    group.add_argument("--reader", type=Path)
    parser.add_argument("--related", action="store_true")
    if not __debug__:
        parser.error("Keep assertions enabled.")
    args = parser.parse_args()
    example = bundle()
    if args.capture:
        with args.sample.open("x") as file:
            json.dump(recorded(example), file)
    else:
        data = json.loads(args.sample.read_bytes())
        if args.sweep:
            for case, (_, reply) in data[1].items():
                if "recording" in reply["summary"]:
                    print(json.dumps(sweep(case, reply)), flush=True)
        else:
            if args.related:
                example["input"]["edits"] = RELATED
            compare(args.reader.resolve(), example, data)
