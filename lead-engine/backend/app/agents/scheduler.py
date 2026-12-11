"""The clock of the Tower: every tick, runs the agents that are on (dry run or live) and due."""

import asyncio
import logging

from sqlalchemy import or_, select

from app.agents.registry import SPECS
from app.agents.runner import recover_interrupted, run_agent
from app.core.config import get_settings
from app.core.timeutil import utcnow
from app.db.models import Agent, Organization
from app.db.session import sessionmaker

logger = logging.getLogger("lead_engine.scheduler")


async def due_agents() -> list[tuple[int, str, str]]:
    now = utcnow()
    async with sessionmaker()() as db:
        rows = await db.execute(
            select(Agent.org_id, Agent.code, Agent.mode)
            .join(Organization, Organization.id == Agent.org_id)
            .where(
                Agent.mode.in_(("dry_run", "live")),
                or_(Agent.next_run_at.is_(None), Agent.next_run_at <= now),
                Organization.status == "active",
                Organization.agents_halted.is_(False),
            )
            .order_by(Agent.next_run_at)
        )
        return [(o, c, m) for o, c, m in rows if c in SPECS and SPECS[c].implemented]


async def tick() -> int:
    """One pass: due agents run one after another (SQLite likes one writer at a time)."""
    n = 0
    for org_id, code, mode in await due_agents():
        if await run_agent(org_id, code, trigger="schedule", mode=mode) is not None:
            n += 1
    return n


class Scheduler:
    def __init__(self) -> None:
        self._stop = asyncio.Event()
        self._task: asyncio.Task | None = None

    def start(self) -> None:
        self._task = asyncio.create_task(self._loop(), name="agent-scheduler")

    async def _loop(self) -> None:
        n = await recover_interrupted()
        if n:
            logger.warning("%s interrupted agent run(s) marked failed", n)
        every = max(5, get_settings().scheduler_tick_seconds)
        while not self._stop.is_set():
            try:
                await asyncio.wait_for(self._stop.wait(), timeout=every)
                break
            except TimeoutError:
                pass
            try:
                await tick()
            except Exception:  # a failed tick must not stop the clock
                logger.exception("scheduler tick failed")

    async def stop(self) -> None:
        self._stop.set()
        if self._task:
            try:
                await asyncio.wait_for(self._task, timeout=10)
            except TimeoutError:
                self._task.cancel()
