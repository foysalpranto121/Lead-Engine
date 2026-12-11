"""Arif, Sales Guide (floor 5): a short playbook for each lead in play, for our own salespeople (never sent to the
lead): the angle to lead with, the best channel, talking points, questions to ask, answers to likely objections and
the next step. New in LEAD ENGINE (n8n had no such step).

A dry run lists the leads and estimates the cost; it calls no AI.
"""

from typing import Literal

import httpx
from pydantic import BaseModel, field_validator
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.base import RunContext
from app.db.models import Lead, LeadGuide, Message, Organization, Reply
from app.services import ai, outreach
from app.services.leads import add_event
from app.services.profile import GENERAL, Profile, profile_of
from app.services.rules import Rules, load_catalog

IN_PLAY = ("qualified", "approval", "contacted", "replied", "meeting")
MAX_ATTEMPTS = 3
EST_OUTPUT_TOKENS = 700

SYSTEM = """You are a senior B2B sales coach for {COMPANY}. We sell {PRODUCT} ({SITE}): {ONE_LINER}
Our salespeople{WHERE} reach {CUSTOMERS} by email, WhatsApp and phone.
Write a short, practical playbook for ONE lead, for our own salesperson. It is never sent to the lead.
Use only the facts given: do not invent names, numbers, prices, discounts or features. Be specific to this {CUSTOMER}.
Plain words, short lines. Write in {LANG}.
Return ONLY JSON:
{
 "summary": string,                 // 1-2 sentences: who they are and why they may need us now
 "angle": string,                   // the one point to lead with
 "best_channel": "email"|"whatsapp"|"call",
 "channel_reason": string,          // one short reason
 "talking_points": [string],        // 3-4 short points tied to their situation
 "questions": [string],             // 2-3 questions to ask them
 "objections": [{"objection": string, "answer": string}],  // 2-3 likely objections, short honest answers, no prices
 "next_step": string,               // the concrete next action for our salesperson
 "avoid": [string]                  // 1-2 things not to say or do with this lead
}"""


class Objection(BaseModel):
    objection: str
    answer: str


class GuideAnswer(BaseModel):
    summary: str
    angle: str
    best_channel: Literal["email", "whatsapp", "call"]
    channel_reason: str = ""
    talking_points: list[str]
    questions: list[str]
    objections: list[Objection] = []
    next_step: str
    avoid: list[str] = []

    @field_validator("best_channel", mode="before")
    @classmethod
    def _channel(cls, v):
        v = str(v or "").strip().lower()
        return "whatsapp" if "whats" in v else ("call" if v in ("phone", "call", "calls") else v)

    @field_validator("talking_points", "questions", "avoid", mode="before")
    @classmethod
    def _lines(cls, v):
        if isinstance(v, str):
            v = [v]
        return [str(x).strip() for x in (v or []) if str(x).strip()][:5]

    @field_validator("talking_points", "questions")
    @classmethod
    def _not_empty(cls, v):
        if not v:
            raise ValueError("must list at least one item")
        return v


def guide_language(rules: Rules, org: Organization) -> str:
    lang = rules.text("guide_language", org.default_language or "bn").lower()
    return "bn" if lang == "bn" else "en"


async def lead_facts(db: AsyncSession, lead: Lead, prof: Profile = GENERAL) -> str:
    """Everything the coach may use about the lead: the scoring, what we noticed, what was sent and answered."""
    noticed = outreach.observations(lead.notes)
    reach = [c for c, v in (("email", lead.email), ("WhatsApp", lead.whatsapp), ("phone", lead.phone)) if v]
    lines = [
        f"Organisation: {lead.institution_name} ({(lead.institution_type or prof.customer).replace('_', ' ')}), "
        f"{lead.city or ''} {lead.country or ''}".rstrip(),
        f"Size ({prof.size_unit}): {lead.student_count or 'unknown'}",
        f"Contact: {lead.top_contact_name or 'no name known'}"
        + (f", {lead.top_contact_role}" if lead.top_contact_role else ""),
        f"We can reach them by: {', '.join(reach) or 'nothing yet'}",
        f"Score: {lead.intent_label or '-'} {lead.intent_score or '-'} (need {lead.need_score or '-'}, "
        f"urgency {lead.urgency_score or '-'}, decision maker {lead.who_score or '-'})",
        f"Why they may buy: {lead.ai_reason or '-'}",
        f"Their situation: {lead.pain_summary or '-'}",
        f"What we noticed: {'; '.join(noticed) or '-'}",
        f"Why this product fits: {lead.product_reason or '-'}",
        f"Stage: {lead.stage}",
    ]
    if lead.signal_type in ("post", "hiring") and lead.post_text:
        lines.append(f"Their {'job ' if lead.signal_type == 'hiring' else ''}post: {lead.post_text[:600]}")
    sent = list(await db.scalars(select(Message).where(Message.lead_id == lead.id, Message.status == "sent")
                                 .order_by(Message.sent_at.desc()).limit(3)))
    for m in sent:
        lines.append(f"We sent ({m.channel}, {m.kind}): {(m.subject or m.body)[:200]}")
    replies = list(await db.scalars(select(Reply).where(Reply.lead_id == lead.id).order_by(Reply.received_at.desc())
                                    .limit(3)))
    for r in replies:
        lines.append(f"They replied ({r.channel}): {r.category or 'not read yet'}: {(r.summary or r.text)[:300]}")
    if lead.last_call_outcome:
        lines.append(f"Last call: {lead.last_call_outcome}")
    return "\n".join(lines)


def system_prompt(rules: Rules, org: Organization, product: dict, lang: str) -> str:
    prof = profile_of(org, rules)
    where = f" in {prof.location.split(',')[-1].strip()}" if prof.location else ""
    return (SYSTEM.replace("{COMPANY}", prof.company).replace("{WHERE}", where)
            .replace("{CUSTOMERS}", product.get("for_whom") or prof.customer_plural).replace("{CUSTOMER}", prof.customer)
            .replace("{PRODUCT}", product["name"]).replace("{SITE}", product.get("website") or "")
            .replace("{ONE_LINER}", product.get("one_liner_en") or product.get("problems_solved") or "")
            .replace("{LANG}", "Bengali" if lang == "bn" else "English"))


def queue_stmt(org_id: int):
    # a guide is written once it has a model; after MAX_ATTEMPTS failures it waits for a person
    has_guide = select(LeadGuide.id).where(LeadGuide.lead_id == Lead.id,
                                           LeadGuide.model.is_not(None) | (LeadGuide.attempts >= MAX_ATTEMPTS)).exists()
    return select(Lead).where(Lead.org_id == org_id, Lead.stage.in_(IN_PLAY), ~has_guide)


async def queue_size(db: AsyncSession, org_id: int) -> int:
    return await db.scalar(select(func.count()).select_from(queue_stmt(org_id).subquery())) or 0


async def write_guide(db: AsyncSession, client: httpx.AsyncClient, *, org: Organization, rules: Rules, lead: Lead,
                      run_id: int | None = None, user=None) -> tuple[LeadGuide, float]:
    """Writes (or rewrites) the lead's playbook; returns it and the AI cost. Raises ai.AiError (the failure is
    counted on the guide row)."""
    catalog = await load_catalog(db, org.id)
    product = catalog.by_id(lead.product)
    lang = guide_language(rules, org)
    guide = await db.scalar(select(LeadGuide).where(LeadGuide.lead_id == lead.id))
    if guide is None:
        guide = LeadGuide(org_id=org.id, lead_id=lead.id, content={}, attempts=0)
        db.add(guide)
    try:
        res = await ai.complete_json(db, client, org_id=org.id, rules=rules, task="guide",
                                     system=system_prompt(rules, org, product, lang), user=await lead_facts(db, lead, profile_of(org, rules)),
                                     schema=GuideAnswer, agent="arif", run_id=run_id, lead_id=lead.id,
                                     temperature=0.4, max_tokens=1600)
    except ai.AiError as exc:
        guide.attempts = (guide.attempts or 0) + 1
        guide.error = f"{exc.code}: {exc}"[:500]
        raise
    guide.content, guide.language, guide.model = res.data, lang, res.model_used
    guide.cost_usd = round((guide.cost_usd or 0) + res.cost, 6)
    guide.attempts, guide.error = 0, None
    actor = {"actor": "user", "user": user} if user else {"actor": "agent", "agent": "arif"}
    add_event(db, lead, "guide", **actor, data={"channel": res.data.get("best_channel"), "model": res.model_used})
    return guide, res.cost


async def run(ctx: RunContext) -> None:
    db, rules = ctx.db, ctx.rules
    batch = int(ctx.cfg("batch_size", rules.int("batch_size", 10)))
    stmt = queue_stmt(ctx.org_id).order_by(Lead.intent_score.desc().nulls_last(), Lead.id).limit(batch)
    leads = list(await db.scalars(stmt))
    ctx.count(items_in=len(leads))
    if not leads:
        ctx.summary("Nothing to do: every lead in play has its playbook.")
        return
    route = ai.route(rules, "guide")
    lang = guide_language(rules, ctx.org)
    ctx.plan(model=route.model, fallback=route.fallback, profile=route.profile, language=lang,
             leads=[{"id": lead.id, "name": lead.institution_name, "stage": lead.stage} for lead in leads])
    if ctx.dry:
        catalog = await load_catalog(db, ctx.org_id)
        tin = 0
        for lead in leads:
            facts = await lead_facts(db, lead, profile_of(ctx.org, rules))
            tin += ai.estimate_tokens(system_prompt(rules, ctx.org, catalog.by_id(lead.product), lang) + facts)
        est = ai.estimate_cost(route.model, tin, EST_OUTPUT_TOKENS * len(leads) * (2 if lang == "bn" else 1))
        ctx.plan(estimate_usd=round(est, 4), tokens_in=tin)
        ctx.summary(f"Dry run: would write {len(leads)} playbooks with {route.model}; estimated AI cost ${est:.4f}.")
        return
    done = 0
    for lead in leads:
        try:
            guide, cost = await write_guide(db, ctx.client, org=ctx.org, rules=rules, lead=lead, run_id=ctx.run.id)
        except ai.AiError as exc:
            ctx.log(f"{lead.institution_name}: AI step failed ({exc})", "error")
            await ctx.commit()
            if exc.code in ("budget", "no_key"):
                ctx.run.error = str(exc)
                break
            continue
        ctx.add_cost(cost)
        done += 1
        ctx.count(items_out=1)
        ctx.log(f"{lead.institution_name}: playbook ready (lead with {guide.content.get('best_channel')})")
        await ctx.commit()
    ctx.summary(f"Wrote {done} of {len(leads)} playbooks. AI cost ${ctx.run.cost_usd:.4f}.")
