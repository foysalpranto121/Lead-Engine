"""Sadia, Copywriter (floor 6): writes the first message for each qualified lead: the email (the company's template
with her personal line), a WhatsApp text and a question for the caller. She checks her own work against the
writing rules and fixes it (at most twice). Then the lead waits for a person's approval. The n8n "02 Lead
Processor" message step.

Drafts n8n already wrote (the old Sheet's message columns) are reused as they are: no AI, no cost.
A WhatsApp text for a cold lead is kept "held": WhatsApp is for leads that showed interest, asked for it on a call
or gave their number themselves (PLAN §7). The WhatsApp page offers it once that happens.
A dry run shows which leads would be written, the model and an estimate of the cost; it calls no AI.
"""

from dataclasses import dataclass, field

import httpx
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.base import RunContext
from app.agents.write_logic import (
    WriteAnswer,
    check,
    context_block,
    draft_warnings,
    fix_prompt,
    system_prompt,
    with_feedback,
)
from app.core.timeutil import utcnow
from app.db.models import Lead, LeadEvent, Message, Organization, Template, User
from app.services import ai, knowledge, outreach
from app.services.leads import add_event
from app.services.notify import notify_admins
from app.services.profile import profile_of
from app.services.rules import Catalog, Rules, load_catalog

MAX_FIX = 2  # rule-check rounds after the first answer
MAX_FAILS = 3  # AI failures on one lead before a person looks at it
EST_OUTPUT_TOKENS = 350


@dataclass
class Written:
    drafts: list[Message] = field(default_factory=list)
    source: str = "ai"  # ai | n8n
    cost: float = 0.0
    model: str | None = None
    fixes: int = 0
    problems: list[str] = field(default_factory=list)
    call_line: str = ""


@dataclass
class Reach:
    email: str | None
    whatsapp: str | None
    blocked: list[str]  # addresses on the do-not-contact list


async def reach_of(db: AsyncSession, org_id: int, lead: Lead) -> Reach:
    """Where a message may go: an email that is not invalid, a WhatsApp number; never a suppressed one."""
    blocked = []
    email = outreach.norm_email(lead.email) if (lead.email_status or "").lower() != "invalid" else None
    if email and await outreach.suppressed(db, org_id, email=email):
        blocked.append("email")
        email = None
    wa = outreach.wa_number(lead.whatsapp)
    if wa and await outreach.suppressed(db, org_id, phone=wa):
        blocked.append("whatsapp")
        wa = None
    return Reach(email, wa, blocked)


def queue_stmt(org_id: int):
    """Qualified leads Sadia has not written for yet. A lead with neither email nor WhatsApp gets only the caller's
    question, once; the call list takes it from there."""
    has_first = select(Message.id).where(Message.lead_id == Lead.id, Message.kind == "first",
                                         Message.status != "cancelled").exists()
    drafted = select(LeadEvent.id).where(LeadEvent.lead_id == Lead.id, LeadEvent.kind == "drafted").exists()
    return select(Lead).where(Lead.org_id == org_id, Lead.stage == "qualified", ~has_first, ~drafted)


async def queue(ctx: RunContext, limit: int) -> list[Lead]:
    stmt = queue_stmt(ctx.org_id).order_by(Lead.intent_score.desc().nulls_last(), Lead.qualified_at, Lead.id).limit(limit)
    return list(await ctx.db.scalars(stmt))


async def queue_size(db: AsyncSession, org_id: int) -> int:
    return await db.scalar(select(func.count()).select_from(queue_stmt(org_id).subquery())) or 0


def reusable(lead: Lead) -> bool:
    """n8n already wrote this lead's message (the old Sheet's columns)."""
    return bool((lead.message_text or "").strip())


def will_reuse(lead: Lead, reach: Reach) -> bool:
    """The n8n text covers the way we can reach the lead now, so no AI is needed."""
    if not reusable(lead):
        return False
    if reach.email or (reach.whatsapp and outreach.wa_from_notes(lead.notes)):
        return True
    return not reach.whatsapp and bool(lead.call_line)  # no address to write to: n8n's call question is enough


def _draft(lead: Lead, *, channel: str, to: str, subject: str | None, body: str, lang: str, status: str,
           template: str | None, meta: dict, user: User | None) -> Message:
    return Message(approved_at=utcnow() if status == "approved" else None,org_id=lead.org_id, lead_id=lead.id, channel=channel, kind="first", step=0, status=status,
                   to_addr=to, to_name=lead.top_contact_name or lead.institution_name, subject=subject, body=body,
                   language=lang, template_ref=template, meta=meta, agent=None if user else "sadia",
                   created_by_id=user.id if user else None)


async def write_lead(
    db: AsyncSession,
    client: httpx.AsyncClient,
    *,
    org_id: int,
    rules: Rules,
    lead: Lead,
    catalog: Catalog,
    templates: list[Template],
    reach: Reach,
    feedback: str | None = None,
    previous: dict | None = None,
    run_id: int | None = None,
    user: User | None = None,
    allow_reuse: bool = True,
) -> Written:
    """Writes (or reuses) the lead's first message and adds the drafts. Raises ai.AiError when the AI fails."""
    product = catalog.by_id(lead.product)
    lang = outreach.lead_language(lead.country, rules)
    tpl = outreach.first_template(templates, lang)
    tlang = "bn" if tpl is not None and tpl.language == "bn" else ("en" if tpl is not None else lang)
    sender = await outreach.sender_of(db, org_id, rules)
    link = outreach.demo_link(rules, product)
    status = "approved" if rules.text("auto_send", "no").lower() == "yes" else "draft"
    wa_status = "draft" if outreach.whatsapp_reason(lead) else "held"
    org = await db.get(Organization, org_id)
    company_wa = outreach.company_whatsapp(org.whatsapp_number if org else None)
    warnings = draft_warnings(sender_name=sender.name, has_template=tpl is not None)
    out = Written()

    if allow_reuse and not feedback and will_reuse(lead, reach):
        out.source = "n8n"
        meta = {"source": "n8n", "warnings": warnings}
        if reach.email:
            subject = lead.message_subject or f"{product['name']} for {lead.institution_name or 'your team'}"
            out.drafts.append(_draft(lead, channel="email", to=reach.email, subject=subject, body=lead.message_text,
                                     lang=tlang, status=status, template=tpl.ref if tpl else None,
                                     meta={**meta, "format": tpl.format if tpl else "plain"}, user=user))
        old = outreach.wa_from_notes(lead.notes)
        if reach.whatsapp and old:
            out.drafts.append(_draft(lead, channel="whatsapp", to=reach.whatsapp, subject=None, body=old[1],
                                     lang=lang, status=wa_status, template=None, meta=meta, user=user))
        out.call_line = lead.call_line or ""
        for d in out.drafts:
            db.add(d)
        return out

    prof = profile_of(org, rules)
    system = system_prompt(product, lead, lang, sender.name, link, prof)
    brief = knowledge.guide_brief(await knowledge.style_guide(db, org_id))
    if brief:
        # Tania's style guide from the company's own material: followed where it fits the rules above
        system += f"\n\nThe company's email style guide (follow it where it does not break the rules above):\n{brief}"
    context = with_feedback(context_block(lead, prof), feedback, previous)
    user_prompt = context
    answer: dict = {}
    problems: list[str] = []
    for round_no in range(MAX_FIX + 1):
        res = await ai.complete_json(db, client, org_id=org_id, rules=rules, task="write", system=system,
                                     user=user_prompt, schema=WriteAnswer, agent="sadia", run_id=run_id,
                                     lead_id=lead.id, temperature=0.6, max_tokens=900)
        out.cost += res.cost
        out.model = res.model_used
        answer = res.data
        problems = check(answer, lang=lang, product_name=product["name"], link=link, call_bengali=prof.local_bd or lang == "bn",
                         needs_whatsapp=bool(reach.whatsapp))
        if not problems:
            break
        if round_no < MAX_FIX:
            out.fixes += 1
            user_prompt = fix_prompt(context, answer, problems)
    out.problems = problems

    values = outreach.first_vars(lead, product, rules, sender, tlang, answer["personal_line"], company_wa=company_wa,
                                 prof=prof)
    meta = {"source": "ai", "model": out.model, "fixes": out.fixes, "problems": problems, "warnings": warnings,
            "personal_line": answer["personal_line"], "ai_subject": answer["subject"], "cost": round(out.cost, 6),
            "is_html": bool(tpl and tpl.is_html)}
    if feedback:
        meta["feedback"] = feedback[:600]
    if reach.email:
        subject = (outreach.fill(tpl.subject, values) if tpl else "") or answer["subject"] or \
            f"{product['name']} for {lead.institution_name or 'your team'}"
        body = outreach.fill(tpl.body, values) if tpl else answer["personal_line"]
        out.drafts.append(_draft(lead, channel="email", to=reach.email, subject=subject, body=body, lang=tlang,
                                 status=status, template=tpl.ref if tpl else None,
                                 meta={**meta, "format": tpl.format if tpl else "plain"}, user=user))
    if reach.whatsapp and answer["whatsapp_text"]:
        text = answer["whatsapp_text"]
        if values["demo_link"] and values["demo_link"] not in text:
            text += f"\n{values['demo_link']}"
        out.drafts.append(_draft(lead, channel="whatsapp", to=reach.whatsapp, subject=None, body=text, lang=lang,
                                 status=wa_status, template=None, meta=meta, user=user))
    out.call_line = answer["call_line"][:300]
    for d in out.drafts:
        db.add(d)
    return out


def apply_to_lead(db: AsyncSession, lead: Lead, written: Written, rules: Rules, *, user: User | None = None) -> None:
    """The lead's Sheet columns follow the drafts; with a draft it waits for approval."""
    email = next((d for d in written.drafts if d.channel == "email"), None)
    wa = next((d for d in written.drafts if d.channel == "whatsapp"), None)
    if email:
        lead.message_subject, lead.message_text = email.subject, email.body
    elif wa:
        lead.message_text = wa.body
    if written.call_line:
        lead.call_line = written.call_line
    lead.channel = "+".join(c for c, ok in (("email", email), ("whatsapp", wa), ("call", lead.phone)) if ok) or None
    lead.approved = "yes" if email is not None and email.status == "approved" else ""
    actor = {"actor": "user", "user": user} if user else {"actor": "agent", "agent": "sadia"}
    add_event(db, lead, "drafted", **actor, data={
        "channels": [d.channel for d in written.drafts], "source": written.source, "model": written.model,
        "fixes": written.fixes, "problems": len(written.problems),
        "held": [d.channel for d in written.drafts if d.status == "held"]})
    if any(d.status != "held" for d in written.drafts) and lead.stage == "qualified":
        add_event(db, lead, "stage_changed", **actor, data={"from": lead.stage, "to": "approval"})
        lead.stage = "approval"


async def failures(db: AsyncSession, lead_id: int) -> int:
    return await db.scalar(select(func.count()).select_from(LeadEvent).where(
        LeadEvent.lead_id == lead_id, LeadEvent.kind == "write_failed")) or 0


async def run(ctx: RunContext) -> None:
    db, rules = ctx.db, ctx.rules
    batch = int(ctx.cfg("batch_size", rules.int("batch_size", 10)))
    leads = await queue(ctx, batch)
    ctx.count(items_in=len(leads))
    if not leads:
        ctx.summary("Nothing to write: every qualified lead has its message.")
        return
    catalog = await load_catalog(db, ctx.org_id)
    templates = await outreach.active_templates(db, ctx.org_id)
    route = ai.route(rules, "write")
    plans = []
    for lead in leads:
        reach = await reach_of(db, ctx.org_id, lead)
        how = "n8n" if will_reuse(lead, reach) else ("skip" if reach.blocked and not (reach.email or reach.whatsapp)
                                                         else "ai")
        plans.append((lead, reach, how))
    ctx.plan(model=route.model, fallback=route.fallback, profile=route.profile,
             leads=[{"id": lead.id, "name": lead.institution_name, "how": how,
                     "channels": [c for c, ok in (("email", reach.email), ("whatsapp", reach.whatsapp)) if ok]}
                    for lead, reach, how in plans])
    to_write = [(lead, reach) for lead, reach, how in plans if how == "ai"]
    reused = sum(how == "n8n" for _, _, how in plans)
    blocked = sum(how == "skip" for _, _, how in plans)

    if ctx.dry:
        tin = 0
        sender = await outreach.sender_of(db, ctx.org_id, rules)
        for lead, _reach in to_write:
            product = catalog.by_id(lead.product)
            lang = outreach.lead_language(lead.country, rules)
            prof = profile_of(ctx.org, rules)
            tin += ai.estimate_tokens(system_prompt(product, lead, lang, sender.name, outreach.demo_link(rules, product),
                                                    prof) + context_block(lead, prof))
        est = ai.estimate_cost(route.model, tin, EST_OUTPUT_TOKENS * len(to_write)) * 1.3  # some drafts need a fix
        ctx.plan(estimate_usd=round(est, 4), tokens_in=tin, reuse=reused)
        ctx.summary(f"Dry run: would write {len(to_write)} messages with {route.model} (estimated AI cost ${est:.4f})"
                    + (f" and reuse {reused} drafts n8n wrote (free)" if reused else "")
                    + (f"; {blocked} leads are on the do-not-contact list" if blocked else "") + ".")
        return

    made = held = fixed = flagged = 0
    for lead, reach, how in plans:
        if how == "skip":  # every address is on the do-not-contact list: no message, no AI
            add_event(db, lead, "stage_changed", actor="agent", agent="sadia", data={"from": lead.stage, "to": "lost"})
            lead.stage, lead.gate_fail_reason = "lost", "on the do-not-contact list"
            ctx.log(f"{lead.institution_name}: on the do-not-contact list -> lost", "warning")
            ctx.count(items_out=1)
            await ctx.commit()
            continue
        try:
            written = await write_lead(db, ctx.client, org_id=ctx.org_id, rules=rules, lead=lead, catalog=catalog,
                                       templates=templates, reach=reach, run_id=ctx.run.id)
        except ai.AiError as exc:
            add_event(db, lead, "write_failed", actor="agent", agent="sadia", data={"error": str(exc)[:200]})
            ctx.log(f"{lead.institution_name}: AI step failed ({exc})", "error")
            if await failures(db, lead.id) + 1 >= MAX_FAILS:
                add_event(db, lead, "stage_changed", actor="agent", agent="sadia",
                          data={"from": lead.stage, "to": "needs_check"})
                lead.stage, lead.is_qualified = "needs_check", "needs_check"
                lead.gate_fail_reason = f"the message could not be written {MAX_FAILS} times: {exc}"[:500]
            await ctx.commit()
            if exc.code in ("budget", "no_key"):
                ctx.run.error = str(exc)
                break
            continue
        ctx.add_cost(written.cost)
        await db.flush()
        apply_to_lead(db, lead, written, rules)
        if not written.drafts and (lead.email or lead.whatsapp) and not lead.phone:
            # Neither the email nor the number can be used, and there is no phone to call.
            add_event(db, lead, "stage_changed", actor="agent", agent="sadia",
                      data={"from": lead.stage, "to": "needs_check"})
            lead.stage, lead.is_qualified = "needs_check", "needs_check"
            lead.gate_fail_reason = "no usable email, WhatsApp number or phone"
        made += sum(d.status != "held" for d in written.drafts)
        held += sum(d.status == "held" for d in written.drafts)
        fixed += written.fixes > 0
        flagged += bool(written.problems)
        ctx.log(f"{lead.institution_name}: {', '.join(d.channel for d in written.drafts) or 'call question only'}"
                + (" (from n8n)" if written.source == "n8n" else
                   f" ({written.fixes} fix{'es' if written.fixes != 1 else ''})" if written.fixes else "")
                + (f"; still: {'; '.join(written.problems)[:200]}" if written.problems else ""),
                "warning" if written.problems else "info")
        ctx.count(items_out=1)
        await ctx.commit()
    if made:
        await notify_admins(db, ctx.org_id, "approvals.ready", {"count": made}, link="/approvals")
        await ctx.commit()
    ctx.summary(f"Wrote {made} drafts for approval for {ctx.run.items_out} leads"
                + (f" ({reused} reused from n8n)" if reused else "")
                + (f"; {held} WhatsApp texts kept for later (cold leads get email or a call first)" if held else "")
                + (f"; {fixed} needed a fix" if fixed else "") + (f"; {flagged} still break a rule" if flagged else "")
                + f". AI cost ${ctx.run.cost_usd:.4f}.")


async def rewrite(db: AsyncSession, client: httpx.AsyncClient, *, org_id: int, rules: Rules, lead: Lead,
                  feedback: str | None, user: User) -> Written:
    """A person asked for a new version: the open drafts are replaced by new ones (AI, never the n8n text)."""
    old = list(await db.scalars(select(Message).where(Message.lead_id == lead.id, Message.kind == "first",
                                                       Message.status.in_(("draft", "approved", "held")))))
    previous = {}
    for m in old:
        if m.channel == "email":
            previous["email subject"], previous["email"] = m.subject, (m.meta or {}).get("personal_line") or m.body[:600]
        else:
            previous["whatsapp_text"] = m.body
    written = await write_lead(db, client, org_id=org_id, rules=rules, lead=lead,
                               catalog=await load_catalog(db, org_id),
                               templates=await outreach.active_templates(db, org_id),
                               reach=await reach_of(db, org_id, lead), feedback=feedback, previous=previous or None,
                               user=user, allow_reuse=False)
    for m in old:
        m.status = "cancelled"
        m.meta = {**(m.meta or {}), "cancelled": "rewritten"}
    await db.flush()
    apply_to_lead(db, lead, written, rules, user=user)
    return written
