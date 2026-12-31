"""Read complete campaign replies without advancing the recording during checks."""

from copy import deepcopy
import json
from pathlib import Path
import time

from qmtl import Cross, Quotes, Recording, campaign
from qmtl_runtime.transport import encode
if __package__:
    from .summary_observation_cases import EXTENSION
else:
    from summary_observation_cases import EXTENSION


def instruct(owner, handle, action, *, suffix="", **options):
    status = owner.client().call(dict(op="lookup", run=handle.run))["progress"]
    if action == "approve":
        options.update(
            account=status["binding"]["account"], maximum=3,
            expires=time.time_ns() + 300_000_000_000,
        )
    args = dict(
        op="review", action=action, id=handle.request_id + action + suffix,
        proof=status["proof"], run=handle.run, revision=status["decision"]["revision"],
        **options,
    )
    result = owner.operate("world", args)
    assert result["trade"] is False


def check_recording(report, spec, label):
    assert report["live"] is False and report["measured_pnl"] is None
    expected = spec["expected"]
    values = expected["cases"][label]
    if values is None:
        assert "recording" not in report
    else:
        record = dict(zip(expected["columns"], values, strict=True))
        assert encode(report["recording"]) == encode(record)


def capture(owner, world, spec):
    """Capture operator actions before the read-only SDK comparisons."""
    channel = owner.client()
    tapes, data = spec["tapes"], spec["input"]
    observations = {}

    def submit(name, account, slot, *, quotes="quotes"):
        if name in ("draft", "closed", "both_orders"):
            strategy = Cross("X", "Y", 2, 1, 100)
        else:
            strategy = Quotes(*data[quotes])
        return world.submit(
            strategy, data=Recording(tapes[name]), action=campaign(account, slot),
            request_id="account_" + name,
        )

    def lookup(handle):
        return channel.call(dict(op="lookup", run=handle.run))

    def save(label, handle):
        body = lookup(handle)
        assert body["receipt"]["run"] == handle.run
        report = body["summary"]
        check_recording(report, spec, label)
        observations[label] = str(handle.reference()), body
        return body

    def start(handle):
        instruct(owner, handle, "approve")
        instruct(owner, handle, "activate")

    def first_record(handle, label, reader):
        owner.operate("dag", dict(op="hold_stage", stage="first_record"))
        try:
            handle.resume()
            save(label, reader)
        finally:
            owner.operate("dag", dict(op="hold_stage", stage=None))

    save("missing", submit("missing", "history", "missing"))
    save("empty", submit("empty", "history", "empty"))
    pending = submit("draft", "open_pair", "first")
    save("draft", pending)
    start(pending)
    save("active", pending)
    first_record(pending, "first", pending)
    save("pending", pending.resume())
    main = submit("closed", "two_slots", "main")
    start(main)
    save("closed", main.resume())
    zero = submit("zero", "two_slots", "zero")
    save("sibling", zero)
    start(zero)
    first_record(zero, "shared", main)
    save("zero", zero.resume())
    save("settled", main)
    for key in ("loss", "cancel"):
        handle = submit(key, "account_" + key, key)
        start(handle)
        save(key, handle.resume())
    save("evaluation", world.submit(
        Cross("X", "Y", 2, 1, 100), data=Recording(tapes["draft"]), request_id="account_eval"
    ).wait())
    # All four runs reuse O8, C9 and F8 in one account. A full fill may
    # consume the last unit before the final cancellation reaches the book.
    for name, want in spec["expected"].get("two_lots", {}).items():
        handle = submit(name, "split_fills", name, quotes="two_lots")
        start(handle)
        observed = save(name, handle.resume())
        position = observed["progress"]["lifecycle"]["obligations"]
        assert position == dict(orders=want["orders"], owned=want["owned"], charged=3)
    if "both_orders" in spec["expected"]:
        want = spec["expected"]["both_orders"]
        handle = submit("both_orders", "paired", "same_notice")
        start(handle)
        status = save("both_orders", handle.resume())["progress"]
        assert [[p[3], p[2]] for p in status["posted"] if p[1] == "fill"] == want["pairs"]
        assert status["lifecycle"]["obligations"] == dict(orders=[], owned=want["owned"], charged=3)
    assert list(observations) == list(spec["expected"]["cases"])
    return channel.call(dict(op="health")), observations


def edit(payload, path, values):
    """Change a copy of one observation, sometimes changing two matching claims."""
    changed = deepcopy(payload)
    p = changed["progress"]
    if path.startswith("link."):
        path = "progress.account.links." + path.removeprefix("link.")
    match path:
        case "hide.assignment":
            p["account"].update(
                members=[], opening=[], allocation=dict(by_slot={}, charged=0, available=12)
            )
            p["lifecycle"]["obligations"] = None
        case "repeat.link":
            links = p["account"]["links"]
            links.append(deepcopy(links[-1]))
        case "hide.order" | "move.balance":
            if path == "hide.order":
                p["account"]["links"][0]["entries"][0][1] = "R0"
            else:
                p["account"]["ledger"]["outstanding"] = {"R0": 1}
            p["lifecycle"]["obligations"]["orders"] = []
        case "shrink.charge" | "change.charge":
            charge = 0 if path == "shrink.charge" else 2
            allocation = p["account"]["allocation"]
            allocation["available"] += allocation["charged"] - charge
            allocation["by_slot"][p["binding"]["slot"]] = allocation["charged"] = charge
            p["lifecycle"]["obligations"]["charged"] = charge
        case "share.reference" | "steal.balance":
            first, _, _, other, *_ = p["account"]["links"]
            key = first["entries"][0][1]
            if path == "share.reference":
                other["entries"][0][1] = key
            else:
                p["account"]["ledger"]["outstanding"] = {key: 1}
                p["lifecycle"]["obligations"]["orders"] = [[first["reference"], 1, False]]
        case "repeat.fill" | "repeat.release":
            p["posted"].append(deepcopy(p["posted"][4]))
        case "opening.extra" | "opening.repeat":
            rows = p["account"]["opening"]
            rows.append(["other", 1, 400] if path == "opening.extra" else list(rows[-1]))
        case "opening.remove_lot":
            slot = p["binding"]["slot"]
            p["account"]["opening"][0][1] = 0
            p["account"]["ledger"]["by_owner"][slot][0] -= 1
            p["lifecycle"]["obligations"]["owned"] -= 1
        case "split.notice":
            links = p["account"]["links"]
            i = next(i for i, item in enumerate(links) if item["action"] == "fill")
            sibling = links[i]
            assert sibling["run"] != p["binding"]["run"]
            fill, _ = sibling["entries"]
            assert fill[3] == 2
            fill[3], fill[5] = 1, 10
            duplicate = deepcopy(sibling)
            fill, settle = duplicate["entries"]
            fill[1] = settle[2] = "Rsplit"
            settle[1] = "Ssplit"
            links.insert(i + 1, duplicate)
        case "request.reuse":
            first, second, *_ = p["account"]["links"]
            assert first["action"] == "new" and second["action"] in ("amend", "cancel")
            alias = first["reference"]
            second["reference"] = p["posted"][3][2] = p["orders"][1][0] = alias
            p["rows"][second["frame"] - 1]["command"][0] = alias
        case "repeat.member":
            members = p["account"]["members"]
            members.append(deepcopy(members[0]))
        case "both.net":
            p["account"]["ledger"]["by_owner"]["main"][-1] = values[0]
            changed["summary"]["recording"]["confirmed_slot_net"] = values[0]
        case "both.reserved":
            p["account"]["summary"][2] = p["account"]["ledger"]["book"][2] = values[0]
            changed["summary"]["recording"]["account_reserved_lots"] = values[0]
        case "both.simulated_fills":
            p["simulation"]["new_fills"] = values[0]
            changed["summary"]["recording"]["simulated_fills"] = values[0]
        case _:
            *keys, field = path.split(".")
            obj = changed
            for part in keys:
                obj = obj[int(part) if isinstance(obj, list) else part]
            if isinstance(obj, list):
                field = int(field)
            if values:
                (value,) = values
                obj[field] = value
            else:
                del obj[field]
    assert encode(changed) != encode(payload), path
    return changed


def earlier(payload, *, omit=False):
    drop = EXTENSION | {"recording"} if omit else EXTENSION
    return dict(payload, summary={k: v for k, v in payload["summary"].items() if k not in drop})


def edits(spec, label, original):
    for name, (case, path, *values) in spec["input"]["edits"].items():
        if case == label:
            invalid = edit(original, path, values)
            yield ("current", name), invalid
            if name != "missing_recording":
                yield ("earlier", name), earlier(invalid)


def script_for(spec, health, observations):
    batches, expected = [], []
    script = [(dict(op="health"), dict(ok=True, value=health), 0)]
    for label, (token, original) in observations.items():
        run = original["receipt"]["run"]
        status = original["progress"]
        observed = [run, status["state"], status["stage"], status["complete"]]
        normal = [original, earlier(original)]
        if "recording" in original["summary"]:
            normal.append(earlier(original, omit=True))
        invalid = list(edits(spec, label, original))
        bad = edit(original, "summary.recording", [None])
        batches.append([token, len(normal) + len(invalid)])
        for tag, body in [
            (("reopen", label), bad),
            ("handle", original),
            *((None, item) for item in normal),
            *invalid,
            (("wait", label), bad),
            (None, original),
        ]:
            script.append((dict(op="lookup", run=run), dict(ok=True, value=body), 0))
            if tag != "handle":
                expected.append((tag, observed))
    return batches, script, expected


def verify(folder, rust, owner, world):
    from installed_run_progress import read_batches

    spec = json.loads(Path(__file__).with_name("recording_summary.json").read_bytes())
    batches, script, expected = script_for(spec, *capture(owner, world, spec))
    invalid = spec["expected"]["invalid"]
    for report, details in read_batches(folder, rust, batches, script):
        for (key, valid), got in zip(expected, report, strict=True):
            assert got == (invalid if key else valid), (key, valid, got)
        refusals = sum(key is not None for key, _ in expected)
        print(json.dumps(dict(
            stage="recording_summary", restored=len(batches), refusals=refusals,
            normal=len(report) - refusals, **details,
        )), flush=True)
