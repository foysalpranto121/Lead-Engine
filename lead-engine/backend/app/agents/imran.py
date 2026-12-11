"""Imran, Dispatcher (floor 7): sends the approved emails through Brevo and keeps the follow-up sequence. When a
follow-up is due (settings followup_days, max_followups) he prepares it from the company's template; it waits for a
person's approval unless followup_auto is on. Never past the daily limit (daily_email_cap), only inside the send
window, never to an address on the do-not-contact list; the sequence stops when the lead replies or a call settles it.
The n8n "03 Outreach Sender". WhatsApp messages are sent by a person (wa.me link), never by Imran.

A dry run shows what would be sent and which follow-ups are due. It sends nothing and changes nothing.
"""

from datetime import datetime

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.base import RunContext
from app.core.timeutil import utcnow
from app.db.models import Lead, Message
from app.agents import laila
from app.services import countries, outreach
from app.services.leads import add_event
from app.services.profile import profile_of
from app.services.rules import Rules, load_catalog

DEFAULT_BATCH = 20


def _email_ok(lead: Lead) -> str | None:
    return outreach.norm_email(lead.email) if (lead.email_status or "").lower() != "invalid" else None


async def due_followups(db: AsyncSession, org_id: int, rules: Rules, now: datetime | None = None) -> list[tuple[Lead, int]]:
    """(lead, follow-up number) for each contacted lead whose next follow-up is due (n8n 03)."""
    now = now or utcnow()
    steps = outreach.followup_steps(rules)
    if not steps:
        return []
    pending = select(Message.id).where(Message.lead_id == Lead.id, Message.kind == "followup",
                                       Message.status.in_(("draft", "approved"))).exists()
    emailed = select(Message.id).where(Message.lead_id == Lead.id, Message.channel == "email",
                                       Message.kind == "first", Message.status == "sent").exists()
    rows = await db.scalars(select(Lead).where(
        Lead.org_id == org_id, Lead.stage == "contacted", Lead.reply_at.is_(None), Lead.sent_at.is_not(None),
        ~pending, func.coalesce(Lead.followup_count, 0) < len(steps),
        or_(emailed, Lead.delivery_status.like("email sent%"))).order_by(Lead.sent_at))
    out = []
    for lead in rows:
        if (lead.last_call_outcome or "").strip().lower() in outreach.STOP_OUTCOMES or not _email_ok(lead):
            continue
        k = lead.followup_count or 0
        gap = steps[k] - (steps[k - 1] if k else 0)  # sent_at is our last message, so count the gap
        if (now - lead.sent_at).total_seconds() / 86400 >= gap:
            out.append((lead, k + 1))
    return out


async def waiting(db: AsyncSession, org_id: int) -> list[tuple[Message, Lead]]:
    """Approved emails not sent yet, oldest approval first."""
    rows = await db.execute(select(Message, Lead).join(Lead, Lead.id == Message.lead_id).where(
        Message.org_id == org_id, Message.channel == "email", Message.status == "approved")
        .order_by(Message.approved_at, Message.id))
    return [(m, lead) for m, lead in rows.all()]


async def queue_size(db: AsyncSession, org_id: int, rules: Rules) -> int:
    return len(await waiting(db, org_id)) + len(await due_followups(db, org_id, rules))


async def prepare_followups(ctx: RunContext, due: list[tuple[Lead, int]], auto: bool) -> int:
    db, rules = ctx.db, ctx.rules
    templates = await outreach.active_templates(db, ctx.org_id)
    catalog = await load_catalog(db, ctx.org_id)
    sender = await outreach.sender_of(db, ctx.org_id, rules)
    company_wa = outreach.company_whatsapp(ctx.org.whatsapp_number)
    prof = profile_of(ctx.org, rules)
    now = utcnow()
    made = 0
    for lead, step in due:
        tpl = outreach.followup_template(templates, step)
        if tpl is None:
            ctx.log(f"{lead.institution_name}: follow-up {step} is due but there is no follow-up template", "warning")
            continue
        lang = "bn" if tpl.language == "bn" else "en"
        values = outreach.followup_vars(lead, catalog.by_id(lead.product), rules, sender, lang, company_wa=company_wa,
                                        prof=prof)
        msg = Message(
            org_id=ctx.org_id, lead_id=lead.id, channel="email", kind="followup", step=step,
            status="approved" if auto else "draft", to_addr=_email_ok(lead),
            to_name=lead.top_contact_name or lead.institution_name,
            subject=outreach.fill(tpl.subject, values) or f"Re: {lead.message_subject or lead.institution_name}",
            body=outreach.fill(tpl.body, values), language=lang, template_ref=tpl.ref,
            meta={"is_html": bool(tpl.is_html), "auto": auto, "format": tpl.format or "plain"}, agent="imran", due_at=now,
            approved_at=now if auto else None,
        )
        db.add(msg)
        add_event(db, lead, "followup_ready", actor="agent", agent="imran", data={"step": step, "auto": auto})
        made += 1
        ctx.log(f"{lead.institution_name}: follow-up {step} " + ("ready to send" if auto else "waits for approval"))
        await ctx.commit()
    return made


async def run(ctx: RunContext) -> None:
    db, rules = ctx.db, ctx.rules
    now = utcnow()
    auto = rules.text("followup_auto", "no").lower() == "yes"
    due = await due_followups(db, ctx.org_id, rules, now)
    queued = await waiting(db, ctx.org_id)
    cap = rules.int("daily_email_cap", 50)
    # warm-up: a new sender starts small and grows a little every day it sends, so the mailbox providers learn
    # to trust it (rules warmup, warmup_start, warmup_step)
    if rules.on("warmup"):
        days = await outreach.sending_days(db, ctx.org_id)
        cap = min(cap, rules.int("warmup_start", 10) + rules.int("warmup_step", 5) * days)
    sent_before = await outreach.sent_today(db, ctx.org_id)
    room = max(0, cap - sent_before)
    batch = int(ctx.cfg("batch_size", DEFAULT_BATCH))
    # each lead is written to in its own working hours; the run goes on if any approved email may go now
    in_window = any(outreach.in_send_window(rules, now, lead.country) for _m, lead in queued) or (
        not queued and outreach.in_send_window(rules, now))
    start, end, days = outreach.send_window(rules)
    sender = await outreach.sender_of(db, ctx.org_id, rules)
    ctx.count(items_in=len(queued) + len(due))
    ctx.plan(
        sender={"set": sender.ok, "source": sender.source, "brevo_ready": sender.brevo_ready},
        window={"hours": f"{start}-{end}", "days": sorted(days), "open": in_window},
        cap=cap, sent_today=sent_before, followup_auto=auto,
        emails=[{"id": lead.id, "name": lead.institution_name, "kind": m.kind, "step": m.step, "message": m.id}
                for m, lead in queued[:50]],
        followups=[{"id": lead.id, "name": lead.institution_name, "step": step} for lead, step in due[:50]],
    )
    if ctx.dry:
        will = min(len(queued) + (len(due) if auto else 0), room, batch) if in_window and sender.ok else 0
        why = ("" if sender.ok else " No sender email is set, so nothing could be sent.") + (
            "" if in_window else f" Outside the send window ({start}:00-{end}:00 Dhaka).")
        ctx.summary(f"Dry run: {len(queued)} approved emails wait, {len(due)} follow-ups are due"
                    + (" (sent without approval: followup_auto)" if auto and due else
                       " (they would wait for approval)" if due else "")
                    + f"; would send {will} now (today {sent_before} of {cap}).{why}")
        return

    made = await prepare_followups(ctx, due, auto) if due else 0
    if auto and made:
        queued = await waiting(db, ctx.org_id)
    if not queued:
        ctx.summary("Nothing to send." + (f" Prepared {made} follow-ups for approval." if made else ""))
        return
    if not in_window:
        ctx.summary(f"{len(queued)} approved emails wait: outside the send window ({start}:00-{end}:00 Dhaka)."
                    + (f" Prepared {made} follow-ups." if made else ""))
        return
    if room <= 0:
        ctx.summary(f"Daily limit reached ({sent_before} of {cap}); {len(queued)} emails wait for tomorrow.")
        return
    try:
        box = await outreach.outbox(db, ctx.org_id, rules)
    except outreach.SendError as exc:
        ctx.run.error = str(exc)
        ctx.summary(f"Nothing sent: {exc}. {len(queued)} approved emails wait.")
        return

    sent = failed = skipped = 0
    for msg, lead in queued[: min(room, batch)]:
        settled = msg.kind == "followup" and (lead.last_call_outcome or "").lower() in outreach.STOP_OUTCOMES
        if msg.kind != "answer" and (settled or lead.stage not in outreach.SENDABLE_STAGES or (
                lead.reply_at and msg.approved_at and lead.reply_at >= msg.approved_at)):
            msg.status = "cancelled"
            msg.meta = {**(msg.meta or {}), "cancelled": f"lead is {lead.stage}"}
            skipped += 1
            ctx.log(f"{lead.institution_name}: not sent, the lead is {lead.stage}" + (" and replied" if lead.reply_at else ""))
            await ctx.commit()
            continue
        if not outreach.in_send_window(rules, now, lead.country):
            ctx.log(f"{lead.institution_name}: waits for working hours in {lead.country}")
            continue
        if (msg.meta or {}).get("verify") == "invalid":
            msg.status = "cancelled"
            msg.meta = {**(msg.meta or {}), "cancelled": "the address does not exist (verified)"}
            skipped += 1
            ctx.log(f"{lead.institution_name}: not sent, {msg.to_addr} does not exist", "warning")
            await ctx.commit()
            continue
        comp = (msg.meta or {}).get("compliance") or {}
        if countries.region(lead.country) != "bd" and comp.get("hash") != laila._hash(msg):
            # Laila has not seen this version: the same check runs here, so nothing abroad goes unchecked
            comp = laila.check(msg, lead, ctx.org, has_unsubscribe_link=bool(outreach.public_base()))
            comp.update(hash=laila._hash(msg), checked_at=now.isoformat())
            msg.meta = {**(msg.meta or {}), "compliance": comp}
        if comp.get("block") and not (msg.meta or {}).get("compliance_override"):
            ctx.log(f"{lead.institution_name}: held by the compliance check ({'; '.join(comp.get('issues') or [])})",
                    "warning")
            continue
        try:
            provider_id = await outreach.send_email(db, ctx.client, box, ctx.org_id, msg, lead)
        except outreach.SendError as exc:
            if exc.code == "suppressed":
                msg.status = "cancelled"
                msg.meta = {**(msg.meta or {}), "cancelled": "do-not-contact list"}
                skipped += 1
                ctx.log(f"{lead.institution_name}: not sent, {exc}", "warning")
                await ctx.commit()
                continue
            if exc.fatal:
                ctx.run.error = str(exc)
                ctx.log(f"stopped: {exc}", "error")
                break
            outreach.mark_failed(db, msg, lead, str(exc))
            failed += 1
            ctx.log(f"{lead.institution_name}: {exc}", "error")
            await ctx.commit()
            continue
        outreach.mark_sent(db, msg, lead, provider_id=provider_id)
        sent += 1
        ctx.count(items_out=1)
        ctx.log(f"{lead.institution_name}: {msg.kind}{f' {msg.step}' if msg.kind == 'followup' else ''} sent")
        await ctx.commit()
    left = len(queued) - sent - failed - skipped
    ctx.summary(f"Sent {sent} emails" + (f", {failed} failed" if failed else "") + (f", {skipped} skipped" if skipped else "")
                + (f"; {left} wait" if left > 0 else "") + f". Today {sent_before + sent} of {cap}."
                + (f" Prepared {made} follow-ups." if made else ""))
