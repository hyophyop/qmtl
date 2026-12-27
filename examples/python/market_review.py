"""Author-only X/Y walkthrough. The operator owns approval and activation."""

import json
import sys
from pathlib import Path

from qmtl import Cross, Failure, Recording, Session, campaign, simulate, worker


def perform(profile, action, tape, key):
    strategy = Cross("X", "Y", 2, 1, 100)
    if action == "declare":
        return strategy.wire()
    with Session.connect(profile) as session:
        if action == "ready":
            return session.ready()["campaign"]
        world = session.world("paper")
        if action in ("lookup", "resume"):
            run = world.lookup(key)
            if action == "resume":
                run = run.resume()
        else:
            data = Recording.read(Path(tape).read_bytes())
            if action == "simulate":
                plan = world.request(
                    strategy, data=data, action=simulate, placement=worker, request_id=key
                )
            elif action == "evaluate":
                plan = world.request(strategy, data=data, request_id=key)
            elif action in ("explain", "campaign"):
                plan = world.request(
                    strategy, data=data, action=campaign("joint", "pair"), request_id=key
                )
                if action == "explain":
                    return plan.explain().details
            else:
                raise ValueError("Unknown action")
            run = plan.submit()
        return dict(receipt=run.receipt, progress=run.result(), summary=run.summary())


if __name__ == "__main__":
    try:
        result = perform(*sys.argv[1:])
    except Failure as failure:
        if failure.code != "unsupported_capability":
            raise
        result = dict(error=failure.code, context=failure.context)
    print(json.dumps(result, sort_keys=True, separators=(",", ":")))
