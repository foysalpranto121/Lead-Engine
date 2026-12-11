"""Mithila, Qualifier (floor 4): scores each researched lead with AI (need, urgency, who), adds the stack, decay
and size bonuses, looks up staff emails with Hunter when a promising lead has no decision maker, and runs the
qualified gate. The n8n "02 Lead Processor" (its message-writing step comes with Sadia in Phase 3).

A dry run shows which leads would be scored, the model and an estimate of the cost; it calls no AI.
"""

import httpx
from sqlalchemy import func, select

from app.agents.base import RunContext
from app.agents.qualify_logic import (
    ScoreAnswer,
    gate,
    hunter_contacts,
    lead_text,
    score,
    system_prompt,
    website_url_of,
)
from app.core.timeutil import utcnow
from app.db.models import Contact, Lead, LeadResearch
from app.services import ai, hunter
from app.services.crawler import is_bd_mobile, norm_phone
from app.services.keys import get_key
from app.services.leads import add_event
from app.services.profile import agent_name, profile_of
from app.services.rules import load_catalog, load_roles

MAX_ATTEMPTS = 3
EST_OUTPUT_TOKENS = 700

LEAD_FIELDS = (
    "source", "source_url", "signal_type", "signal_count", "post_text", "post_date", "author_name", "author_title",
    "institution_name", "institution_type", "country", "city", "website", "email", "email_status", "phone",
    "whatsapp", "fb_page_url", "student_count", "notes", "product", "need_score", "urgency_score", "ref",
)


def lead_dict(lead: Lead) -> dict:
    return {f: getattr(lead, f) for f in LEAD_FIELDS}


def site_dict(r: LeadResearch | None) -> dict:
    if r is None:
        return {}
    return {"ok": r.ok, "error": r.error, "text": r.text, "emails": r.emails or [], "phones": r.phones or [],
            "facebook": r.facebook or [], "linkedin": r.linkedin or [], "powered_by": r.powered_by or [],
            "system_hints": r.system_hints or [], "copyright_year": r.copyright_year, "pages": r.pages or []}


async def queue(ctx: RunContext, limit: int) -> list[tuple[Lead, LeadResearch]]:
    stmt = (
        select(Lead, LeadResearch)
        .join(LeadResearch, LeadResearch.lead_id == Lead.id)
        .where(Lead.org_id == ctx.org_id, Lead.stage == "new", LeadResearch.scored_at.is_(None))
        .order_by(Lead.captured_at, Lead.id)
        .limit(limit)
    )
    return [(lead, research) for lead, research in (await ctx.db.execute(stmt)).all()]


async def save_contacts(ctx: RunContext, lead: Lead, contacts: list[dict]) -> int:
    existing = list(await ctx.db.scalars(select(Contact).where(Contact.lead_id == lead.id)))
    have = {(c.email or "").lower() for c in existing if c.email} | {
        (c.full_name or "").strip().lower() for c in existing if c.full_name}
    n = await ctx.db.scalar(select(func.count()).select_from(Contact).where(Contact.org_id == ctx.org_id,
                                                                         Contact.ref.like(f"{lead.ref}-C%"))) or 0
    added = 0
    for c in contacts:
        email = (c.get("email") or "").lower() or None
        name = (c.get("full_name") or "").strip() or None
        if (email and email in have) or (name and name.lower() in have):
            continue
        n += 1
        phone = norm_phone(c.get("phone")) or None
        ctx.db.add(Contact(
            org_id=ctx.org_id, ref=f"{lead.ref}-C{n}", lead_id=lead.id, lead_ref=lead.ref,
            institution_name=lead.institution_name, full_name=name, role=c.get("role") or None,
            priority=c.get("priority") or None, email=email,
            email_status=c.get("email_status") or ("unverified" if email else None), phone=phone,
            whatsapp=phone if is_bd_mobile(phone) else None, linkedin_url=c.get("linkedin_url") or None,
            source=c.get("source") or None, is_signal_author=bool(c.get("is_signal_author")),
        ))
        have |= {x for x in (email, name and name.lower()) if x}
        added += 1
    return added


async def run(ctx: RunContext) -> None:
    db, rules = ctx.db, ctx.rules
    batch = int(ctx.cfg("batch_size", rules.int("batch_size", 10)))
    items = await queue(ctx, batch)
    ctx.count(items_in=len(items))
    waiting = await db.scalar(
        select(func.count()).select_from(Lead).outerjoin(LeadResearch, LeadResearch.lead_id == Lead.id)
        .where(Lead.org_id == ctx.org_id, Lead.stage == "new", LeadResearch.id.is_(None))) or 0
    if not items:
        ctx.summary("Nothing to score." + (f" {waiting} new leads wait for {agent_name(ctx.org, 'tanvir')} to read them." if waiting else ""))
        return
    catalog = await load_catalog(db, ctx.org_id)
    roles = await load_roles(db, ctx.org_id)
    route = ai.route(rules, "score")
    prof = profile_of(ctx.org, rules)
    system = system_prompt(prof, catalog)
    prompts = []
    for lead, research in items:
        url, _fb = website_url_of(lead_dict(lead))
        prompts.append(lead_text(lead_dict(lead), url or (research.website or ""), site_dict(research)))
    ctx.plan(model=route.model, fallback=route.fallback, profile=route.profile,
             leads=[{"id": lead.id, "name": lead.institution_name} for lead, _ in items])

    if ctx.dry:
        tin = sum(ai.estimate_tokens(system + p) for p in prompts)
        est = ai.estimate_cost(route.model, tin, EST_OUTPUT_TOKENS * len(prompts))
        ctx.plan(estimate_usd=round(est, 4), tokens_in=tin)
        ctx.summary(f"Dry run: would score {len(items)} leads with {route.model} (about {tin:,} tokens in); "
                    f"estimated AI cost ${est:.4f}.")
        return

    hunter_key = None
    if rules.on("hunter_enabled"):
        hunter_key, _ = await get_key(db, ctx.org_id, "hunter")
    counts: dict[str, int] = {}
    for (lead, research), user_prompt in zip(items, prompts, strict=True):
        now = utcnow()
        try:
            res = await ai.complete_json(
                db, ctx.client, org_id=ctx.org_id, rules=rules, task="score", system=system, user=user_prompt,
                schema=ScoreAnswer, agent="mithila", run_id=ctx.run.id, lead_id=lead.id)
        except ai.AiError as exc:
            research.score_attempts += 1
            research.last_error = f"{exc.code}: {exc}"[:500]
            ctx.log(f"{lead.institution_name}: AI step failed ({exc})", "error")
            if research.score_attempts >= MAX_ATTEMPTS:
                add_event(db, lead, "stage_changed", actor="agent", agent="mithila",
                          data={"from": lead.stage, "to": "needs_check"})
                lead.stage = "needs_check"
                lead.is_qualified = "needs_check"
                lead.gate_fail_reason = f"AI scoring failed {MAX_ATTEMPTS} times: {exc}"[:500]
            await ctx.commit()
            if exc.code in ("budget", "no_key"):
                ctx.run.error = str(exc)
                break
            continue
        ctx.add_cost(res.cost)
        before = lead_dict(lead)
        scored = score(before, res.data, site_dict(research), rules, roles, catalog, now, prof)
        after = {**before, **scored["lead"]}
        contacts = scored["contacts"]
        if scored["cold"]:
            stage = "cold"
            changes = scored["lead"]
        else:
            if scored["needs_hunter"] and hunter_key:
                try:
                    found = hunter_contacts(await hunter.domain_search(ctx.client, hunter_key, scored["domain"]))
                    contacts += found
                    add_event(db, lead, "hunter", actor="agent", agent="tanvir", data={"found": len(found)})
                except (hunter.HunterError, httpx.HTTPError) as exc:
                    ctx.log(f"{lead.institution_name}: Hunter failed ({exc or type(exc).__name__})", "warning")
            g = gate(after, scored, contacts, rules, roles, now, prof)
            stage = g["status"]
            changes = {**scored["lead"], **g["lead"]}
            await save_contacts(ctx, lead, g["contacts"])
        for k, v in changes.items():
            setattr(lead, k, v)
        research.scored_at = now
        research.score_attempts += 1
        research.last_error = None
        add_event(db, lead, "scored", actor="agent", agent="mithila", data={
            "intent": lead.intent_score, "label": lead.intent_label, "need": lead.need_score,
            "urgency": lead.urgency_score, "who": lead.who_score, "product": lead.product, "model": res.model_used,
        })
        add_event(db, lead, "stage_changed", actor="agent", agent="mithila", data={"from": lead.stage, "to": stage})
        lead.stage = stage
        counts[stage] = counts.get(stage, 0) + 1
        ctx.count(items_out=1)
        ctx.log(f"{lead.institution_name}: {lead.intent_label} {lead.intent_score} -> {stage}"
                + (f" ({lead.gate_fail_reason})" if lead.gate_fail_reason else ""))
        await ctx.commit()
    done = ", ".join(f"{n} {s.replace('_', ' ')}" for s, n in sorted(counts.items()))
    ctx.summary(f"Scored {sum(counts.values())} of {len(items)} leads" + (f": {done}" if done else "")
                + f". AI cost ${ctx.run.cost_usd:.4f}.")
