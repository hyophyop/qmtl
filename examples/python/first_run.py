"""Run this file with the installed Python SDK and a new project path."""

import json
import sys
from qmtl import ObserveThree, PublishDemo, Session, Tags

tags = Tags(["demo", "quote"])
publish = PublishDemo(tags)
analyze = ObserveThree(tags)
with Session.local(sys.argv[1]) as session:
    first = session.submit(publish, request_id="publish")
    session.submit(analyze, request_id="analyze")
    result = session.wait("analyze")
    print(json.dumps({"publish": first, "analyze": result}))
