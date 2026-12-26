"""Fit, forecast and grade the fixed 50 ms example using three receipts."""

import json
import sys

from qmtl import Session
from qmtl.forecast import (
    Account,
    Fit,
    Forecast,
    Grade,
    Limit,
    Model,
    Policy,
    Prediction,
    Quote,
    Series,
    Side,
    Size,
    Standing,
    Status,
)


def study(session):
    source = Series("X", "demo", 1)
    history = (
        Quote(1, 100, 101, 102, 100, 101),
        Quote(2, 150, 151, 152, 101, 103),
        Quote(3, 200, 201, 202, 100, 101),
        Quote(4, 250, 251, 252, 102, 105),
        Quote(5, 300, 301, 302, 103, 105),
        Quote(6, 350, 351, 352, 102, 103),
        Quote(7, 400, 401, 402, 101, 103),
        Quote(8, 450, 451, 452, 102, 105),
        Quote(9, 500, 501, 502, 100, 104),
        Quote(10, 550, 560, 575, 100, 105),
    )
    trained = session.study(Fit(source, history, completed_ms=600), request_id="example-fit")
    limit = Limit(ticks=102, expires_ms=640)
    policy = Policy(1000, 3500, 6500, limit, Size(down_to=1, up_to=8))
    pending = Standing(Status.LIVE, Side.BUY, 2, limit)
    forecast = Forecast(
        source,
        Model.from_run(trained),
        Quote(11, 600, 602, 604, 103, 104),
        cut_ms=610,
        policy=policy,
        account=Account(605, 3, 5, 5, pending),
    )
    decided = session.study(forecast, request_id="example-forecast")
    later = Grade(source, Prediction.from_run(decided), Quote(12, 650, 652, 655, 104, 105), cut_ms=660)
    session.study(later, request_id="example-grade")
    return {kind: session.trace("example-" + kind) for kind in ("fit", "forecast", "grade")}


if __name__ == "__main__":
    match sys.argv[1:]:
        case ["local", project]:
            owner = Session.local(project)
        case ["connect", profile]:
            owner = Session.connect(profile)
        case _:
            raise SystemExit("Use local PROJECT or connect PROFILE")
    with owner:
        print(json.dumps(study(owner)))
