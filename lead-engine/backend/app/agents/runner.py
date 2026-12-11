"""Runs one cycle of an agent: one at a time per agent, logged in agent_runs, never past the kill switch."""

import asyncio
import logging
from collections import defaultdict
from datetime import timedelta

import httpx
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.base import RunContext
from app.agents.registry import SPECS
from app.core.timeutil import utcnow
from app.db.models import Agent, AgentRun, Organization
from app.db.session import sessionmaker
from app.services.rules import load_rules

logger = logging.getLogger("lead_engine.agents")

_locks: dict[tuple[int, str], asyncio.Lock] = defaultdict(asyncio.Lock)
_background: set[asyncio.Task] = set()

# Tests put an httpx.MockTransport here, so no agent ever reaches a real service from a test.
TRANSPORT: httpx.AsyncBaseTransport | None = None


async def ensure_agents(db: AsyncSession, org_id: int) -> dict[str, Agent]:
    """Every company has all eighteen agents; a new one starts off."""
    rows = {a.code: a for a in await db.scalars(select(Agent).where(Agent.org_id == org_id))}
    added = False
    for code, spec in SPECS.items():
        if code not in rows:
            rows[code] = Agent(org_id=org_id, code=code, mode="off", interval_minutes=spec.interval, config={})
            db.add(rows[code])
            added = True
    if added:
        await db.flush()
    return rows


def is_running(org_id: int, code: str) -> bool:
    lock = _locks.get((org_id, code))
    return bool(lock and lock.locked())


async def run_agent(org_id: int, code: str, *, trigger: str, mode: str, user_id: int | None = None) -> int | None:
    """Runs the agent now and returns the run id; None when it is already running."""
    spec = SPECS[code]
    if spec.handler is None:
        raise ValueError(f"agent {code} is not available yet")
    lock = _locks[(org_id, code)]
    if lock.locked():
        return None
    async with lock:
        async with sessionmaker()() as db:
            org = await db.get(Organization, org_id)
            agent = (await ensure_agents(db, org_id))[code]
            run = AgentRun(org_id=org_id, agent=code, trigger=trigger, mode=mode, user_id=user_id, status="running",
                           plan={}, log=[])
            db.add(run)
            agent.last_status = "running"
            await db.commit()
            run_id, agent_id = run.id, agent.id
            status = "ok"
            ctx: RunContext | None = None
            if mode == "live" and org.agents_halted:
                run.summary, status = "The kill switch is on: nothing was done.", "skipped"
            else:
                rules = await load_rules(db, org_id)
                async with httpx.AsyncClient(transport=TRANSPORT) as client:
                    ctx = RunContext(db=db, org=org, agent=agent, run=run, rules=rules, client=client, mode=mode)
                    try:
                        await spec.handler(ctx)
                        if run.error:
                            status = "error"
                    except Exception as exc:  # the run is marked failed; the app keeps going
                        logger.exception("agent %s failed", code)
                        log = list(ctx._log)
                        await db.rollback()
                        run = await db.get(AgentRun, run_id)
                        agent = await db.get(Agent, agent_id)
                        run.log = [*log, {"t": utcnow().isoformat(timespec="seconds"), "level": "error",
                                          "msg": f"{type(exc).__name__}: {exc}"[:500]}]
                        run.error = f"{type(exc).__name__}: {exc}"[:1000]
                        status = "error"
            now = utcnow()
            run.status, run.finished_at = status, now
            agent.last_run_at, agent.last_status = now, status
            agent.last_summary = (run.summary or run.error or "")[:1000] or None
            chosen = ctx.next_run_at if ctx is not None else None
            agent.next_run_at = chosen or now + timedelta(minutes=max(1, agent.interval_minutes or spec.interval))
            await db.commit()
            return run_id


def start_in_background(org_id: int, code: str, *, trigger: str, mode: str, user_id: int | None) -> None:
    task = asyncio.create_task(run_agent(org_id, code, trigger=trigger, mode=mode, user_id=user_id))
    _background.add(task)
    task.add_done_callback(_background.discard)


async def recover_interrupted() -> int:
    """Runs left "running" by a stopped app are marked failed."""
    async with sessionmaker()() as db:
        res = await db.execute(
            update(AgentRun).where(AgentRun.status == "running")
            .values(status="error", error="interrupted: the app stopped during the run", finished_at=utcnow()))
        await db.execute(update(Agent).where(Agent.last_status == "running").values(last_status="error"))
        await db.commit()
        return res.rowcount or 0
