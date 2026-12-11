"""Intelligence: the morning briefing, the Insights page, Farhan's reports, the proposals agents make (approved by a
person), Maya's chat and the Model Lab."""

from typing import Literal

import httpx
from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents import runner
from app.api.outreach import SEQ_KEYS, _check_value
from app.core import ratelimit
from app.core.deps import err, get_active_user, require
from app.core.timeutil import utcnow
from app.db.models import ChatMessage, Lead, Organization, Proposal, Report, Source, User
from app.db.session import get_db
from app.services import ai, analytics, lab, maya
from app.services.audit import audit
from app.services.briefing import briefing
from app.services.lead_query import visible
from app.services.rules import load_rules, set_rule

router = APIRouter(tags=["intelligence"])

SOURCE_TYPES = ("maps_query", "fb_search", "bdjobs_query")
SCORE_KEYS = {"need_min": (0, 100), "urgency_min": (0, 100), "hot_min": (0, 100), "warm_min": (0, 100),
              "calls_per_day": (1, 200)}


def _client() -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=runner.TRANSPORT)


def _ai_error(exc: ai.AiError):
    if exc.code == "no_key":
        return err(409, "ai_no_key")
    if exc.code == "budget":
        return err(409, "ai_budget")
    return err(502, "ai_failed", detail=str(exc)[:200])


# ---------- briefing and insights ----------

@router.get("/briefing")
async def get_briefing(user: User = Depends(get_active_user), db: AsyncSession = Depends(get_db)):
    return await briefing(db, visible(user), user.org_id)


@router.get("/insights/deep")
async def insights_deep(days: int = Query(default=30, ge=1, le=365), user: User = Depends(require("insights.read")),
                        db: AsyncSession = Depends(get_db)):
    since, until = analytics.period(days)
    return {"days": days, **await analytics.deep(db, user.org_id, visible(user), since, until)}


# ---------- Farhan's reports ----------

def report_out(r: Report, full: bool = False) -> dict:
    out = {"id": r.id, "kind": r.kind, "period_start": r.period_start, "period_end": r.period_end,
           "narrative": r.narrative or {}, "language": r.language, "model": r.model, "cost_usd": r.cost_usd,
           "created_at": r.created_at}
    if full:
        out["data"] = r.data or {}
    return out


@router.get("/reports")
async def reports(user: User = Depends(require("insights.read")), db: AsyncSession = Depends(get_db)):
    rows = await db.scalars(select(Report).where(Report.org_id == user.org_id).order_by(Report.id.desc()).limit(20))
    return [report_out(r) for r in rows]


@router.get("/reports/{report_id}")
async def report(report_id: int, user: User = Depends(require("insights.read")), db: AsyncSession = Depends(get_db)):
    r = await db.get(Report, report_id)
    if r is None or r.org_id != user.org_id:
        raise err(404, "not_found")
    return report_out(r, full=True)


# ---------- proposals ----------

def proposal_out(p: Proposal) -> dict:
    return {"id": p.id, "agent": p.agent, "kind": p.kind, "title": p.title, "detail": p.detail, "payload": p.payload,
            "status": p.status, "result": p.result, "created_at": p.created_at, "decided_at": p.decided_at}


@router.get("/proposals")
async def proposals(status: Literal["open", "all"] = "open", user: User = Depends(require("agents.configure")),
                    db: AsyncSession = Depends(get_db)):
    stmt = select(Proposal).where(Proposal.org_id == user.org_id)
    if status == "open":
        stmt = stmt.where(Proposal.status == "open")
    rows = await db.scalars(stmt.order_by(Proposal.status != "open", Proposal.id.desc()).limit(200))
    return [proposal_out(p) for p in rows]


async def _proposal(db: AsyncSession, user: User, proposal_id: int) -> Proposal:
    p = await db.get(Proposal, proposal_id)
    if p is None or p.org_id != user.org_id:
        raise err(404, "not_found")
    if p.status != "open":
        raise err(409, "already_decided")
    return p


@router.post("/proposals/{proposal_id}/approve")
async def approve_proposal(proposal_id: int, request: Request, user: User = Depends(require("agents.configure")),
                           db: AsyncSession = Depends(get_db)):
    """Does what the proposal says: adds the search, or changes the one setting. A note is only marked accepted."""
    p = await _proposal(db, user, proposal_id)
    payload = p.payload or {}
    if p.kind == "source_add":
        kind, value = str(payload.get("type") or ""), str(payload.get("value") or "").strip()
        if kind not in SOURCE_TYPES or not value:
            raise err(422, "invalid_value", field="payload")
        row = await db.scalar(select(Source).where(Source.org_id == user.org_id, Source.type == kind,
                                                   Source.value == value))
        if row is None:
            db.add(Source(org_id=user.org_id, type=kind, value=value, active=True, note=f"proposed by {p.agent}"))
        else:
            row.active = True
        p.result = f"search added: {value}"
    elif p.kind == "setting":
        key, value = str(payload.get("key") or ""), str(payload.get("value") or "")
        if key in SEQ_KEYS:
            value = _check_value(key, value)
        elif key in SCORE_KEYS:
            try:
                n = float(value)
            except ValueError as exc:
                raise err(422, "invalid_value", field=key) from exc
            lo, hi = SCORE_KEYS[key]
            if not lo <= n <= hi:
                raise err(422, "invalid_value", field=key)
            value = str(int(n))
        else:
            raise err(422, "unknown_setting", field=key)
        before = (await load_rules(db, user.org_id)).text(key)
        await set_rule(db, user.org_id, key, value)
        p.result = f"{key}: {before or '—'} → {value}"
    elif p.kind == "merge_leads":
        from app.agents import sumon

        try:
            p.result = await sumon.merge(db, user.org_id, int(payload.get("keep") or 0),
                                         [int(x) for x in payload.get("merge") or []], user=user)
        except ValueError as exc:
            raise err(409, "not_found", detail=str(exc)) from exc
    else:
        p.result = "accepted"
    p.status, p.decided_by_id, p.decided_at = "approved", user.id, utcnow()
    audit(db, action="proposal.approve", user=user, entity="proposal", entity_id=p.id,
          before={"name": p.title}, after={"result": p.result}, ip=ratelimit.client_ip(request))
    await db.commit()
    return proposal_out(p)


@router.post("/proposals/{proposal_id}/dismiss")
async def dismiss_proposal(proposal_id: int, user: User = Depends(require("agents.configure")),
                           db: AsyncSession = Depends(get_db)):
    p = await _proposal(db, user, proposal_id)
    p.status, p.decided_by_id, p.decided_at = "dismissed", user.id, utcnow()
    await db.commit()
    return proposal_out(p)


# ---------- Maya ----------

class ChatIn(BaseModel):
    text: str = Field(min_length=1, max_length=2000)


def chat_out(m: ChatMessage) -> dict:
    return {"id": m.id, "role": m.role, "content": m.content, "data": m.data or {}, "created_at": m.created_at}


@router.get("/maya/messages")
async def maya_messages(user: User = Depends(get_active_user), db: AsyncSession = Depends(get_db)):
    rows = list(await db.scalars(select(ChatMessage).where(ChatMessage.user_id == user.id)
                                 .order_by(ChatMessage.id.desc()).limit(60)))
    return [chat_out(m) for m in reversed(rows)]


@router.post("/maya/chat")
async def maya_chat(body: ChatIn, user: User = Depends(require("insights.read")), db: AsyncSession = Depends(get_db)):
    """One question to Maya (a few AI calls, about a cent). She uses tools with this person's rights."""
    ratelimit.check(f"maya:{user.id}", 15, 300)
    org = await db.get(Organization, user.org_id)
    rules = await load_rules(db, user.org_id)
    async with _client() as client:
        try:
            reply = await maya.chat(db, client, user=user, org=org, rules=rules, text=body.text.strip())
        except ai.AiError as exc:
            await db.commit()
            raise _ai_error(exc) from exc
    await db.commit()
    return chat_out(reply)


@router.delete("/maya/messages", status_code=204)
async def maya_forget(user: User = Depends(get_active_user), db: AsyncSession = Depends(get_db)):
    await db.execute(delete(ChatMessage).where(ChatMessage.user_id == user.id))
    await db.commit()


# ---------- Model Lab ----------

class LabIn(BaseModel):
    task: Literal["score", "write", "classify_reply", "guide"]
    models: list[str] = Field(min_length=1, max_length=3)
    lead_id: int | None = None
    text: str | None = Field(default=None, max_length=4000)


async def _lab_lead(db: AsyncSession, user: User, body: LabIn) -> Lead | None:
    if body.lead_id is None:
        if body.task != "classify_reply":
            raise err(422, "lead_required")
        return None
    lead = await db.scalar(select(Lead).where(Lead.id == body.lead_id, *visible(user)))
    if lead is None:
        raise err(404, "not_found")
    return lead


@router.post("/lab/estimate")
async def lab_estimate(body: LabIn, user: User = Depends(require("models.manage")), db: AsyncSession = Depends(get_db)):
    org = await db.get(Organization, user.org_id)
    rules = await load_rules(db, user.org_id)
    lead = await _lab_lead(db, user, body)
    system, prompt, _schema = await lab.prompt_for(db, org, rules, body.task, lead, body.text)
    prices = None
    try:
        async with _client() as client:
            prices = ai.prices_from(await ai.catalog(client))
    except (httpx.HTTPError, ValueError):
        pass
    return {"estimate_usd": lab.estimate(system, prompt, body.models, prices), "tokens_in": ai.estimate_tokens(system + prompt)}


@router.post("/lab/run")
async def lab_run(body: LabIn, request: Request, user: User = Depends(require("models.manage")),
                  db: AsyncSession = Depends(get_db)):
    """Runs the job on each model (real AI calls, usually well under a cent each). Nothing else changes."""
    ratelimit.check(f"lab:{user.id}", 10, 300)
    org = await db.get(Organization, user.org_id)
    rules = await load_rules(db, user.org_id)
    lead = await _lab_lead(db, user, body)
    models = [m.strip() for m in body.models if m.strip()]
    async with _client() as client:
        results = await lab.run(db, client, org=org, rules=rules, task=body.task, models=models, lead=lead,
                                text=body.text)
    audit(db, action="models.lab", user=user, entity="models", entity_id=body.task,
          after={"models": models, "lead": body.lead_id}, ip=ratelimit.client_ip(request))
    await db.commit()
    return {"task": body.task, "results": results}
