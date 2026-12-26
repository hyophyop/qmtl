"""Research permission owner. Admission never asks for, stores or grants a trading key."""

from __future__ import annotations

import sqlite3

from .activation import Authority
from .campaign_authority import CampaignAuthority
from .portfolio import Portfolio
from .config import Settings
from .kernel import Kernel
from .transport import Failure, fields, identifier


class World:
    def __init__(self, settings: Settings, db: sqlite3.Connection, kernel: Kernel):
        self.diagnostics = settings.diagnostics
        self.db = db
        self.kernel = kernel
        # Only positive rows of this live build's pure authorize(world, read,
        # action) table. Every request reads its subject and policy version.
        self._rules: set[tuple[str, bool, str]] = set()
        self.portfolio = Portfolio(db, kernel)
        self.paper = Authority(db, settings.custody)
        self.campaigns = CampaignAuthority(settings, db, kernel, self._grant)
        with db:
            db.execute(
                "create table if not exists policy (subject text primary key, "
                "can_read integer not null, version integer not null)"
            )

    def handle(self, peer: str, request: dict, admin: bool) -> dict:
        if admin and request["op"] == "portfolio":
            return self.portfolio.operate(peer, request)
        if admin and request["op"] == "review":
            return self.campaigns.operate(peer, request)
        if not admin and request["op"] == "campaign_state":
            return self.campaigns.handle(request)
        if admin and request["op"] == "policy_check":
            if not self.diagnostics:
                raise Failure("forbidden", stage="operator")
            fields(request, {"op", "rule", "sample"})
            return self.kernel(
                "policyCheck", rule=identifier(request["rule"]), sample=request["sample"]
            )
        if admin:
            fields(request, {"op", "subject", "read"})
            if request["op"] != "permission" or type(request["read"]) is not bool:
                raise Failure("invalid_input")
            subject = identifier(request["subject"])
            with self.db:
                self.db.execute(
                    """
                    insert into policy values (?,?,2) on conflict(subject) do update
                    set can_read=excluded.can_read, version=version+1 where can_read!=excluded.can_read
                    """,
                    (subject, request["read"]),
                )
            return self._grant(subject)
        if request["op"] in ("commit_paper", "inspect_paper"):
            subject = identifier(request.get("subject"))
            return self.paper.handle(request, self._grant(subject))
        fields(request, {"op", "subject", "world", "action"})
        if request["op"] != "admit":
            raise Failure("unsupported_operation")
        grant = self._grant(identifier(request["subject"]))
        world = identifier(request["world"])
        action = identifier(request["action"])
        rule = (world, grant["read"], action)
        if rule not in self._rules or not self.kernel.alive():
            self.kernel("admit", world=world, action=action, read=grant["read"])
            self._rules.add(rule)
        return {
            **grant,
            "world": request["world"],
            "domain": "recording" if request["world"] == "paper" else "research_data",
            "action": request["action"],
            "trade": False,
        }

    def _grant(self, subject: str) -> dict:
        row = self.db.execute(
            "select can_read,version from policy where subject=?", (subject,)
        ).fetchone()
        return {"read": bool(row[0]), "version": row[1]} if row else {"read": True, "version": 1}

    def tick(self) -> None:
        pass
