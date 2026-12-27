"""DAG-side public data control plane. Only an explicit resume starts reception."""

from __future__ import annotations

import sqlite3

from . import market_socket
from .admission import Admit
from .market_history import Interruption
from .market_live import Host, Network, View
from .market_plan import MAX_STREAMS, HistoryQuery, Market
from .market_store import (
    DDL,
    Job,
    Phase,
    change,
    check_job,
    commit_pending,
    history_page,
    record,
    replay,
)
from .market_stream import Hold, Reason
from .permissions import Access, admitted, require_current
from .transport import Failure, fields


def _offline(job: Job, cuts: dict | None, reason: str, now: int) -> View:
    # A page serves its fixed historical range. It carries only connection
    # availability offline. Lookup and trace additionally reconcile every cut.
    symbols = {
        name: cuts[name].history.status(at_us=now, active=False)
        if cuts is not None
        else dict(state="inactive", observable=False)
        for name in job.plan.source.symbols
    }
    return View(
        [dict(symbols=list(group), active=0, shortfall=reason) for group in job.plan.source.groups],
        symbols,
        cuts or {},
    )


def _progress(
    job: Job,
    phase: Phase,
    view: View,
    *,
    trace: bool,
    version: int,
    attached: bool,
    page: dict | None,
) -> dict:
    active = sum(g["active"] for g in view.groups)
    if phase == Phase.COMPLETE:
        state = "complete"
    elif any(
        s["state"] in ("recovery_required", Reason.CONFLICT.value, Reason.SESSION.value)
        for s in view.symbols.values()
    ):
        state = "recovery_required"
    elif not attached:
        state = "resume_required" if phase == Phase.STARTED else "planned"
    elif not active:
        state = "connecting"
    elif any(s["observable"] for s in view.symbols.values()):
        state = "following"
    else:
        state = "waiting_input"
    result = dict(
        run=job.run,
        graph=job.plan.graph,
        state=state,
        complete=phase == Phase.COMPLETE,
        active=active,
        requested=job.plan.source.requested,
        groups=view.groups,
        symbols=view.symbols,
        trading=False,
        new_exposure_allowed=False,
    )
    if trace:
        result["trace"] = dict(
            clock="utc_us_monotonic_anchor",
            plan_version=1,
            policy_version=1,
            access_version=version,
            observation=job.plan.logical["observation"],
            send="research_only",
        )
        if page is not None:
            result["trace"]["page"] = page
        else:
            detail = len(view.cuts) <= MAX_STREAMS
            symbols = {}
            for name, cut in view.cuts.items():
                entry = dict(entries=cut.entries, digest=cut.digest)
                if detail:
                    history = cut.history
                    entry.update(
                        latest=history.latest.wire() if history.latest else None,
                        interruption=history.interruption.wire() if history.interruption else None,
                        pending=[p.quote.update for p in history.pending],
                    )
                symbols[name] = entry
            result["trace"]["symbols"] = symbols
    return result


class Markets:
    def __init__(
        self, db: sqlite3.Connection, artifact: str, admit: Admit, *, network: Network | None = None
    ):
        self.db = db
        db.executescript(DDL)
        db.execute(market_socket.BUDGET)
        self.artifact = artifact
        self.admit = admit
        path = db.execute("pragma database_list").fetchone()[2]
        self.network = network or Network(path, market_socket.clock())
        self.host: Host | None = None
        self.attached: dict[str, tuple[str, Access]] = {}

    def close(self):
        if self.host:
            self.host.close()
            self.attached.clear()
            self.host = None

    def _detach(self, run: str, reason: Reason | None) -> Failure | None:
        if run not in self.attached:
            return None
        fault = self.host.call(self.network.remove(run, reason))
        del self.attached[run]
        return fault

    def tick(self):
        """Revoke the specific consumer, including a revoke followed by regrant."""
        checked = {}
        for run, (subject, grant) in list(self.attached.items()):
            if subject not in checked:
                try:
                    checked[subject] = admitted(self.admit(subject, "research", "receive"))
                except Failure:
                    checked[subject] = None
            if checked[subject] != grant:
                self._detach(run, Reason.POLICY)

    def _recover(self, job: Job):
        with self.db:
            self.db.execute("begin")
            return {name: replay(self.db, job, name) for name in job.plan.source.symbols}

    def _settle(self, job: Job, phase: Phase, access: Access):
        """Both restart and terminal stop must account for every committed selection."""
        cuts = self._recover(job)
        if not any(c.history.pending for c in cuts.values()):
            return cuts
        if phase != Phase.STARTED:
            raise Failure("recovery_required", stage="market")
        if job.artifact != self.artifact:
            raise Failure("configuration_mismatch", stage="market")
        require_current(access, self.admit(job.subject, "research", "receive"))
        return {
            name: commit_pending(self.db, job, name, cut, self.network.now)
            for name, cut in cuts.items()
        }

    def _start(self, job: Job, phase: Phase, access: Access):
        if job.artifact != self.artifact:
            raise Failure("configuration_mismatch", stage="market")
        if self.host is None:
            self.host = Host(self.network)
        self.host.call(self.network.check(job, access.version))
        cuts = self._settle(job, phase, access)
        if all(
            c.history.interruption and c.history.interruption.hold.sealed for c in cuts.values()
        ):
            raise Failure("recovery_required", stage="market")
        if phase == Phase.STARTED:
            for name, cut in cuts.items():
                if not cut.history.interruption and cut.history.latest:
                    start = min(cut.history.position + 1, 2**63 - 1)
                    hold = Interruption(Hold(Reason.RESTART, start), self.network.now())
                    cut = record(self.db, job, name, cut, (hold,))
                cuts[name] = cut
        require_current(access, self.admit(job.subject, "research", "receive"))
        change(self.db, job, phase, Phase.STARTED)
        self.host.call(self.network.start(job, access.version, cuts))
        self.attached[job.run] = (job.subject, access)

    def handle(self, request: dict) -> dict:
        fields(
            request,
            {"op", "subject", "run", "world", "operation", "artifact", "plan", "initial"},
            {"page"}
            if isinstance(request, dict) and request.get("operation") == "trace"
            else set(),
        )
        op = request["operation"]
        if (
            op not in ("lookup", "trace", "submit", "resume", "unsubscribe")
            or type(request["initial"]) is not bool
            or (request["initial"] and op != "submit")
        ):
            raise Failure("invalid_input", stage="market")
        if request["world"] != "research":
            raise Failure("forbidden", stage="market")
        job = Job(
            request["run"],
            request["subject"],
            request["artifact"],
            Market.from_plan(request["plan"]),
        )
        action = "lookup" if op in ("lookup", "trace") else "receive"
        access = admitted(self.admit(job.subject, "research", action))
        query = HistoryQuery.parse(request["page"]) if "page" in request else None
        if query:
            query.check(job.run, job.plan.source)
        phase = check_job(self.db, job, initial=request["initial"])
        if job.run in self.attached and self.attached[job.run] != (job.subject, access):
            self._detach(job.run, Reason.POLICY)
        try:
            stopped = None
            if op == "unsubscribe":
                if fault := self._detach(job.run, None):
                    raise fault
                stopped = self._settle(job, phase, access)
                require_current(access, self.admit(job.subject, "research", "receive"))
                change(self.db, job, phase, Phase.COMPLETE)
                phase = Phase.COMPLETE
            elif op == "resume" and phase != Phase.COMPLETE and job.run not in self.attached:
                self._start(job, phase, access)
                phase = Phase.STARTED
            if job.run in self.attached:
                view = self.host.call(self.network.inspect(job.run, resuming=op == "resume"))
                if op == "trace" and query is None:
                    # Validate the durable prefix in a consistent read transaction.
                    self._recover(job)
            else:
                reason = "resume_required" if phase == Phase.STARTED else phase.value
                cuts = stopped
                if not query and cuts is None:
                    cuts = self._recover(job)
                view = _offline(job, cuts, reason, self.network.now())
            page = None
            if query:
                with self.db:
                    self.db.execute("begin")
                    page = history_page(self.db, job, query)
            require_current(access, self.admit(job.subject, "research", action))
        except Failure as exc:
            if exc.code != "invalid_checkpoint":
                self._detach(job.run, None if exc.code == "recovery_required" else Reason.POLICY)
            raise
        return _progress(
            job,
            phase,
            view,
            trace=op == "trace",
            page=page,
            version=access.version,
            attached=job.run in self.attached,
        )
