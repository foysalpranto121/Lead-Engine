"""Rakib, Caller (floor 8): makes the day's call list: call-backs first, then a call after an email that got no
reply, phone-only qualified leads, a second try after no answer, and good leads that need a check. Each line has
the reason and a short script in Bengali. A person makes the calls and writes the outcome; the lead follows.
The n8n "06 Call list". Free: no paid service, and Rakib contacts nobody himself.

A dry run shows the list it would make; it adds nothing.
"""

from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.base import RunContext, next_dhaka_hour
from app.core.timeutil import utcnow
from app.db.models import Call, Lead, Template, User
from app.services import outreach
from app.services.leads import add_event
from app.services.notify import notify_admins
from app.services.phone import normalize_phone
from app.services.rules import Rules, load_catalog

DHAKA = ZoneInfo("Asia/Dhaka")
CALLABLE = ("qualified", "contacted", "needs_check")  # n8n skipped every other status
OUTCOMES = ("interested", "demo_booked", "call_back", "no_answer", "not_interested", "wrong_number", "send_whatsapp")
STAGE_FOR = {"interested": "replied", "demo_booked": "meeting", "not_interested": "lost", "wrong_number": "needs_check"}
DEFAULT_SCRIPT = ("আসসালামু আলাইকুম। আমি {{sender_name}}, {{product_name}} থেকে বলছি। {{contact_bn}}-এর সাথে কি একটু কথা "
                  "বলা যাবে?\n{{call_line}}\n{{one_liner_bn}} এই সপ্তাহে ২০ মিনিটের একটা অনলাইন ডেমো দেখাতে পারি?")


def dhaka_today(now: datetime | None = None) -> date:
    return (now or utcnow()).astimezone(DHAKA).date()


def _days_since(at: datetime | None, now: datetime) -> float:
    return (now - at).total_seconds() / 86400 if at else float("inf")


def _phone(lead: Lead) -> str | None:
    p = normalize_phone(lead.phone) or normalize_phone(lead.whatsapp)
    return p if p and len(p) >= 9 else None


async def candidates(db: AsyncSession, org_id: int, rules: Rules, now: datetime | None = None) -> list[dict]:
    """Who to call today and why, best first (n8n "Pick today's calls")."""
    now = now or utcnow()
    today = dhaka_today(now)
    end_today = datetime.combine(today, datetime.max.time(), DHAKA)
    recent = await db.scalars(select(Call).where(Call.org_id == org_id, Call.date >= today - timedelta(days=3)))
    # already on today's list, or on a recent list with no outcome yet (listed again after 3 days)
    blocked = {c.lead_id for c in recent if c.date == today or (not (c.outcome or "").strip() and (today - c.date).days < 3)}
    call_after = rules.num("call_after_days", 2)
    max_tries = rules.int("call_max_attempts", 3)
    out = []
    for lead in await db.scalars(select(Lead).where(Lead.org_id == org_id, Lead.stage.in_(CALLABLE))):
        phone = _phone(lead)
        if not phone or lead.id in blocked or await outreach.suppressed(db, org_id, phone=phone):
            continue
        cc = lead.call_count or 0
        last = (lead.last_call_outcome or "").strip().lower()
        if lead.next_call_at and lead.next_call_at <= end_today:
            why, prio = "Call back: they asked to be called today", 1
        elif last == "no_answer" and cc < max_tries and _days_since(lead.last_call_at, now) >= 1:
            why, prio = f"No answer last time (attempt {cc + 1} of {max_tries})", 4
        elif cc == 0 and lead.stage == "contacted" and not lead.reply_at and _days_since(lead.sent_at, now) >= call_after:
            why, prio = f"Message sent {int(_days_since(lead.sent_at, now))} days ago, no reply yet", 2
        elif cc == 0 and lead.stage == "qualified" and not outreach.norm_email(lead.email):
            why, prio = "Qualified, no email: the phone is the way in", 3
        elif cc == 0 and lead.stage == "needs_check":
            why, prio = "Good fit: find out who decides and how to reach them", 5
        else:
            continue
        out.append({"lead": lead, "phone": phone, "why": why, "prio": prio})
    out.sort(key=lambda c: (c["prio"], -(c["lead"].intent_score or 0)))
    return out[: max(0, rules.int("calls_per_day", 25))]


def script_for(lead: Lead, product: dict, rules: Rules, template: Template | None) -> str:
    noticed = "; ".join(outreach.observations(lead.notes)) or (lead.pain_summary or "")
    contact = (lead.top_contact_name or "").strip()
    values = {
        "sender_name": rules.text("sender_name") or "(আপনার নাম)", "product_name": product["name"],
        "institution": lead.institution_name or "", "contact_bn": contact or "প্রিন্সিপাল স্যার/ম্যাডাম",
        "call_line": lead.call_line or (f"আমরা দেখেছি: {noticed}" if noticed else ""),
        "one_liner_bn": product.get("one_liner_bn") or product.get("one_liner_en") or "",
        "one_liner": product.get("one_liner_en") or "",
    }
    return outreach.fill(template.body if template else DEFAULT_SCRIPT, values).replace("\n\n", "\n")


def make_call(org_id: int, lead: Lead, phone: str, why: str, product: dict, script: str, today: date) -> Call:
    noticed = "; ".join(outreach.observations(lead.notes)) or (lead.pain_summary or "")
    return Call(
        org_id=org_id, ref=f"{lead.ref}-{today.isoformat()}", date=today, lead_id=lead.id, lead_ref=lead.ref,
        institution=lead.institution_name, contact=(lead.top_contact_name or "").strip() or "Principal / office",
        role=lead.top_contact_role, phone=phone, whatsapp_link=f"https://wa.me/{phone}" if phone.startswith("8801") else None,
        product=product["name"], reason=" | ".join(x for x in (why, f"Noticed: {noticed}" if noticed else "") if x)[:1000],
        script=script,
    )


async def call_template(db: AsyncSession, org_id: int) -> Template | None:
    rows = list(await db.scalars(select(Template).where(Template.org_id == org_id, Template.active.is_(True),
                                                        Template.channel == "call")))
    return next((t for t in rows if t.language == "bn"), None) or (rows[0] if rows else None)


def work_time(rules: Rules, now: datetime) -> bool:
    """The list is made on a work day (settings send_days) between 6:00 and 20:00 in Dhaka."""
    local = now.astimezone(DHAKA)
    _start, _end, days = outreach.send_window(rules)
    return ("mon", "tue", "wed", "thu", "fri", "sat", "sun")[local.weekday()] in days and 6 <= local.hour < 20


async def run(ctx: RunContext) -> None:
    db, rules = ctx.db, ctx.rules
    now = utcnow()
    today = dhaka_today(now)
    picked = await candidates(db, ctx.org_id, rules, now)
    ctx.count(items_in=len(picked))
    ctx.plan(date=today.isoformat(), limit=rules.int("calls_per_day", 25),
             leads=[{"id": c["lead"].id, "name": c["lead"].institution_name, "why": c["why"]} for c in picked])
    if not picked:
        ctx.summary("Nobody to call today.")
        return
    if ctx.dry:
        ctx.summary(f"Dry run: would put {len(picked)} calls on today's list ({today.isoformat()}). Free.")
        return
    if not work_time(rules, now):
        ctx.next_run_at = next_dhaka_hour(8, now)
        ctx.summary("The call list is made on work days between 6:00 and 20:00 (Dhaka). Nothing added now; "
                    "next try at 8:00.")
        return
    catalog = await load_catalog(db, ctx.org_id)
    template = await call_template(db, ctx.org_id)
    for c in picked:
        lead = c["lead"]
        product = catalog.by_id(lead.product)
        db.add(make_call(ctx.org_id, lead, c["phone"], c["why"], product, script_for(lead, product, rules, template), today))
        add_event(db, lead, "call_listed", actor="agent", agent="rakib", data={"why": c["why"]})
        ctx.count(items_out=1)
    await notify_admins(db, ctx.org_id, "calls.ready", {"count": len(picked)}, link="/calls")
    await ctx.commit()
    ctx.summary(f"Today's call list: {len(picked)} calls. They are on the Calls page.")


def callback_at(day: date | None, now: datetime) -> datetime:
    """10:00 in Dhaka on the day they asked for; in two days when no day was given (n8n)."""
    if day is None:
        return now + timedelta(days=2)
    return datetime.combine(day, datetime.min.time().replace(hour=10), DHAKA).astimezone(ZoneInfo("UTC"))


async def record_outcome(db: AsyncSession, call: Call, lead: Lead | None, *, outcome: str, callback_date: date | None,
                         notes: str | None, user: User) -> None:
    """A person wrote down how the call went: the call and its lead follow (n8n "Sync: lead updates")."""
    now = utcnow()
    first = not (call.outcome or "").strip()
    call.outcome, call.callback_date, call.notes = outcome, callback_date, (notes or "").strip() or None
    call.caller, call.synced = user.full_name, "yes"
    if lead is None:
        return
    if first:
        lead.call_count = (lead.call_count or 0) + 1
    lead.last_call_at, lead.last_call_outcome = now, outcome
    lead.next_call_at = callback_at(callback_date, now) if outcome == "call_back" else None
    to = STAGE_FOR.get(outcome)
    if to and lead.stage != to and not (lead.stage in ("meeting", "won") and to == "replied") and lead.stage != "won":
        add_event(db, lead, "stage_changed", user=user, data={"from": lead.stage, "to": to})
        lead.stage = to
    if outcome in ("interested", "demo_booked"):
        lead.handoff, lead.handoff_at = "yes", now
    if outcome == "wrong_number":
        lead.gate_fail_reason = "wrong phone number (call)"
    line = f"Call {call.date.isoformat() if call.date else now.date().isoformat()}: {outcome}" + (
        f" - {call.notes}" if call.notes else "") + f" ({user.full_name})"
    lead.notes = " | ".join(x for x in (line, lead.notes) if x)[:3000]
    add_event(db, lead, "call", user=user, data={"outcome": outcome, "notes": call.notes,
                                                 "callback": callback_date.isoformat() if callback_date else None})
    if outcome in outreach.STOP_OUTCOMES:
        stopped = await outreach.cancel_pending(db, lead.id, kinds=("followup",), why=f"call: {outcome}")
        if stopped:
            add_event(db, lead, "followups_stopped", user=user, data={"reason": outcome})
