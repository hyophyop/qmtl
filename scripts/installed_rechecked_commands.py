"""Compare the same retained command cases in all four installed clients."""

import json
from pathlib import Path

from installed_run_progress import check_batches
from qmtl import Cross, Recording, campaign
from qmtl_runtime.authoring import summary
from rechecked_command_cases import observation


def check_rechecked(folder, rust, channel, world):
    spec = json.loads(Path(__file__).with_name("rechecked_commands.json").read_bytes())
    data, expected = spec["input"], spec["expected"]
    handle = world.submit(
        Cross("X", "Y", 2, 1, 100),
        action=campaign("joint", "pair"),
        data=Recording(spec["recording"]),
        request_id="probe-recheck",
    )
    health, lookup = dict(op="health"), dict(op="lookup", run=handle.run)
    base = channel.call(lookup)
    assert base["progress"]["simulation"]["orders"] == data["orders"]
    script = [(health, dict(ok=True, value=channel.call(health)), 0)]
    outcomes = []

    def add(payload, valid):
        script.append((lookup, dict(ok=True, value=payload), 0))
        current = payload["progress"]
        outcomes.append(
            [handle.run, current["state"], current["stage"], False] if valid else "invalid_response"
        )

    def wire(case, *, legacy=True):
        p = observation(base["progress"], data, case)
        if legacy:
            # These historical prefixes predate the trail. Mixing a later
            # review with the original candidate's trail is a separate refusal.
            del p["lifecycle"]
            del p["decision"]["candidate_hold"]
        return {**base, "progress": p, "summary": summary(base["receipt"], p)}

    add(wire("too_early"), False)
    # The second reopen establishes the handle for all subsequent waits.
    script.append((lookup, dict(ok=True, value=base), 0))
    for case in data["cases"]:
        add(wire(case), case in expected["retain"])
    add(wire("first", legacy=False), False)
    add(wire("no_post"), False)
    add(base, True)
    check_batches(
        folder,
        rust,
        [[str(handle.reference()), len(outcomes) - 3]],
        script,
        outcomes,
        stage="rechecked_commands",
        retained=len(expected["retain"]),
        refused=len(expected["refuse"]), stale_trail=1,
    )
