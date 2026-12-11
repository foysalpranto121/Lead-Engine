"""The Agent Tower: agents, their runs, the kill switch, the activity feed and Sentinel's alerts."""

from datetime import timedelta
from typing import Literal

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents import arif, imran, kabir, laila, nusrat, rakib, rumi, runner, sadia, sumon, tania, zara
from app.agents.registry import SPECS
from app.core import ratelimit
from app.core.config import get_settings
from app.core.deps import err, get_active_user, has_perm, require
from app.core.timeutil import utcnow
from app.db.models import (
    Agent,
    AgentRun,
    Alert,
    Lead,
    LeadEvent,
    LeadResearch,
    Organization,
    Proposal,
    Source,
    User,
)
from app.db.session import get_db
from app.services import ai
from app.services.audit import audit
from app.services.lead_query import scope
from app.services.rules import load_rules

router = APIRouter(tags=["agents"])


class AgentPatch(BaseModel):
    mode: Literal["off", "dry_run", "live"] | None = None
    interval_minutes: int | None = Field(default=None, ge=5, le=10080)
    batch_size: int | None = Field(default=None, ge=1, le=100)


class RunIn(BaseModel):
    mode: Literal["dry_run", "live"] = "dry_run"


class HaltIn(BaseModel):
    halted: bool


def _spec(code: str):
    spec = SPECS.get(code)
    if spec is None:
        raise err(404, "not_found")
    return spec


def _run_out(r: AgentRun, full: bool = False) -> dict:
    out = {
        "id": r.id, "agent": r.agent, "trigger": r.trigger, "mode": r.mode, "status": r.status,
        "started_at": r.started_at, "finished_at": r.finished_at, "items_in": r.items_in, "items_out": r.items_out,
        "cost_usd": round(r.cost_usd or 0.0, 4), "summary": r.summary, "error": r.error,
    }
    if full:
        out.update(plan=r.plan or {}, log=r.log or [])
    return out


async def _queues(db: AsyncSession, org_id: int, rules) -> dict[str, int]:
    new_unread = await db.scalar(
        select(func.count()).select_from(Lead).outerjoin(LeadResearch, LeadResearch.lead_id == Lead.id)
        .where(Lead.org_id == org_id, Lead.stage == "new", LeadResearch.id.is_(None))) or 0
    to_score = await db.scalar(
        select(func.count()).select_from(Lead).join(LeadResearch, LeadResearch.lead_id == Lead.id)
        .where(Lead.org_id == org_id, Lead.stage == "new", LeadResearch.scored_at.is_(None))) or 0
    repeat = utcnow() - timedelta(days=rules.num("search_repeat_days", 30))
    due_sources = await db.scalar(
        select(func.count()).select_from(Source).where(
            Source.org_id == org_id, Source.active.is_(True), Source.type.in_(("maps_query", "fb_search")),
            or_(Source.last_run_at.is_(None), Source.last_run_at <= repeat))) or 0
    open_alerts = await db.scalar(
        select(func.count()).select_from(Alert).where(Alert.org_id == org_id, Alert.status == "open")) or 0
    return {"rafi": due_sources, "tanvir": new_unread, "mithila": to_score, "sentinel": open_alerts,
            "sadia": await sadia.queue_size(db, org_id), "arif": await arif.queue_size(db, org_id),
            "tania": await tania.queue_size(db, org_id),
            "zara": await zara.queue_size(db, org_id, rules), "kabir": await kabir.queue_size(db, org_id, rules),
            "laila": await laila.queue_size(db, org_id), "sumon": await sumon.queue_size(db, org_id),
            "rumi": await rumi.queue_size(db, org_id),
            "imran": await imran.queue_size(db, org_id, rules),
            "nusrat": await db.scalar(select(func.count()).select_from(nusrat.waiting_stmt(org_id).subquery())) or 0,
            "rakib": len(await rakib.candidates(db, org_id, rules)),
            "nadia": await db.scalar(select(func.count()).select_from(Proposal).where(
                Proposal.org_id == org_id, Proposal.agent == "nadia", Proposal.status == "open")) or 0}


def _agent_out(a: Agent, today: dict, queues: dict, rules) -> dict:
    spec = SPECS[a.code]
    model = ai.route(rules, spec.tasks[0]).model if spec.tasks else None
    t = today.get(a.code, {})
    return {
        "code": a.code, "floor": spec.floor, "phase": spec.phase, "implemented": spec.implemented,
        "paid": list(spec.paid), "sends": spec.sends, "mode": a.mode, "interval_minutes": a.interval_minutes,
        "batch_size": (a.config or {}).get("batch_size"), "next_run_at": a.next_run_at, "last_run_at": a.last_run_at,
        "last_status": a.last_status, "last_summary": a.last_summary, "running": runner.is_running(a.org_id, a.code),
        "model": model, "queue": queues.get(a.code),
        "today": {"runs": t.get("runs", 0), "items": t.get("items", 0), "cost_usd": round(t.get("cost", 0.0), 4)},
    }


@router.get("/agents")
async def list_agents(user: User = Depends(get_active_user), db: AsyncSession = Depends(get_db)):
    org = await db.get(Organization, user.org_id)
    rows = await runner.ensure_agents(db, user.org_id)
    await db.commit()
    since = ai.day_start()
    today = {
        code: {"runs": n, "items": int(items or 0), "cost": float(cost or 0)}
        for code, n, items, cost in await db.execute(
            select(AgentRun.agent, func.count(), func.sum(AgentRun.items_out), func.sum(AgentRun.cost_usd))
            .where(AgentRun.org_id == user.org_id, AgentRun.started_at >= since).group_by(AgentRun.agent))
    }
    rules = await load_rules(db, user.org_id)
    queues = await _queues(db, user.org_id, rules)
    stages = dict((await db.execute(scope(select(Lead.stage, func.count()), user).group_by(Lead.stage))).all())
    spent = await ai.spent_since(db, user.org_id, since)
    return {
        "halted": org.agents_halted, "halted_at": org.agents_halted_at, "scheduler": get_settings().scheduler,
        "agents": [_agent_out(rows[code], today, queues, rules) for code in SPECS],
        "stages": stages, "ai_today_usd": round(spent, 4),
        "ai_budget_usd": rules.num("ai_daily_budget_usd", ai.DEFAULT_DAILY_BUDGET),
        # for the Workflow Map's loop rules and the default "leads per run"
        "repeat_days": rules.num("search_repeat_days", 30), "batch_default": rules.int("batch_size", 10),
    }


@router.get("/agents/{code}/runs")
async def agent_runs(
    code: str, limit: int = Query(default=10, ge=1, le=50),
    user: User = Depends(get_active_user), db: AsyncSession = Depends(get_db),
):
    _spec(code)
    rows = await db.scalars(select(AgentRun).where(AgentRun.org_id == user.org_id, AgentRun.agent == code)
                            .order_by(AgentRun.id.desc()).limit(limit))
    return [_run_out(r) for r in rows]


@router.get("/agent-runs/{run_id}")
async def agent_run(run_id: int, user: User = Depends(get_active_user), db: AsyncSession = Depends(get_db)):
    r = await db.get(AgentRun, run_id)
    if r is None or r.org_id != user.org_id:
        raise err(404, "not_found")
    out = _run_out(r, full=True)
    if not has_perm(user, "agents.control"):  # plans list lead names and money; the summary is enough
        out.update(plan={}, log=[])
    return out


@router.patch("/agents/{code}")
async def update_agent(
    code: str, body: AgentPatch, request: Request,
    user: User = Depends(get_active_user), db: AsyncSession = Depends(get_db),
):
    spec = _spec(code)
    changes = body.model_dump(exclude_none=True)
    if "mode" in changes and not has_perm(user, "agents.control"):
        raise err(403, "forbidden")
    if {"interval_minutes", "batch_size"} & changes.keys() and not has_perm(user, "agents.configure"):
        raise err(403, "forbidden")
    if not spec.implemented and changes.get("mode", "off") != "off":
        raise err(409, "not_available_yet")
    agent = (await runner.ensure_agents(db, user.org_id))[code]
    before = {"mode": agent.mode, "interval_minutes": agent.interval_minutes,
              "batch_size": (agent.config or {}).get("batch_size")}
    if "mode" in changes and changes["mode"] != agent.mode:
        if agent.mode == "off":  # switched on: first run within a minute
            agent.next_run_at = utcnow()
        agent.mode = changes["mode"]
    if "interval_minutes" in changes:
        agent.interval_minutes = changes["interval_minutes"]
        if agent.next_run_at and agent.last_run_at:
            agent.next_run_at = agent.last_run_at + timedelta(minutes=agent.interval_minutes)
    if "batch_size" in changes:
        agent.config = {**(agent.config or {}), "batch_size": changes["batch_size"]}
    agent.updated_by_id = user.id
    after = {k: v for k, v in {"mode": agent.mode, "interval_minutes": agent.interval_minutes,
                               "batch_size": (agent.config or {}).get("batch_size")}.items() if before.get(k) != v}
    if after:
        audit(db, action="agent.update", user=user, entity="agent", entity_id=code,
              before={"name": code, **{k: before[k] for k in after}}, after=after, ip=ratelimit.client_ip(request))
    await db.commit()
    return await list_agents(user, db)


@router.post("/agents/{code}/run", status_code=202)
async def run_now(
    code: str, body: RunIn, request: Request, wait: bool = False,
    user: User = Depends(require("agents.control")), db: AsyncSession = Depends(get_db),
):
    """Runs the agent once now. A dry run only looks; a live run does the work (and may spend money)."""
    spec = _spec(code)
    if not spec.implemented:
        raise err(409, "not_available_yet")
    org = await db.get(Organization, user.org_id)
    if body.mode == "live" and org.agents_halted:
        raise err(409, "agents_halted")
    if runner.is_running(user.org_id, code):
        raise err(409, "agent_busy")
    ratelimit.check(f"agent-run:{user.org_id}:{code}", 6, 60)
    audit(db, action="agent.run", user=user, entity="agent", entity_id=code,
          before={"name": code}, after={"mode": body.mode}, ip=ratelimit.client_ip(request))
    await db.commit()
    if wait:
        run_id = await runner.run_agent(user.org_id, code, trigger="manual", mode=body.mode, user_id=user.id)
        r = await db.get(AgentRun, run_id) if run_id else None
        if r is None:
            raise err(409, "agent_busy")
        await db.refresh(r)
        return _run_out(r, full=True)
    runner.start_in_background(user.org_id, code, trigger="manual", mode=body.mode, user_id=user.id)
    return {"started": True}


@router.post("/agents/halt")
async def halt(body: HaltIn, request: Request, user: User = Depends(require("killswitch")),
               db: AsyncSession = Depends(get_db)):
    """The kill switch: while on, no agent runs live, whatever its own mode."""
    org = await db.get(Organization, user.org_id)
    if org.agents_halted != body.halted:
        org.agents_halted = body.halted
        org.agents_halted_at = utcnow() if body.halted else None
        audit(db, action="agent.halt" if body.halted else "agent.resume", user=user, entity="org", entity_id=org.id,
              before={"name": org.name}, ip=ratelimit.client_ip(request))
        await db.commit()
    return {"halted": org.agents_halted, "halted_at": org.agents_halted_at}


@router.get("/activity")
async def activity(limit: int = Query(default=40, ge=1, le=100), user: User = Depends(get_active_user),
                   db: AsyncSession = Depends(get_db)):
    """What the agents did lately: their timeline lines on leads one may see, and their finished runs."""
    events = await db.execute(
        scope(select(LeadEvent, Lead.institution_name, Lead.ref).join(Lead, Lead.id == LeadEvent.lead_id), user)
        .where(LeadEvent.org_id == user.org_id, LeadEvent.actor == "agent")
        .order_by(LeadEvent.created_at.desc(), LeadEvent.id.desc()).limit(limit))
    runs = await db.scalars(select(AgentRun).where(AgentRun.org_id == user.org_id, AgentRun.status != "running")
                            .order_by(AgentRun.id.desc()).limit(limit))
    items = [{"type": "event", "id": f"e{e.id}", "at": e.created_at, "agent": e.agent, "kind": e.kind, "data": e.data,
              "lead_id": e.lead_id, "lead_name": name, "lead_ref": ref} for e, name, ref in events]
    items += [{"type": "run", "id": f"r{r.id}", "at": r.finished_at or r.started_at, "agent": r.agent,
               "kind": r.status, "data": {"mode": r.mode, "items": r.items_out, "cost": round(r.cost_usd or 0, 4)},
               "run_id": r.id, "summary": r.summary} for r in runs]
    items.sort(key=lambda i: i["at"], reverse=True)
    return items[:limit]


@router.get("/alerts")
async def alerts(status: Literal["open", "all"] = "open", user: User = Depends(require("agents.control")),
                 db: AsyncSession = Depends(get_db)):
    stmt = select(Alert).where(Alert.org_id == user.org_id)
    if status == "open":
        stmt = stmt.where(Alert.status == "open")
    rows = await db.scalars(stmt.order_by(Alert.status, Alert.last_seen_at.desc()).limit(100))
    return [{"id": a.id, "key": a.key, "level": a.level, "title": a.title, "detail": a.detail, "data": a.data,
             "status": a.status, "count": a.count, "first_seen_at": a.first_seen_at, "last_seen_at": a.last_seen_at,
             "resolved_at": a.resolved_at} for a in rows]
