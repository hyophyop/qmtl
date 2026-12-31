"""DAG Manager. Resolve once, journal the selection, then subscribe."""

from __future__ import annotations

import sqlite3
import time

from .admission import Admit
from .config import Settings, validate_peer
from .kernel import Kernel
from .markets import Markets
from .forecast import Studies
from .paper import Paper
from .campaign import Campaigns
from .subscriptions import Subscriptions
from .recording import stage_control
from .evidence import Applications, reconcile
from .transport import Failure, REMEDIES, decode, encode, fields, identifier

DDL = """
create table if not exists runs (
 run text primary key, subject text not null, world text not null,
 kind text not null, logical blob not null, dag blob not null, binding blob,
 outcome blob, active integer not null default 1
);
create table if not exists catalog (
 revision integer primary key autoincrement, feed text unique references runs(run),
 subject text not null, tags blob not null
);
create table if not exists applied (
 run text references runs(run), n integer, result blob not null, primary key(run,n)
);
"""


def held(error: Failure, **extra) -> dict:
    return {
        "complete": False,
        "state": error.code,
        "stage": error.stage,
        "next": error.remedy,
        "evidence": error.context,
        **extra,
    }


def progress(position: dict) -> str:
    if not position["storage"]:
        return "storage_unavailable"
    if position["published"] > position["contiguous"]:
        return "waiting_history"
    return "history_ready"


def analyse_state(observations: dict, length: int) -> str:
    if observations["missing"] is not None:
        return "gap"
    if observations["contiguous"] == length:
        return "complete"
    return "following"


def verify_completion(result: dict, position: dict | None) -> None:
    results = result.get("results")
    if not isinstance(results, list) or not results:
        raise Failure("invalid_checkpoint", stage="application")
    sequence = list(range(1, len(results) + 1))
    if (
        result.get("ack") != len(results)
        or result.get("contiguous") != len(results)
        or result.get("applied") != sequence
    ):
        raise Failure("invalid_checkpoint", stage="application")
    if position is not None and (
        position.get("ack") != result["ack"] or position.get("boundary") != result.get("boundary")
    ):
        raise Failure("invalid_checkpoint", stage="ack")


class Runs:
    def __init__(self, settings: Settings, db: sqlite3.Connection, kernel: Kernel, admit: Admit):
        self.settings = settings
        self.db = db
        self.kernel = kernel
        self.admit = admit
        self.events = settings.channel("events")
        self.last = 0.0
        db.executescript(DDL)
        self.studies = Studies(settings, db, kernel)
        self.apps = Applications(db)
        self.paper = Paper(settings, db, kernel)
        self.campaigns = Campaigns(settings, db, kernel)
        self.subscriptions = Subscriptions(db, kernel)
        self.markets = Markets(db, settings.artifact, admit)
        self.pause_ack = False

    def _grant(self, job: sqlite3.Row, action: str) -> dict:
        return self.admit(job["subject"], job["world"], action)

    def _events(self, body: dict) -> dict:
        try:
            return self.events.call(body)
        except Failure as error:
            if error.code == "connection_failed":
                raise Failure("events_unavailable", stage="events") from None
            raise

    def _status(self, subject: str) -> dict:
        try:
            validate_peer(self.events, "events", self.settings.mode)
            status = self._events({"op": "status"})
        except Failure as error:
            if error.code == "configuration_mismatch":
                raise
            return {"events": False, "storage": False, "positions": []}
        positions = []
        for row in self.db.execute("select feed from catalog where subject=?", (subject,)):
            pos = self._events({"op": "position", "feed": row["feed"]})
            positions.append(
                {
                    k: pos[k]
                    for k in (
                        "source_key",
                        "published",
                        "contiguous",
                        "max_seen",
                        "missing",
                        "storage",
                        "generation",
                    )
                }
            )
        return {**status, "positions": positions}

    def _publish(self, job: sqlite3.Row, previous: dict | None) -> dict:
        run = job["run"]
        plan = decode(job["logical"])
        if previous and previous.get("stream") == run:
            position = self._events({"op": "position", "feed": run})
        else:
            position = self._events({"op": "publish", "feed": run, "owner": job["subject"]})
        with self.db:
            self.db.execute(
                "insert or ignore into catalog(feed,subject,tags) values (?,?,?)",
                (run, job["subject"], encode(plan["tags"])),
            )
        state = progress(position)
        return {
            "state": state,
            "stream": run,
            "version": 1,
            "tags": plan["tags"],
            "unit": "ticks",
            "complete": state == "history_ready" and position["contiguous"] == position["length"],
            "first_result": bool(position["published"]),
            "next": REMEDIES.get(state),
            **{k: v for k, v in position.items() if k != "history"},
        }

    def _resolve(self, job: sqlite3.Row) -> dict:
        if job["binding"] is not None:
            return decode(job["binding"])
        rows = list(
            self.db.execute(
                "select * from catalog where subject=? order by revision", (job["subject"],)
            )
        )
        binding = self.kernel(
            "match",
            tags=decode(job["logical"])["tags"],
            version=max((r["revision"] for r in rows), default=1),
            catalog=[[r["feed"], 1, decode(r["tags"])] for r in rows],
        )
        with self.db:
            self.db.execute(
                "update runs set binding=? where run=? and binding is null",
                (encode(binding), job["run"]),
            )
        return binding

    def _analyse(self, job: sqlite3.Row) -> dict:
        binding = self._resolve(job)
        run = job["run"]
        feed = binding["stream"]
        prior = self.apps.effects(run)
        if self.pause_ack and prior:
            return held(
                Failure("pending_ack", stage="application"), binding=binding, contiguous=len(prior)
            )
        try:
            delivery = self._events({"op": "delivery", "feed": feed, "run": run})
            received = time.time_ns()
            if (
                delivery["source_key"] != ["demo", feed, 1, self.settings.project]
                or delivery["run"] != run
                or delivery["ack"] > len(prior)
            ):
                raise Failure("invalid_checkpoint", stage="delivery")
            # The authenticated subject's current grant governs new delivery
            # and reads of a result, independently of the original receipt.
            self._grant(job, "analyze")
            observed = self.kernel(
                "observe",
                source_key=delivery["source_key"],
                dag=decode(job["dag"]),
                history=delivery["history"],
                live=delivery["live"],
                resume=bool(prior),
            )
            if observed["results"][: len(prior)] != prior:
                raise Failure("invalid_checkpoint", stage="application")
        except Failure as error:
            if error.code == "conflict" and error.stage == "observe":
                history = {q[0]: q for q in delivery["history"]}
                seq = next(
                    (r[0] for r in delivery["live"] if r[0] in history and history[r[0]] != r), None
                )
                return held(error, binding=binding, conflict=seq, contiguous=len(prior))
            return held(error, binding=binding, contiguous=len(prior))
        self.apps.record(run, delivery, received, len(prior), observed["results"])
        if self.pause_ack:
            return held(
                Failure("pending_ack", stage="application"),
                binding=binding,
                contiguous=observed["contiguous"],
            )
        # Redelivery after an interrupted ack compares the immutable prefix
        # before appending. Only a committed effect can be acknowledged.
        ack = self._events(
            {"op": "ack", "feed": feed, "run": run, "position": observed["contiguous"]}
        )
        if ack["ack"] != observed["contiguous"]:
            raise Failure("invalid_checkpoint", stage="ack")
        state = analyse_state(observed, delivery["length"])
        return {
            "state": state,
            "complete": state == "complete",
            "binding": binding,
            "producer_run": feed,
            "boundary": delivery["boundary"],
            "ack": ack["ack"],
            "source_key": delivery["source_key"],
            "published": delivery["published"],
            "history": [r[0] for r in delivery["history"]],
            "live": [r[0] for r in delivery["live"]],
            "inputs": delivery["history"]
            + [r for r in delivery["live"] if r[0] > delivery["boundary"]],
            "first_result": bool(observed["results"]),
            "next": REMEDIES.get(state),
            "warmup": [n for n, _, v in observed["results"] if v is None],
            **{k: v for k, v in observed.items() if k != "new"},
        }

    def _trace(self, job: sqlite3.Row, result: dict) -> dict:
        run = job["run"]
        analysis = job["kind"] == "analyze"
        if analysis and not job["binding"]:
            raise Failure("waiting_input", stage="trace")
        feed = decode(job["binding"])["stream"] if analysis else run
        trace = self._events({"op": "trace", "feed": feed, "run": run})
        if trace["source_key"] != ["demo", feed, 1, self.settings.project]:
            raise Failure("wrong_session", stage="trace")
        expected = None
        if analysis:
            expected = self.kernel(
                "observe",
                dag=decode(job["dag"]),
                source_key=trace["source_key"],
                history=[event["row"] for event in trace["events"]],
                live=[],
                resume=False,
            )["results"]
        effects = self.apps.effects(run)
        if analysis and result.get("complete"):
            verify_completion(result, trace["binding"] or {})
            if effects != result["results"]:
                raise Failure("invalid_checkpoint", stage="application")
        return reconcile(trace, expected, effects, self.apps.deliveries(run))

    def _cached(self, job: sqlite3.Row, result: dict) -> dict:
        if job["kind"] == "analyze" and result.get("complete"):
            try:
                verify_completion(result, self._checkpoint(job))
                self.apps.verify(job["run"], result["results"])
            except Failure as error:
                return held(error)
        return result

    def _checkpoint(self, job: sqlite3.Row) -> dict | None:
        try:
            return self._events(
                {"op": "checkpoint", "feed": decode(job["binding"])["stream"], "run": job["run"]}
            )
        except Failure as error:
            # Stored results remain readable during an Events outage. A read never pins
            # a subscription or writes another acknowledgement.
            if error.code != "events_unavailable":
                raise
            return None

    def _advance(self, job: sqlite3.Row) -> dict:
        previous = decode(job["outcome"]) if job["outcome"] else None
        if previous and not job["active"]:
            return self._cached(job, previous)
        try:
            self._grant(job, job["kind"])
            if job["kind"] == "publish":
                result = self._publish(job, previous)
            else:
                result = self._analyse(job)
        except Failure as error:
            result = held(error)
        if result != previous:
            with self.db:
                self.db.execute(
                    "update runs set outcome=?,active=? where run=?",
                    (encode(result), int(not result["complete"]), job["run"]),
                )
        return result

    def tick(self) -> None:
        now = time.monotonic()
        if now - self.last < 0.05:
            return
        self.last = now
        self.markets.tick()
        for job in list(self.db.execute("select * from runs where active=1")):
            self._advance(job)

    def handle(self, peer: str, request: dict, admin: bool) -> dict:
        if admin:
            if request["op"] in ("subscription", "placement"):
                return self.subscriptions.handle(request)
            if request["op"] == "hold_stage":
                self.paper.pause = stage_control(request, gateway=False)
                return {"stage": self.paper.pause}
            fields(request, {"op", "paused"})
            if request["op"] != "pause_ack" or type(request["paused"]) is not bool:
                raise Failure("forbidden")
            self.pause_ack = request["paused"]
            return {"paused": self.pause_ack}
        op = request["op"]
        if op == "market":
            return self.markets.handle(request)
        if op == "study":
            self._grant(request, "lookup")
            return self.studies.handle(request)
        if op == "campaign":
            return self.campaigns.handle(request, self.paper.pause)
        if op == "compare_paper":
            return self.paper.compare(request)
        if op == "paper":
            return self.paper.handle(request)
        if op == "status":
            fields(request, {"op", "subject"})
            return self._status(identifier(request["subject"]))
        fields(request, {"op", "run", "subject", "world"}, {"dag"})
        run = identifier(request["run"])
        subject = identifier(request["subject"])
        world = identifier(request["world"])
        if op == "run":
            fields(request, {"op", "run", "subject", "world", "dag"})
            logical = self.kernel("plan", dag=request["dag"])
            with self.db:
                self.db.execute(
                    """insert or ignore into runs(run,subject,world,kind,logical,dag)
                                    values(?,?,?,?,?,?)""",
                    (run, subject, world, logical["kind"], encode(logical), encode(request["dag"])),
                )
        elif op not in ("result", "trace"):
            raise Failure("unsupported_operation")
        job = self.db.execute(
            "select * from runs where run=? and subject=? and world=?", (run, subject, world)
        ).fetchone()
        if not job:
            raise Failure("not_found", stage="dag")
        self._grant(job, "lookup")
        if op == "run":
            if job["logical"] != encode(logical):
                raise Failure("request_conflict", stage="dag")
            return self._advance(job)
        result = decode(job["outcome"]) if job["outcome"] else held(Failure("outcome_unknown"))
        if op == "trace":
            return {**result, "trace": self._trace(job, result)}
        return self._cached(job, result)
