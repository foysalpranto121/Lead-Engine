"""Nusrat, Inbox Manager (floor G): reads each reply: what kind it is, a one-line summary and, for a question, a
suggested answer. The lead follows (interested and questions go to a person at once, "not now" to nurture, "not
interested" to lost, unsubscribe onto the do-not-contact list) and its follow-ups stop. Hot replies reach the team
right away (in the app, and in the company's Telegram chat when one is set). The n8n "04 Reply Handler".

Replies come from the company mailbox (IMAP, read-only) when one is set up, or are pasted by a person (WhatsApp,
calls). An answer is only sent without a person when auto_reply is on, and then only by email (Imran sends it).
A dry run counts what waits and estimates the cost; it reads no mailbox and calls no AI.
"""

import re
from datetime import date, timedelta

import httpx
from pydantic import BaseModel, field_validator
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.base import RunContext
from app.core.timeutil import utcnow
from app.db.models import Lead, Message, Organization, Reply, User
from app.services import ai, mailbox, outreach, smtp_send, telegram
from app.services.keys import get_key
from app.services.leads import add_event
from app.services.notify import notify_admins, notify_user
from app.services.profile import profile_of
from app.services.rules import Rules, load_catalog

MAX_ATTEMPTS = 3
EST_OUTPUT_TOKENS = 250
CATEGORIES = ("Interested", "Question", "Not now", "Not interested", "Unsubscribe")
_CAT = {c.lower(): c for c in CATEGORIES}
# the stage a reply moves the lead to (n8n: Not now -> Nurture, Not interested -> Lost, Unsubscribe -> Unsubscribed)
STAGE_FOR = {"Interested": "replied", "Question": "replied", "Not now": "nurture", "Not interested": "lost",
             "Unsubscribe": "lost"}
BUMP = {"Interested": 20, "Question": 10}
KEEP_STAGE = {"meeting", "won"}  # a reply never moves a lead back from these

PROMPT = """You handle replies to {NAME} sales outreach. {NAME} is {WHAT}. Company facts you may use (do not invent anything else):
{COMPANY}

Classify the reply and return ONLY JSON:
{
 "category": "Interested"|"Question"|"Not now"|"Not interested"|"Unsubscribe",
 "summary": string,                    // one short English sentence
 "timeline_months": number|null,       // if they mention when they will decide
 "student_count": number|null,         // their size in {SIZE}, if they mention it
 "answer": string,                     // only for "Question": a short helpful answer in the SAME language as the reply,
                                       // never quote prices or discounts, offer a 20-minute demo call. Else "".
 "confidence": 0-1                     // how sure you are the answer is correct and safe to send without a human
}"""


def _num(v) -> float | None:
    if v is None or isinstance(v, bool):
        return None
    try:
        return float(re.sub(r"[^\d.]", "", str(v)) or "x")
    except ValueError:
        return None


class ReplyAnswer(BaseModel):
    category: str
    summary: str = ""
    timeline_months: float | None = None
    student_count: int | None = None
    answer: str = ""
    confidence: float = 0.0

    @field_validator("category", mode="before")
    @classmethod
    def _category(cls, v):
        c = _CAT.get(re.sub(r"\s+", " ", str(v or "")).strip().lower())
        if c is None:
            raise ValueError(f"category must be one of {', '.join(CATEGORIES)}")
        return c

    @field_validator("timeline_months", mode="before")
    @classmethod
    def _months(cls, v):
        return _num(v)

    @field_validator("student_count", mode="before")
    @classmethod
    def _count(cls, v):
        n = _num(v)
        return int(round(n)) if n else None

    @field_validator("confidence", mode="before")
    @classmethod
    def _unit(cls, v):
        n = _num(v)
        return max(0.0, min(1.0, n)) if n is not None else 0.0

    @field_validator("summary", "answer", mode="before")
    @classmethod
    def _text(cls, v):
        return "" if v is None else str(v).strip()


def system_prompt(rules: Rules, org: Organization, product: dict) -> str:
    prof = profile_of(org, rules)
    name = prof.company
    kind = prof.industry or "a company"
    what = f"{kind} for {product.get('for_whom') or prof.customer_plural}: {product.get('one_liner_en') or ''}"
    facts = prof.description or ", ".join(x for x in (name, prof.location) if x) + "."
    return (PROMPT.replace("{NAME}", name).replace("{WHAT}", what.rstrip(": ")).replace("{SIZE}", prof.size_unit)
            .replace("{COMPANY}", facts))


async def last_message_text(db: AsyncSession, lead: Lead) -> str:
    m = await db.scalar(select(Message).where(Message.lead_id == lead.id, Message.status == "sent")
                        .order_by(Message.sent_at.desc()).limit(1))
    return ((m.body if m else None) or lead.message_text or "")[:1500]


async def classify(db: AsyncSession, client: httpx.AsyncClient, *, org: Organization, rules: Rules, reply: Reply,
                   run_id: int | None = None, user: User | None = None) -> float:
    """Reads one reply with AI and applies what it says. Returns the cost. Raises ai.AiError (counted)."""
    lead = await db.get(Lead, reply.lead_id) if reply.lead_id else None
    if lead is None:
        raise ValueError("the reply has no lead")
    product = (await load_catalog(db, org.id)).by_id(lead.product)
    user_prompt = (f"--- OUR LAST MESSAGE ---\n{await last_message_text(db, lead)}\n\n"
                   f"--- THEIR REPLY ({reply.channel}) ---\n{reply.text[:4000]}")
    try:
        res = await ai.complete_json(db, client, org_id=org.id, rules=rules, task="classify_reply",
                                     system=system_prompt(rules, org, product), user=user_prompt, schema=ReplyAnswer,
                                     agent="nusrat", run_id=run_id, lead_id=lead.id, temperature=0.3, max_tokens=900)
    except ai.AiError as exc:
        reply.attempts = (reply.attempts or 0) + 1
        reply.error = f"{exc.code}: {exc}"[:500]
        raise
    await apply(db, org=org, rules=rules, reply=reply, lead=lead, ans=res.data, model=res.model_used, user=user)
    return res.cost


async def apply(db: AsyncSession, *, org: Organization, rules: Rules, reply: Reply, lead: Lead, ans: dict,
                model: str | None, user: User | None = None) -> None:
    """What a reply changes (n8n "Decide next step"): the reply's reading, the lead's stage and columns, the
    follow-ups, the do-not-contact list, the team's notifications and (when allowed) an automatic answer."""
    now = utcnow()
    cat = ans["category"]
    email_to = outreach.norm_email(lead.email) if reply.channel == "email" else None
    can_auto = (rules.text("auto_reply", "no").lower() == "yes" and cat == "Question" and bool(ans.get("answer"))
                and float(ans.get("confidence") or 0) >= rules.num("auto_reply_min_confidence", 0.8)
                and email_to is not None)
    human_now = cat == "Interested" or (cat == "Question" and not can_auto)
    reply.category, reply.summary, reply.answer = cat, ans.get("summary") or None, ans.get("answer") or None
    reply.confidence, reply.timeline_months = ans.get("confidence"), ans.get("timeline_months")
    reply.student_count, reply.model, reply.hot = ans.get("student_count"), model, human_now
    reply.status, reply.classified_at, reply.error = "read", now, None
    actor = {"actor": "user", "user": user} if user else {"actor": "agent", "agent": "nusrat"}

    lead.reply_text, lead.reply_category, lead.reply_at = reply.text[:2000], cat, reply.received_at or now
    lead.intent_score = min(100, (lead.intent_score or 0) + BUMP.get(cat, 0))
    if human_now:
        lead.handoff, lead.handoff_at = "yes", now
    elif not lead.handoff:
        lead.handoff = "no"
    if reply.student_count and not lead.student_count:
        lead.student_count = reply.student_count
    note = f"Reply {now.date().isoformat()}: {reply.summary or cat}"
    lead.notes = " | ".join(x for x in (lead.notes, note) if x)[-1500:]
    add_event(db, lead, "replied", **actor, data={"category": cat, "summary": reply.summary, "channel": reply.channel,
                                                   "hot": human_now})
    stopped = await outreach.cancel_pending(db, lead.id, why="the lead replied")
    if stopped:
        add_event(db, lead, "followups_stopped", **actor, data={"count": stopped})
    to = STAGE_FOR.get(cat, "replied")
    if lead.stage not in KEEP_STAGE and lead.stage != to:
        add_event(db, lead, "stage_changed", **actor, data={"from": lead.stage, "to": to})
        lead.stage = to
    if cat == "Unsubscribe":
        for kind, value in (("email", reply.from_addr if reply.channel == "email" else None), ("email", lead.email),
                            ("phone", lead.whatsapp), ("phone", lead.phone)):
            if value:
                await outreach.suppress(db, org.id, kind, value, reason="unsubscribe", lead_id=lead.id,
                                        user_id=user.id if user else None, note="asked in a reply")
        add_event(db, lead, "suppressed", **actor, data={"reason": "unsubscribe"})
    if can_auto:
        msg = Message(org_id=org.id, lead_id=lead.id, channel="email", kind="answer", step=0, status="approved",
                      to_addr=email_to, to_name=lead.top_contact_name or lead.institution_name,
                      subject=_re(reply.subject or lead.message_subject or lead.institution_name),
                      body=ans["answer"], language=None, meta={"reply_id": reply.id, "auto": True,
                                                                "in_reply_to": reply.external_id},
                      agent="nusrat", approved_at=now)
        db.add(msg)
        await db.flush()
        reply.answer_message_id, reply.status = msg.id, "handled"
        reply.handled_at = now
    if human_now:
        data = {"lead": lead.institution_name, "category": cat, "summary": reply.summary or ""}
        link = f"/inbox?reply={reply.id}"
        await notify_admins(db, org.id, "reply.hot", data, link=link)
        if lead.owner_id:
            owner = await db.get(User, lead.owner_id)
            if owner and owner.role != "admin" and owner.status == "active":
                notify_user(db, owner, "reply.hot", data, link=link)


def _re(subject: str | None) -> str:
    s = (subject or "").strip()
    return s if s.lower().startswith("re:") else f"Re: {s}"


async def tell_telegram(db: AsyncSession, client: httpx.AsyncClient, org_id: int, hot: list[tuple[Reply, Lead]]) -> bool:
    token, cfg = await get_key(db, org_id, "telegram")
    chat = str((cfg or {}).get("chat_id") or "").strip()
    if not (token and chat and hot):
        return False
    lines = [f"🔥 {r.category}: {lead.institution_name}" + (f" ({lead.city})" if lead.city else "")
             + f"\n{r.summary or r.text[:200]}" for r, lead in hot]
    return await telegram.send(client, token, chat, "LEAD ENGINE: hot reply\n\n" + "\n\n".join(lines)
                               + "\n\nOpen the Inbox to answer.")


async def wanted_addresses(db: AsyncSession, org_id: int) -> dict[str, int]:
    """Addresses we wrote to -> their lead: only mails from these are read."""
    out: dict[str, int] = {}
    rows = await db.execute(select(Message.to_addr, Message.lead_id).where(
        Message.org_id == org_id, Message.channel == "email", Message.status == "sent").order_by(Message.sent_at))
    for addr, lead_id in rows.all():
        if addr:
            out[addr.lower()] = lead_id
    rows = await db.execute(select(Lead.email, Lead.id).where(Lead.org_id == org_id, Lead.sent_at.is_not(None),
                                                               Lead.email.is_not(None)).order_by(Lead.sent_at))
    for addr, lead_id in rows.all():
        e = outreach.norm_email(addr)
        if e:
            out.setdefault(e, lead_id)
    return out


async def read_mailbox(ctx: RunContext, box: mailbox.MailboxConfig) -> int:
    db = ctx.db
    wanted = await wanted_addresses(db, ctx.org_id)
    if not wanted:
        ctx.log("mailbox: no email has been sent yet, so there is nothing to look for")
        return 0
    seen = set((await db.scalars(select(Reply.external_id).where(
        Reply.org_id == ctx.org_id, Reply.external_id.is_not(None),
        Reply.received_at >= utcnow() - timedelta(days=40)))).all())
    raw_since = (ctx.agent.config or {}).get("mailbox_since")
    since = (utcnow() - timedelta(days=14)).date()
    if raw_since:
        try:
            since = max(since, date.fromisoformat(raw_since))
        except ValueError:
            pass
    try:
        mails = await mailbox.fetch(box, since, set(wanted), seen)
    except Exception as exc:  # IMAP, SSL, DNS: the run goes on with the replies already waiting
        ctx.log(f"mailbox could not be read: {type(exc).__name__}: {str(exc)[:200]}", "error")
        ctx.run.error = f"mailbox: {type(exc).__name__}"
        return 0
    for mail in mails:
        db.add(Reply(org_id=ctx.org_id, lead_id=wanted[mail.from_addr], channel="email", source="mailbox",
                     from_addr=mail.from_addr, from_name=mail.from_name or None, subject=mail.subject or None,
                     text=mail.text, received_at=mail.received_at, external_id=mail.message_id, status="new"))
    ctx.agent.config = {**(ctx.agent.config or {}), "mailbox_since": (utcnow() - timedelta(days=2)).date().isoformat()}
    await ctx.commit()
    ctx.log(f"mailbox: {len(mails)} new repl{'y' if len(mails) == 1 else 'ies'} from leads")
    return len(mails)


def waiting_stmt(org_id: int):
    return select(Reply).where(Reply.org_id == org_id, Reply.status == "new", Reply.lead_id.is_not(None),
                               or_(Reply.attempts.is_(None), Reply.attempts < MAX_ATTEMPTS))


async def run(ctx: RunContext) -> None:
    db, rules = ctx.db, ctx.rules
    batch = int(ctx.cfg("batch_size", 20))
    secret, cfg = await get_key(db, ctx.org_id, "imap")
    box = mailbox.config_of(secret, cfg)
    if box is None:
        # the Gmail mailbox that sends has the replies too, and its app password reads it as well (read-only)
        own = smtp_send.config_of(*(await get_key(db, ctx.org_id, "smtp")))
        if own is not None and own.is_gmail:
            box = mailbox.MailboxConfig("imap.gmail.com", 993, own.username, own.password)
    route = ai.route(rules, "classify_reply")
    ctx.plan(model=route.model, fallback=route.fallback, profile=route.profile, mailbox=bool(box))
    if ctx.dry:
        rows = (await db.execute(waiting_stmt(ctx.org_id).add_columns(Lead.institution_name)
                                 .join(Lead, Lead.id == Reply.lead_id).order_by(Reply.received_at).limit(batch))).all()
        waiting = [r for r, _name in rows]
        ctx.count(items_in=len(waiting))
        tin = sum(ai.estimate_tokens(r.text[:4000]) + 900 for r in waiting)
        est = ai.estimate_cost(route.model, tin, EST_OUTPUT_TOKENS * len(waiting))
        ctx.plan(estimate_usd=round(est, 4), replies=[{"id": r.lead_id, "name": name, "channel": r.channel}
                                                       for r, name in rows])
        ctx.summary(f"Dry run: {len(waiting)} repl{'y' if len(waiting) == 1 else 'ies'} wait to be read"
                    + (f" (estimated AI cost ${est:.4f})" if waiting else "")
                    + ("; would also check the mailbox (read-only)." if box else
                       ". No mailbox is set up: replies come in when someone pastes them."))
        return
    fetched = await read_mailbox(ctx, box) if box else 0
    waiting = list(await db.scalars(waiting_stmt(ctx.org_id).order_by(Reply.received_at).limit(batch)))
    ctx.count(items_in=len(waiting))
    if not waiting:
        ctx.summary("No new replies." + ("" if box else " No mailbox is set up: paste replies in the Inbox."))
        return
    counts: dict[str, int] = {}
    hot: list[tuple[Reply, Lead]] = []
    for reply in waiting:
        try:
            cost = await classify(db, ctx.client, org=ctx.org, rules=rules, reply=reply, run_id=ctx.run.id)
        except ai.AiError as exc:
            ctx.log(f"reply {reply.id}: AI step failed ({exc})", "error")
            await ctx.commit()
            if exc.code in ("budget", "no_key"):
                ctx.run.error = str(exc)
                break
            continue
        ctx.add_cost(cost)
        lead = await db.get(Lead, reply.lead_id)
        counts[reply.category] = counts.get(reply.category, 0) + 1
        if reply.hot:
            hot.append((reply, lead))
        ctx.count(items_out=1)
        ctx.log(f"{lead.institution_name}: {reply.category}" + (" (hot)" if reply.hot else "")
                + (f": {reply.summary}" if reply.summary else ""))
        await ctx.commit()
    if hot:
        try:
            sent = await tell_telegram(db, ctx.client, ctx.org_id, hot)
            ctx.log("Telegram: told the team" if sent else "Telegram is not set up: the alert is in the app only")
        except httpx.HTTPError as exc:
            ctx.log(f"Telegram failed: {type(exc).__name__}", "warning")
    done = ", ".join(f"{n} {c.lower()}" for c, n in sorted(counts.items()))
    ctx.summary((f"Fetched {fetched} from the mailbox. " if fetched else "")
                + f"Read {sum(counts.values())} of {len(waiting)} replies" + (f": {done}" if done else "")
                + (f"; {len(hot)} hot" if hot else "") + f". AI cost ${ctx.run.cost_usd:.4f}.")
