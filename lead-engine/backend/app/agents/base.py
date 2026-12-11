"""What every agent run gets: the database, the company's rules, an HTTP client, a log and a cost counter."""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import httpx
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.timeutil import utcnow
from app.db.models import Agent, AgentRun, Organization
from app.services.rules import Rules

MAX_LOG = 300


class DryRunWrite(Exception):
    """A dry run tried to change something. A bug: dry runs only look."""


@dataclass
class RunContext:
    db: AsyncSession
    org: Organization
    agent: Agent
    run: AgentRun
    rules: Rules
    client: httpx.AsyncClient
    mode: str  # dry_run | live
    _log: list = field(default_factory=list)
    next_run_at: datetime | None = None  # the agent's own choice of its next turn (e.g. tomorrow morning)

    @property
    def dry(self) -> bool:
        return self.mode != "live"

    @property
    def org_id(self) -> int:
        return self.org.id

    def cfg(self, key: str, default):
        """The agent's own limit (Workflow Map), else the default given."""
        value = (self.agent.config or {}).get(key)
        return default if value in (None, "") else value

    def log(self, msg: str, level: str = "info", **data) -> None:
        if len(self._log) < MAX_LOG:
            entry = {"t": utcnow().isoformat(timespec="seconds"), "level": level, "msg": msg[:500]}
            if data:
                entry["data"] = data
            self._log.append(entry)
        self.run.log = list(self._log)

    def plan(self, **items) -> None:
        self.run.plan = {**(self.run.plan or {}), **items}

    def add_cost(self, usd: float) -> None:
        self.run.cost_usd = round((self.run.cost_usd or 0.0) + float(usd or 0.0), 6)

    def count(self, items_in: int = 0, items_out: int = 0) -> None:
        self.run.items_in = (self.run.items_in or 0) + items_in
        self.run.items_out = (self.run.items_out or 0) + items_out

    def summary(self, text: str) -> None:
        self.run.summary = text[:1000]

    def must_be_live(self) -> None:
        if self.dry:
            raise DryRunWrite("a dry run may not change data")

    async def commit(self) -> None:
        """Saves the work so far (live runs commit per item, so a crash keeps what was done)."""
        await self.db.commit()


Handler = Callable[[RunContext], Awaitable[None]]


def next_dhaka_hour(hour: int, now: datetime | None = None) -> datetime:
    """The next time the clock in Dhaka shows `hour`:00 (today if it is still before, else tomorrow)."""
    dhaka = ZoneInfo("Asia/Dhaka")
    local = (now or utcnow()).astimezone(dhaka)
    at = local.replace(hour=hour, minute=0, second=0, microsecond=0)
    if at <= local:
        at += timedelta(days=1)
    return at.astimezone(ZoneInfo("UTC"))


@dataclass(frozen=True)
class AgentSpec:
    code: str
    floor: str
    phase: int  # the phase that brings it to life
    interval: int  # default minutes between runs
    tasks: tuple[str, ...] = ()  # AI tasks (Model Router)
    handler: Handler | None = None
    paid: tuple[str, ...] = ()  # services it can spend money on in a live run
    sends: bool = False  # a live run contacts leads (emails go out)

    @property
    def implemented(self) -> bool:
        return self.handler is not None
