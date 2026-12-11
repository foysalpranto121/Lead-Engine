"""Outreach: the Approvals queue, the Inbox, Sequences, the do-not-contact list, a lead's messages and playbook,
and the public unsubscribe page.

Nothing here contacts a lead on its own: an email leaves only when a person approves it and Imran sends it, or
when a person presses "Send" on an answer. WhatsApp messages are sent by a person through a wa.me link.
"""

import html
import re
from collections import OrderedDict
from datetime import datetime, timedelta
from typing import Literal

import httpx
from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents import arif, imran, nusrat, runner, sadia, tania
from app.core import ratelimit
from app.core.deps import err, get_active_user, has_perm, require
from app.core.timeutil import utcnow
from app.db.models import Lead, LeadGuide, Message, Organization, Reply, Suppression, Template, User
from app.db.session import get_db
from app.services import ai, deliverability, outreach
from app.services.audit import audit
from app.services.leads import add_event
from app.services.lead_query import visible
from app.services.rules import load_catalog, load_rules, set_rule

router = APIRouter(tags=["outreach"])

META_PUBLIC = ("source", "model", "fixes", "problems", "warnings", "feedback", "auto", "cancelled", "edited",
               "personal_line", "cost", "reply_id", "format", "design_model", "design_at", "compliance",
               "compliance_override", "review", "review_round", "previous_review", "verify")


# ---------- shapes ----------

def msg_out(m: Message) -> dict:
    meta = m.meta or {}
    public = {k: meta[k] for k in META_PUBLIC if k in meta}
    if m.channel == "email" and m.status in ("draft", "approved"):
        # how likely it is to reach the inbox: worked out from the words each time, so it follows every edit
        public["deliverability"] = deliverability.score(m.subject, m.body, kind=m.kind)
    return {
        "id": m.id, "lead_id": m.lead_id, "channel": m.channel, "kind": m.kind, "step": m.step, "status": m.status,
        "to": m.to_addr, "to_name": m.to_name, "subject": m.subject, "body": m.body, "language": m.language,
        "template": m.template_ref, "agent": m.agent, "meta": public,
        "created_at": m.created_at, "approved_at": m.approved_at, "due_at": m.due_at, "sent_at": m.sent_at,
        "error": m.error,
    }


def lead_brief(lead: Lead) -> dict:
    return {
        "id": lead.id, "ref": lead.ref, "name": lead.institution_name, "type": lead.institution_type,
        "city": lead.city, "country": lead.country, "stage": lead.stage, "source": lead.source,
        "intent_label": lead.intent_label, "intent_score": lead.intent_score, "need": lead.need_score,
        "urgency": lead.urgency_score, "who": lead.who_score, "contact_name": lead.top_contact_name,
        "contact_role": lead.top_contact_role, "contact_priority": lead.top_contact_priority, "email": lead.email,
        "email_status": lead.email_status, "phone": lead.phone, "whatsapp": lead.whatsapp, "website": lead.website,
        "fb_page_url": lead.fb_page_url, "product": lead.product, "product_reason": lead.product_reason,
        "pain_summary": lead.pain_summary, "ai_reason": lead.ai_reason, "noticed": outreach.observations(lead.notes),
        "call_line": lead.call_line, "student_count": lead.student_count, "owner_id": lead.owner_id,
        "followup_count": lead.followup_count or 0, "sent_at": lead.sent_at, "reply_at": lead.reply_at,
    }


def reply_out(r: Reply, lead: Lead | None) -> dict:
    return {
        "id": r.id, "lead_id": r.lead_id, "lead": lead_brief(lead) if lead else None, "channel": r.channel,
        "source": r.source, "from": r.from_addr, "from_name": r.from_name, "subject": r.subject, "text": r.text,
        "received_at": r.received_at, "status": r.status, "category": r.category, "summary": r.summary,
        "confidence": r.confidence, "answer": r.answer, "hot": r.hot, "timeline_months": r.timeline_months,
        "student_count": r.student_count, "classified_at": r.classified_at, "handled_at": r.handled_at,
        "error": r.error, "attempts": r.attempts, "answer_message_id": r.answer_message_id,
    }


def guide_out(g: LeadGuide | None) -> dict | None:
    if g is None or not g.model:
        return None
    return {"content": g.content or {}, "language": g.language, "model": g.model, "updated_at": g.updated_at}


async def _lead(db: AsyncSession, user: User, lead_id: int) -> Lead:
    lead = await db.scalar(select(Lead).where(Lead.id == lead_id, *visible(user)))
    if lead is None:
        raise err(404, "not_found")
    return lead


async def _message(db: AsyncSession, user: User, message_id: int) -> tuple[Message, Lead]:
    row = (await db.execute(select(Message, Lead).join(Lead, Lead.id == Message.lead_id)
                            .where(Message.id == message_id, *visible(user)))).first()
    if row is None:
        raise err(404, "not_found")
    return row[0], row[1]


async def _reply(db: AsyncSession, user: User, reply_id: int) -> tuple[Reply, Lead]:
    row = (await db.execute(select(Reply, Lead).join(Lead, Lead.id == Reply.lead_id)
                            .where(Reply.id == reply_id, *visible(user)))).first()
    if row is None:
        raise err(404, "not_found")
    return row[0], row[1]


def _ai_error(exc: ai.AiError):
    if exc.code == "no_key":
        return err(409, "ai_no_key")
    if exc.code == "budget":
        return err(409, "ai_budget")
    return err(502, "ai_failed", detail=str(exc)[:200])


def _client() -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=runner.TRANSPORT)


# ---------- Approvals ----------

class DraftEdit(BaseModel):
    id: int
    subject: str | None = Field(default=None, max_length=300)
    body: str | None = Field(default=None, max_length=20000)


class ApproveIn(BaseModel):
    edits: list[DraftEdit] = []


class SkipIn(BaseModel):
    reason: str | None = Field(default=None, max_length=300)


class RewriteIn(BaseModel):
    feedback: str | None = Field(default=None, max_length=600)


async def _drafts(db: AsyncSession, lead_id: int) -> list[Message]:
    return list(await db.scalars(select(Message).where(Message.lead_id == lead_id, Message.status == "draft")
                                 .order_by(Message.channel, Message.id)))


async def _sender_state(db: AsyncSession, org_id: int, rules) -> dict:
    s = await outreach.sender_of(db, org_id, rules)
    return {"email_set": s.ok, "source": s.source, "name": s.name, "title": s.title, "brevo_ready": s.brevo_ready}


@router.get("/approvals")
async def approvals(limit: int = Query(default=100, ge=1, le=300), user: User = Depends(require("outreach.approve")),
                    db: AsyncSession = Depends(get_db)):
    """Leads with drafts waiting for a person, the best leads first, each with its drafts and playbook."""
    rows = (await db.execute(
        select(Message, Lead).join(Lead, Lead.id == Message.lead_id)
        .where(Message.org_id == user.org_id, Message.status == "draft", *visible(user))
        .order_by(Message.kind.desc(), Lead.intent_score.desc().nulls_last(), Message.created_at, Message.id)
    )).all()
    groups: OrderedDict[int, dict] = OrderedDict()
    for m, lead in rows:
        g = groups.setdefault(lead.id, {"lead": lead_brief(lead), "drafts": [], "kind": m.kind, "step": m.step})
        g["drafts"].append(msg_out(m))
    items = list(groups.values())[:limit]
    guides = {g.lead_id: g for g in await db.scalars(select(LeadGuide).where(
        LeadGuide.lead_id.in_([i["lead"]["id"] for i in items])))} if items else {}
    for i in items:
        i["guide"] = guide_out(guides.get(i["lead"]["id"]))
        i["suppressed"] = None
    rules = await load_rules(db, user.org_id)
    return {"items": items, "total": len(groups), "drafts": len(rows),
            "sender": await _sender_state(db, user.org_id, rules),
            "auto_send": rules.text("auto_send", "no").lower() == "yes"}


@router.post("/approvals/{lead_id}/approve")
async def approve(lead_id: int, body: ApproveIn, request: Request, user: User = Depends(require("outreach.approve")),
                  db: AsyncSession = Depends(get_db)):
    lead = await _lead(db, user, lead_id)
    drafts = await _drafts(db, lead.id)
    if not drafts:
        raise err(409, "nothing_to_approve")
    edits = {e.id: e for e in body.edits}
    now = utcnow()
    edited = []
    for m in drafts:
        e = edits.get(m.id)
        if e is not None:
            if e.subject is not None and m.channel == "email" and e.subject.strip() != (m.subject or ""):
                m.subject = e.subject.strip()
                edited.append(m.id)
            if e.body is not None and e.body.strip() and e.body.strip() != m.body:
                m.body = e.body.strip()
                edited.append(m.id)
                # Tania's design was made from the old words: the new text goes in the simple layout instead
                m.meta = {k: v for k, v in (m.meta or {}).items() if k != "design"}
            if m.id in edited:
                m.meta = {**(m.meta or {}), "edited": user.full_name}
        blocked = await (outreach.suppressed(db, user.org_id, email=m.to_addr) if m.channel == "email"
                         else outreach.suppressed(db, user.org_id, phone=m.to_addr))
        if blocked:
            m.status = "cancelled"
            m.meta = {**(m.meta or {}), "cancelled": "do-not-contact list"}
            continue
        m.status, m.approved_by_id, m.approved_at = "approved", user.id, now
    approved = [m for m in drafts if m.status == "approved"]
    if any(m.channel == "email" for m in approved):
        lead.approved = "yes"
    add_event(db, lead, "approved", user=user, data={
        "channels": sorted({m.channel for m in approved}), "kind": drafts[0].kind, "step": drafts[0].step,
        "edited": bool(edited)})
    audit(db, action="outreach.approve", user=user, entity="lead", entity_id=lead.id,
          before={"name": lead.institution_name}, after={"messages": [m.id for m in approved], "edited": edited},
          ip=ratelimit.client_ip(request))
    await db.commit()
    return {"approved": [msg_out(m) for m in approved]}


@router.post("/approvals/{lead_id}/skip")
async def skip(lead_id: int, body: SkipIn, request: Request, user: User = Depends(require("outreach.approve")),
               db: AsyncSession = Depends(get_db)):
    """A first message: the lead is not contacted (n8n: Skipped, here lost). A follow-up: the follow-ups stop."""
    lead = await _lead(db, user, lead_id)
    drafts = await _drafts(db, lead.id)
    if not drafts:
        raise err(409, "nothing_to_approve")
    for m in drafts:
        m.status = "skipped"
        m.meta = {**(m.meta or {}), "skipped_by": user.full_name, **({"reason": body.reason} if body.reason else {})}
    kind = drafts[0].kind
    if kind == "followup":
        steps = outreach.followup_steps(await load_rules(db, user.org_id))
        lead.followup_count = max(lead.followup_count or 0, len(steps))
        add_event(db, lead, "followups_stopped", user=user, data={"reason": body.reason})
    else:
        lead.approved = "no"
        add_event(db, lead, "skipped", user=user, data={"reason": body.reason})
        if lead.stage in ("qualified", "approval"):
            add_event(db, lead, "stage_changed", user=user, data={"from": lead.stage, "to": "lost"})
            lead.stage = "lost"
    audit(db, action="outreach.skip", user=user, entity="lead", entity_id=lead.id,
          before={"name": lead.institution_name}, after={"kind": kind, "reason": body.reason},
          ip=ratelimit.client_ip(request))
    await db.commit()
    return {"ok": True}


async def _rewrite(db: AsyncSession, user: User, lead: Lead, feedback: str | None, ip: str | None) -> dict:
    drafts = await _drafts(db, lead.id)
    if drafts and drafts[0].kind != "first":
        raise err(409, "not_supported")
    sent_first = await db.scalar(select(func.count()).select_from(Message).where(
        Message.lead_id == lead.id, Message.kind == "first", Message.status == "sent")) or 0
    if sent_first:
        raise err(409, "already_sent")
    ratelimit.check(f"rewrite:{user.id}", 20, 300)
    rules = await load_rules(db, user.org_id)
    async with _client() as client:
        try:
            written = await sadia.rewrite(db, client, org_id=user.org_id, rules=rules, lead=lead, feedback=feedback,
                                          user=user)
        except ai.AiError as exc:
            await db.commit()  # the AI call is logged and counted, also when it failed
            raise _ai_error(exc) from exc
    audit(db, action="outreach.rewrite", user=user, entity="lead", entity_id=lead.id,
          before={"name": lead.institution_name}, after={"feedback": (feedback or "")[:200]}, ip=ip)
    await db.commit()
    return {"drafts": [msg_out(m) for m in written.drafts], "problems": written.problems,
            "cost": round(written.cost, 6), "stage": lead.stage}


@router.post("/approvals/{lead_id}/regenerate")
async def regenerate(lead_id: int, body: RewriteIn, request: Request,
                     user: User = Depends(require("outreach.approve")), db: AsyncSession = Depends(get_db)):
    """Sadia writes the first message again, with the person's feedback (one AI call, a fraction of a cent)."""
    lead = await _lead(db, user, lead_id)
    return await _rewrite(db, user, lead, body.feedback, ratelimit.client_ip(request))


@router.post("/leads/{lead_id}/write")
async def write_now(lead_id: int, body: RewriteIn, request: Request, user: User = Depends(require("outreach.approve")),
                    db: AsyncSession = Depends(get_db)):
    """Sadia writes this lead's first message now, also outside her schedule (one AI call)."""
    lead = await _lead(db, user, lead_id)
    if lead.stage not in ("qualified", "approval", "needs_check", "nurture"):
        raise err(409, "wrong_stage")
    return await _rewrite(db, user, lead, body.feedback, ratelimit.client_ip(request))


# ---------- single messages ----------

class MessageEdit(BaseModel):
    subject: str | None = Field(default=None, max_length=300)
    body: str | None = Field(default=None, max_length=20000)
    format: Literal["plain", "html"] | None = None  # an email goes as plain text or as Tania's designed HTML
    compliance_override: bool | None = None  # a person checked an email Laila held, and lets it go


@router.patch("/messages/{message_id}")
async def edit_message(message_id: int, body: MessageEdit, user: User = Depends(require("outreach.approve")),
                       db: AsyncSession = Depends(get_db)):
    m, _lead_row = await _message(db, user, message_id)
    if m.status not in ("draft", "approved", "held"):
        raise err(409, "not_editable")
    if body.subject is not None and m.channel == "email":
        m.subject = body.subject.strip()
    meta = dict(m.meta or {})
    if body.body is not None and body.body.strip():
        if body.body.strip() != m.body:
            meta.pop("design", None)  # the design was made from the old words
        m.body = body.body.strip()
        meta["edited"] = user.full_name
    if body.subject is not None:
        meta["edited"] = user.full_name
    if body.format is not None and m.channel == "email":
        meta["format"] = body.format
    if body.compliance_override is not None:
        meta["compliance_override"] = body.compliance_override
        if body.compliance_override:
            meta["compliance_override_by"] = user.full_name
    m.meta = meta
    await db.commit()
    return msg_out(m)


@router.get("/messages/{message_id}/html")
async def message_html(message_id: int, user: User = Depends(require("outreach.approve")),
                       db: AsyncSession = Depends(get_db)):
    """The designed version of an email, as it would go out (shown in a sandboxed frame)."""
    m, lead = await _message(db, user, message_id)
    if m.channel != "email":
        raise err(409, "not_email")
    lang = m.language or "en"
    unsub = outreach.unsubscribe_url(user.org_id, m.to_addr or "") if m.to_addr else None
    org = await db.get(Organization, user.org_id)
    wa = outreach.company_whatsapp(org.whatsapp_number if org else None)
    page = await outreach.designed_html(db, user.org_id, m, unsub=unsub, wa=wa, lang=lang)
    return {"html": page, "designed": bool((m.meta or {}).get("design"))}


@router.post("/messages/{message_id}/design")
async def design_now(message_id: int, user: User = Depends(require("outreach.approve")),
                     db: AsyncSession = Depends(get_db)):
    """Tania designs this email now (one AI call) and marks it to go as HTML."""
    m, lead = await _message(db, user, message_id)
    if m.channel != "email" or m.status not in ("draft", "approved"):
        raise err(409, "not_editable")
    ratelimit.check(f"design:{user.id}", 30, 300)
    org = await db.get(Organization, user.org_id)
    rules = await load_rules(db, user.org_id)
    async with _client() as client:
        try:
            await tania.design_message(db, client, org=org, rules=rules, msg=m, lead=lead)
        except ai.AiError as exc:
            await db.commit()
            raise _ai_error(exc) from exc
    m.meta = {**(m.meta or {}), "format": "html"}
    await db.commit()
    return msg_out(m)


@router.post("/messages/{message_id}/sent")
async def mark_whatsapp_sent(message_id: int, request: Request, user: User = Depends(get_active_user),
                             db: AsyncSession = Depends(get_db)):
    """A person sent this WhatsApp message from their phone (wa.me link): it is recorded as sent."""
    if not (has_perm(user, "outreach.approve") or has_perm(user, "inbox.reply")):
        raise err(403, "forbidden")
    m, lead = await _message(db, user, message_id)
    if m.channel != "whatsapp" or m.status not in ("draft", "approved", "held"):
        raise err(409, "not_sendable")
    if m.status != "approved":
        # a cold lead's text (or one nobody approved) needs someone who approves outreach
        if not has_perm(user, "outreach.approve") and not (outreach.whatsapp_reason(lead) and m.status == "held"):
            raise err(403, "forbidden")
        m.approved_by_id, m.approved_at = user.id, utcnow()
    outreach.mark_sent(db, m, lead, provider_id=None, user=user)
    audit(db, action="outreach.whatsapp_sent", user=user, entity="lead", entity_id=lead.id,
          before={"name": lead.institution_name}, after={"message": m.id}, ip=ratelimit.client_ip(request))
    await db.commit()
    return msg_out(m)


@router.post("/messages/{message_id}/cancel")
async def cancel_message(message_id: int, user: User = Depends(require("outreach.approve")),
                         db: AsyncSession = Depends(get_db)):
    m, lead = await _message(db, user, message_id)
    if m.status not in ("draft", "approved", "held"):
        raise err(409, "not_editable")
    m.status = "cancelled"
    m.meta = {**(m.meta or {}), "cancelled": f"by {user.full_name}"}
    add_event(db, lead, "message_cancelled", user=user, data={"channel": m.channel, "kind": m.kind})
    await db.commit()
    return msg_out(m)


# ---------- WhatsApp work list (sent by a person from the company's phone) ----------

def _wa_user(user: User) -> None:
    if not (has_perm(user, "outreach.approve") or has_perm(user, "inbox.reply")):
        raise err(403, "forbidden")


@router.get("/whatsapp")
async def whatsapp_list(user: User = Depends(get_active_user), db: AsyncSession = Depends(get_db)):
    """WhatsApp texts waiting to be sent by hand: ready ones (the lead showed interest, asked for it on a call or
    wrote to us first), cold ones (kept back: a cold lead gets an email or a call first), and replies that came by
    WhatsApp and still need an answer."""
    _wa_user(user)
    rows = (await db.execute(
        select(Message, Lead).join(Lead, Lead.id == Message.lead_id)
        .where(Message.org_id == user.org_id, Message.channel == "whatsapp",
               Message.status.in_(("held", "draft", "approved")), *visible(user))
        .order_by(Lead.intent_score.desc().nulls_last(), Message.created_at, Message.id))).all()
    ready, cold = [], []
    for m, lead in rows:
        reason = outreach.whatsapp_reason(lead)
        item = {"message": msg_out(m), "lead": lead_brief(lead), "reason": reason}
        (ready if reason or m.status == "approved" else cold).append(item)
    replies = (await db.execute(
        select(Reply, Lead).join(Lead, Lead.id == Reply.lead_id)
        .where(Reply.org_id == user.org_id, Reply.channel == "whatsapp", Reply.status.in_(("new", "read")),
               *visible(user)).order_by(Reply.hot.desc(), Reply.received_at.desc()))).all()
    return {"ready": ready, "cold": cold, "replies": [reply_out(r, lead) for r, lead in replies],
            "need_text": await _need_text(db, user, {m.lead_id for m, _lead in rows}),
            "can_send_cold": has_perm(user, "outreach.approve")}


async def _need_text(db: AsyncSession, user: User, has_open: set[int]) -> list[dict]:
    """Leads that asked for WhatsApp (call, reply, form) but have no text waiting: a short one is suggested."""
    recent = utcnow() - timedelta(days=3)
    sent_lately = set((await db.scalars(select(Message.lead_id).where(
        Message.org_id == user.org_id, Message.channel == "whatsapp", Message.status == "sent",
        Message.sent_at >= recent))).all())
    leads = await db.scalars(select(Lead).where(
        *visible(user), Lead.stage.in_(("qualified", "approval", "contacted", "replied", "meeting")),
        func.coalesce(Lead.whatsapp, Lead.phone, "") != "").order_by(Lead.intent_score.desc().nulls_last()).limit(200))
    rules = await load_rules(db, user.org_id)
    catalog = await load_catalog(db, user.org_id)
    sender = await outreach.sender_of(db, user.org_id, rules)
    out = []
    for lead in leads:
        reason = outreach.whatsapp_reason(lead)
        number = outreach.wa_number(lead.whatsapp) or outreach.wa_number(lead.phone)
        if not reason or not number or lead.id in has_open or lead.id in sent_lately:
            continue
        if await outreach.suppressed(db, user.org_id, phone=number):
            continue
        lang = outreach.lead_language(lead.country, rules)
        out.append({"lead": lead_brief(lead), "reason": reason, "to": number,
                    "text": outreach.whatsapp_text(lead, catalog.by_id(lead.product), rules, sender.name, lang)})
    return out[:50]


class WaSentIn(BaseModel):
    text: str = Field(min_length=1, max_length=4000)


@router.post("/leads/{lead_id}/whatsapp", status_code=201)
async def whatsapp_sent_now(lead_id: int, body: WaSentIn, request: Request, user: User = Depends(get_active_user),
                            db: AsyncSession = Depends(get_db)):
    """A person sent this WhatsApp text from the company phone (a lead that asked for it): it is recorded."""
    _wa_user(user)
    lead = await _lead(db, user, lead_id)
    reason = outreach.whatsapp_reason(lead)
    if not reason and not has_perm(user, "outreach.approve"):
        raise err(403, "forbidden")
    number = outreach.wa_number(lead.whatsapp) or outreach.wa_number(lead.phone)
    if not number:
        raise err(409, "no_whatsapp")
    if await outreach.suppressed(db, user.org_id, phone=number):
        raise err(409, "suppressed")
    now = utcnow()
    msg = Message(org_id=user.org_id, lead_id=lead.id, channel="whatsapp",
                  kind="answer" if reason == "replied" else "followup", step=0, status="approved", to_addr=number,
                  to_name=lead.top_contact_name or lead.institution_name, body=body.text.strip(),
                  meta={"reason": reason}, created_by_id=user.id, approved_by_id=user.id, approved_at=now)
    db.add(msg)
    await db.flush()
    outreach.mark_sent(db, msg, lead, provider_id=None, user=user)
    audit(db, action="outreach.whatsapp_sent", user=user, entity="lead", entity_id=lead.id,
          before={"name": lead.institution_name}, after={"message": msg.id}, ip=ratelimit.client_ip(request))
    await db.commit()
    return msg_out(msg)


@router.post("/messages/{message_id}/opened", status_code=204)
async def whatsapp_opened(message_id: int, user: User = Depends(get_active_user), db: AsyncSession = Depends(get_db)):
    """The person opened WhatsApp with this text (timeline: "WhatsApp opened")."""
    _wa_user(user)
    m, lead = await _message(db, user, message_id)
    add_event(db, lead, "wa_opened", user=user, data={"message": m.id})
    await db.commit()


@router.post("/messages/{message_id}/not-sent", status_code=204)
async def whatsapp_not_sent(message_id: int, user: User = Depends(get_active_user), db: AsyncSession = Depends(get_db)):
    """Opened, but not sent: it stays on the list."""
    _wa_user(user)
    m, lead = await _message(db, user, message_id)
    add_event(db, lead, "wa_not_sent", user=user, data={"message": m.id})
    await db.commit()


# ---------- a lead's outreach ----------

@router.get("/leads/{lead_id}/outreach")
async def lead_outreach(lead_id: int, user: User = Depends(require("leads.read.own")),
                        db: AsyncSession = Depends(get_db)):
    lead = await _lead(db, user, lead_id)
    msgs = await db.scalars(select(Message).where(Message.lead_id == lead.id).order_by(Message.created_at, Message.id))
    replies = await db.scalars(select(Reply).where(Reply.lead_id == lead.id).order_by(Reply.received_at, Reply.id))
    guide = await db.scalar(select(LeadGuide).where(LeadGuide.lead_id == lead.id))
    reason = await outreach.suppressed(db, user.org_id, email=lead.email) or await outreach.suppressed(
        db, user.org_id, phone=lead.whatsapp or lead.phone)
    return {"messages": [msg_out(m) for m in msgs], "replies": [reply_out(r, None) for r in replies],
            "guide": guide_out(guide), "guide_error": guide.error if guide and not guide.model else None,
            "suppressed": reason, "can_write": has_perm(user, "outreach.approve")}


@router.post("/leads/{lead_id}/guide")
async def make_guide(lead_id: int, user: User = Depends(require("leads.edit")), db: AsyncSession = Depends(get_db)):
    """Arif writes (or rewrites) the lead's playbook now (one AI call)."""
    lead = await _lead(db, user, lead_id)
    ratelimit.check(f"guide:{user.id}", 20, 300)
    org = await db.get(Organization, user.org_id)
    rules = await load_rules(db, user.org_id)
    async with _client() as client:
        try:
            guide, _cost = await arif.write_guide(db, client, org=org, rules=rules, lead=lead, user=user)
        except ai.AiError as exc:
            await db.commit()
            raise _ai_error(exc) from exc
    await db.commit()
    return guide_out(guide)


# ---------- Inbox ----------

class PasteIn(BaseModel):
    lead_id: int
    channel: Literal["whatsapp", "email", "call", "other"] = "whatsapp"
    text: str = Field(min_length=1, max_length=8000)
    received_at: datetime | None = None
    read_now: bool = True


class ReplyPatch(BaseModel):
    category: Literal["Interested", "Question", "Not now", "Not interested", "Unsubscribe"] | None = None
    answer: str | None = Field(default=None, max_length=4000)


class HandledIn(BaseModel):
    handled: bool = True


class AnswerIn(BaseModel):
    channel: Literal["email", "whatsapp"]
    text: str = Field(min_length=1, max_length=8000)
    subject: str | None = Field(default=None, max_length=300)


INBOX_VIEWS = {
    "open": Reply.status.in_(("new", "read")),
    "hot": (Reply.hot.is_(True)) & Reply.status.in_(("new", "read")),
    "handled": Reply.status.in_(("handled", "ignored")),
}


@router.get("/inbox")
async def inbox(view: Literal["open", "hot", "handled", "all"] = "open", q: str | None = Query(default=None, max_length=100),
                limit: int = Query(default=100, ge=1, le=300), user: User = Depends(require("inbox.reply")),
                db: AsyncSession = Depends(get_db)):
    stmt = select(Reply, Lead).join(Lead, Lead.id == Reply.lead_id).where(Reply.org_id == user.org_id, *visible(user))
    if view in INBOX_VIEWS:
        stmt = stmt.where(INBOX_VIEWS[view])
    if q:
        like = f"%{q.strip().lower()}%"
        stmt = stmt.where(or_(func.lower(Lead.institution_name).like(like), func.lower(Reply.text).like(like),
                              func.lower(func.coalesce(Reply.from_addr, "")).like(like)))
    rows = (await db.execute(stmt.order_by(Reply.hot.desc(), Reply.received_at.desc(), Reply.id.desc())
                             .limit(limit))).all()
    return [reply_out(r, lead) for r, lead in rows]


@router.get("/inbox/counts")
async def inbox_counts(user: User = Depends(get_active_user), db: AsyncSession = Depends(get_db)):
    """For the menu badges: open and hot replies, drafts waiting for approval."""
    out = {"open": 0, "hot": 0, "approvals": 0}
    if has_perm(user, "inbox.reply"):
        base = select(func.count()).select_from(Reply).join(Lead, Lead.id == Reply.lead_id).where(
            Reply.org_id == user.org_id, *visible(user))
        out["open"] = await db.scalar(base.where(INBOX_VIEWS["open"])) or 0
        out["hot"] = await db.scalar(base.where(INBOX_VIEWS["hot"])) or 0
    if has_perm(user, "outreach.approve"):
        out["approvals"] = await db.scalar(
            select(func.count(func.distinct(Message.lead_id))).join(Lead, Lead.id == Message.lead_id)
            .where(Message.org_id == user.org_id, Message.status == "draft", *visible(user))) or 0
    return out


async def _classify_now(db: AsyncSession, user: User, reply: Reply) -> str | None:
    """Nusrat reads the reply now. Returns an error code when the AI could not (the reply stays waiting)."""
    org = await db.get(Organization, user.org_id)
    rules = await load_rules(db, user.org_id)
    async with _client() as client:
        try:
            await nusrat.classify(db, client, org=org, rules=rules, reply=reply, user=user)
        except ai.AiError as exc:
            return {"no_key": "ai_no_key", "budget": "ai_budget"}.get(exc.code, "ai_failed")
    return None


@router.post("/replies", status_code=201)
async def paste_reply(body: PasteIn, request: Request, user: User = Depends(require("inbox.reply")),
                      db: AsyncSession = Depends(get_db)):
    """A reply that came by WhatsApp, phone or another mailbox, pasted by a person."""
    lead = await _lead(db, user, body.lead_id)
    ratelimit.check(f"paste:{user.id}", 30, 300)
    when = body.received_at or utcnow()
    if when.tzinfo is None:
        raise err(422, "naive_datetime")
    reply = Reply(org_id=user.org_id, lead_id=lead.id, channel=body.channel, source="paste",
                  from_addr=(lead.whatsapp or lead.phone) if body.channel != "email" else lead.email,
                  text=body.text.strip(), received_at=min(when, utcnow()), status="new", created_by_id=user.id)
    db.add(reply)
    await db.flush()
    add_event(db, lead, "reply_pasted", user=user, data={"channel": body.channel})
    problem = await _classify_now(db, user, reply) if body.read_now else None
    await db.commit()
    out = reply_out(reply, lead)
    out["ai_error"] = problem
    return out


@router.post("/replies/{reply_id}/read")
async def read_reply(reply_id: int, user: User = Depends(require("inbox.reply")), db: AsyncSession = Depends(get_db)):
    reply, lead = await _reply(db, user, reply_id)
    ratelimit.check(f"read:{user.id}", 30, 300)
    problem = await _classify_now(db, user, reply)
    await db.commit()
    if problem:
        raise err(409 if problem != "ai_failed" else 502, problem)
    return reply_out(reply, lead)


@router.patch("/replies/{reply_id}")
async def edit_reply(reply_id: int, body: ReplyPatch, user: User = Depends(require("inbox.reply")),
                     db: AsyncSession = Depends(get_db)):
    """A person corrects Nusrat: another category (the lead follows, no AI) or a better answer."""
    reply, lead = await _reply(db, user, reply_id)
    if body.answer is not None:
        reply.answer = body.answer.strip() or None
    if body.category and body.category != reply.category:
        org = await db.get(Organization, user.org_id)
        rules = await load_rules(db, user.org_id)
        ans = {"category": body.category, "summary": reply.summary or "", "answer": reply.answer or "",
               "confidence": reply.confidence, "timeline_months": reply.timeline_months,
               "student_count": reply.student_count}
        await nusrat.apply(db, org=org, rules=rules, reply=reply, lead=lead, ans=ans, model=reply.model, user=user)
    await db.commit()
    return reply_out(reply, lead)


@router.post("/replies/{reply_id}/handled")
async def handled(reply_id: int, body: HandledIn, user: User = Depends(require("inbox.reply")),
                  db: AsyncSession = Depends(get_db)):
    reply, lead = await _reply(db, user, reply_id)
    if body.handled:
        reply.status, reply.handled_by_id, reply.handled_at = "handled", user.id, utcnow()
    else:
        reply.status = "read" if reply.classified_at else "new"
        reply.handled_by_id = reply.handled_at = None
    await db.commit()
    return reply_out(reply, lead)


@router.post("/replies/{reply_id}/answer")
async def answer(reply_id: int, body: AnswerIn, request: Request, user: User = Depends(require("inbox.reply")),
                 db: AsyncSession = Depends(get_db)):
    """Email: sent now through Brevo (the company's sender). WhatsApp: recorded after the person sent it."""
    reply, lead = await _reply(db, user, reply_id)
    now = utcnow()
    text = body.text.strip()
    if body.channel == "email":
        to = outreach.norm_email(lead.email if reply.channel != "email" else (reply.from_addr or lead.email))
        if not to:
            raise err(409, "no_email")
        if await outreach.suppressed(db, user.org_id, email=to):
            raise err(409, "suppressed")
        ratelimit.check(f"answer:{user.id}", 20, 300)
        rules = await load_rules(db, user.org_id)
        try:
            box = await outreach.outbox(db, user.org_id, rules)
        except outreach.SendError as exc:
            raise err(409, exc.code) from exc
        msg = Message(org_id=user.org_id, lead_id=lead.id, channel="email", kind="answer", status="approved",
                      to_addr=to, to_name=lead.top_contact_name or lead.institution_name,
                      subject=body.subject or nusrat._re(reply.subject or lead.message_subject or lead.institution_name),
                      body=text, meta={"reply_id": reply.id, "in_reply_to": reply.external_id},
                      created_by_id=user.id, approved_by_id=user.id, approved_at=now)
        db.add(msg)
        await db.flush()
        async with _client() as client:
            try:
                provider_id = await outreach.send_email(db, client, box, user.org_id, msg, lead)
            except outreach.SendError as exc:
                msg.status, msg.error = "failed", str(exc)[:500]
                await db.commit()
                raise err(502 if exc.fatal else 409, "send_failed", detail=str(exc)[:200]) from exc
        msg.status, msg.sent_at, msg.provider_id = "sent", now, provider_id
        add_event(db, lead, "sent", user=user, data={"channel": "email", "kind": "answer", "subject": msg.subject})
    else:
        to = outreach.wa_number(lead.whatsapp or lead.phone)
        if not to:
            raise err(409, "no_whatsapp")
        msg = Message(org_id=user.org_id, lead_id=lead.id, channel="whatsapp", kind="answer", status="sent",
                      to_addr=to, to_name=lead.top_contact_name or lead.institution_name, body=text,
                      meta={"reply_id": reply.id}, created_by_id=user.id, approved_by_id=user.id, approved_at=now,
                      sent_at=now)
        db.add(msg)
        await db.flush()
        add_event(db, lead, "sent", user=user, data={"channel": "whatsapp", "kind": "answer"})
    reply.answer_message_id, reply.status, reply.handled_by_id, reply.handled_at = msg.id, "handled", user.id, now
    audit(db, action="inbox.answer", user=user, entity="lead", entity_id=lead.id,
          before={"name": lead.institution_name}, after={"channel": body.channel, "message": msg.id},
          ip=ratelimit.client_ip(request))
    await db.commit()
    return {"reply": reply_out(reply, lead), "message": msg_out(msg)}


# ---------- Sequences ----------

YES_NO = ("yes", "no")
SEQ_KEYS: dict[str, object] = {
    "followup_days": re.compile(r"^\s*\d{1,3}(\s*,\s*\d{1,3}){0,4}\s*$"),
    "max_followups": (0, 5),
    "followup_auto": YES_NO,
    "daily_email_cap": (1, 500),
    "send_hours": re.compile(r"^\s*\d{1,2}\s*-\s*\d{1,2}\s*$"),
    "send_days": re.compile(r"^\s*(sat|sun|mon|tue|wed|thu|fri)(\s*,\s*(sat|sun|mon|tue|wed|thu|fri)){0,6}\s*$", re.I),
    "auto_send": YES_NO,
    "auto_reply": YES_NO,
    "auto_reply_min_confidence": (0.5, 1.0),
    "call_after_days": (0, 30),
    "language_bd": ("en", "bn"),
    "guide_language": ("bn", "en"),
    "default_salutation": 60,
    "sender_name": 80,
    "sender_title": 80,
    "booking_link": re.compile(r"^(https?://\S{3,300})?$"),
    "campaign_note": 300,
    # quality: Rumi's review, Kabir's address check, the sender's warm-up
    "review_min": (0, 100),
    "review_autofix": YES_NO,
    "review_rewrites": (0, 3),
    "verify_emails": YES_NO,
    "warmup": YES_NO,
    "warmup_start": (1, 500),
    "warmup_step": (0, 100),
}
SEQ_DEFAULTS = {
    "followup_days": "5,10", "max_followups": "2", "followup_auto": "no", "daily_email_cap": "50",
    "send_hours": "9-18", "send_days": "sat,sun,mon,tue,wed,thu", "auto_send": "no", "auto_reply": "no",
    "auto_reply_min_confidence": "0.8", "call_after_days": "2", "language_bd": "en", "guide_language": "",
    "default_salutation": "Principal", "sender_name": "", "sender_title": "", "booking_link": "", "campaign_note": "",
    "review_min": "70", "review_autofix": "yes", "review_rewrites": "1", "verify_emails": "yes", "warmup": "yes",
    "warmup_start": "10", "warmup_step": "5",
}


def _check_value(key: str, value: str) -> str:
    rule = SEQ_KEYS[key]
    v = value.strip()
    if isinstance(rule, re.Pattern):
        if not rule.match(v):
            raise err(422, "invalid_value", field=key)
        if key == "send_hours":
            a, b = (int(x) for x in v.split("-"))
            if not (0 <= a < b <= 24):
                raise err(422, "invalid_value", field=key)
        if key == "followup_days" and v:
            days = [int(x) for x in v.split(",")]
            if days != sorted(set(days)) or days[0] < 1:
                raise err(422, "invalid_value", field=key)
        return re.sub(r"\s+", "", v).lower() if key in ("send_days", "followup_days", "send_hours") else v
    if isinstance(rule, tuple) and isinstance(rule[0], str):
        if v.lower() not in rule:
            raise err(422, "invalid_value", field=key)
        return v.lower()
    if isinstance(rule, tuple):
        try:
            n = float(v)
        except ValueError as exc:
            raise err(422, "invalid_value", field=key) from exc
        if not rule[0] <= n <= rule[1]:
            raise err(422, "invalid_value", field=key)
        return str(int(n)) if float(rule[0]).is_integer() and isinstance(rule[0], int) else str(n)
    if len(v) > int(rule):
        raise err(422, "invalid_value", field=key)
    return v


def template_out(t: Template | None) -> dict | None:
    if t is None:
        return None
    return {"id": t.id, "ref": t.ref, "channel": t.channel, "language": t.language, "subject": t.subject,
            "body": t.body, "is_html": t.is_html, "format": t.format or "plain", "active": t.active, "version": t.version,
            "updated_at": t.updated_at}


async def _step_stats(db: AsyncSession, org_id: int) -> dict[int, dict]:
    """Per step: emails sent, and replies that came after that step (the last email before the reply)."""
    sent = (await db.execute(select(Message.lead_id, Message.step, Message.kind, Message.sent_at).where(
        Message.org_id == org_id, Message.channel == "email", Message.status == "sent",
        Message.kind.in_(("first", "followup"))).order_by(Message.sent_at))).all()
    stats: dict[int, dict] = {}
    by_lead: dict[int, list] = {}
    for lead_id, step, kind, at in sent:
        s = step if kind == "followup" else 0
        stats.setdefault(s, {"sent": 0, "replied": 0})["sent"] += 1
        by_lead.setdefault(lead_id, []).append((at, s))
    replies = (await db.execute(select(Reply.lead_id, func.min(Reply.received_at)).where(
        Reply.org_id == org_id, Reply.lead_id.in_(list(by_lead) or [0])).group_by(Reply.lead_id))).all()
    for lead_id, first_reply in replies:
        before = [s for at, s in by_lead.get(lead_id, []) if at and first_reply and at <= first_reply]
        if before:
            stats.setdefault(before[-1], {"sent": 0, "replied": 0})["replied"] += 1
    return stats


@router.get("/sequences")
async def sequences(user: User = Depends(require("outreach.approve")), db: AsyncSession = Depends(get_db)):
    rules = await load_rules(db, user.org_id)
    templates = list(await db.scalars(select(Template).where(Template.org_id == user.org_id).order_by(Template.id)))
    active = [t for t in templates if t.active]
    steps = outreach.followup_steps(rules)
    lang = outreach.lead_language("BD", rules)
    stats = await _step_stats(db, user.org_id)
    start, end, days = outreach.send_window(rules)
    org = await db.get(Organization, user.org_id)
    return {
        "settings": {k: rules.text(k, SEQ_DEFAULTS[k] or (org.default_language if k == "guide_language" else ""))
                     for k in SEQ_KEYS},
        "steps": [{"step": 0, "day": 0, "channel": "email", "template": template_out(outreach.first_template(active, lang)),
                   **stats.get(0, {"sent": 0, "replied": 0})}]
        + [{"step": i, "day": d, "channel": "email", "template": template_out(outreach.followup_template(active, i)),
            **stats.get(i, {"sent": 0, "replied": 0})} for i, d in enumerate(steps, start=1)],
        "sender": await _sender_state(db, user.org_id, rules),
        "window": {"hours": f"{start}-{end}", "days": sorted(days), "open_now": outreach.in_send_window(rules)},
        "today": {"sent": await outreach.sent_today(db, user.org_id), "cap": rules.int("daily_email_cap", 50)},
        "waiting": {"approved": len(await imran.waiting(db, user.org_id)),
                    "due": len(await imran.due_followups(db, user.org_id, rules))},
        "templates": [template_out(t) for t in templates],
        "unsubscribe_link": outreach.public_base() is not None,
        "can_edit": has_perm(user, "agents.configure"),
    }


class SequencesIn(BaseModel):
    settings: dict[str, str]


@router.put("/sequences")
async def update_sequences(body: SequencesIn, request: Request, user: User = Depends(require("agents.configure")),
                           db: AsyncSession = Depends(get_db)):
    rules = await load_rules(db, user.org_id)
    before, after = {}, {}
    for key, raw in body.settings.items():
        if key not in SEQ_KEYS:
            raise err(422, "unknown_setting", field=key)
        value = _check_value(key, str(raw))
        if value != rules.text(key):
            before[key], after[key] = rules.text(key), value
            await set_rule(db, user.org_id, key, value)
    if after:
        audit(db, action="sequence.update", user=user, entity="settings", entity_id="outreach", before=before,
              after=after, ip=ratelimit.client_ip(request))
    await db.commit()
    return await sequences(user, db)


class TemplateIn(BaseModel):
    subject: str | None = Field(default=None, max_length=300)
    body: str | None = Field(default=None, min_length=1, max_length=20000)
    active: bool | None = None
    format: Literal["plain", "html"] | None = None


@router.put("/templates/{template_id}")
async def update_template(template_id: int, body: TemplateIn, request: Request,
                          user: User = Depends(require("agents.configure")), db: AsyncSession = Depends(get_db)):
    t = await db.get(Template, template_id)
    if t is None or t.org_id != user.org_id:
        raise err(404, "not_found")
    before, after = {}, {}
    for field in ("subject", "body", "active", "format"):
        value = getattr(body, field)
        if value is None:
            continue
        if isinstance(value, str):
            value = value.strip() or (None if field == "subject" else value)
        if value != getattr(t, field):
            before[field] = (getattr(t, field) or "")[:200] if field != "active" else getattr(t, field)
            after[field] = (value or "")[:200] if field != "active" else value
            setattr(t, field, value)
    if after:
        t.version = (t.version or 1) + 1
        audit(db, action="template.update", user=user, entity="template", entity_id=t.ref,
              before={"name": t.ref, **before}, after=after, ip=ratelimit.client_ip(request))
    await db.commit()
    return template_out(t)


# ---------- do not contact ----------

class SuppressIn(BaseModel):
    kind: Literal["email", "phone", "domain"]
    value: str = Field(min_length=3, max_length=254)
    note: str | None = Field(default=None, max_length=300)


def suppression_out(s: Suppression, lead_name: str | None = None) -> dict:
    return {"id": s.id, "kind": s.kind, "value": s.value, "reason": s.reason, "note": s.note, "lead_id": s.lead_id,
            "lead_name": lead_name, "created_at": s.created_at}


@router.get("/suppressions")
async def suppressions(q: str | None = Query(default=None, max_length=100),
                       user: User = Depends(require("outreach.approve")), db: AsyncSession = Depends(get_db)):
    stmt = select(Suppression, Lead.institution_name).outerjoin(Lead, Lead.id == Suppression.lead_id).where(
        Suppression.org_id == user.org_id)
    if q:
        stmt = stmt.where(Suppression.value.like(f"%{q.strip().lower()}%"))
    rows = (await db.execute(stmt.order_by(Suppression.created_at.desc()).limit(500))).all()
    return [suppression_out(s, name) for s, name in rows]


async def _leads_with(db: AsyncSession, org_id: int, kind: str, value: str) -> list[Lead]:
    if kind == "email":
        cond = func.lower(Lead.email) == value
    elif kind == "domain":
        cond = func.lower(Lead.email).like(f"%@{value}")
    else:
        cond = (Lead.whatsapp == value) | (Lead.phone == value)
    return list(await db.scalars(select(Lead).where(Lead.org_id == org_id, cond)))


async def stop_contact(db: AsyncSession, org_id: int, kind: str, value: str, *, user: User | None, reason: str) -> int:
    """Everything not yet sent to these leads is cancelled; leads still being written to are taken out."""
    n = 0
    for lead in await _leads_with(db, org_id, kind, value):
        n += await outreach.cancel_pending(db, lead.id, kinds=("first", "followup", "answer"),
                                           why="do-not-contact list")
        actor = {"user": user} if user else {"actor": "system"}
        add_event(db, lead, "suppressed", **actor, data={"reason": reason, "kind": kind})
        if lead.stage in ("qualified", "approval", "contacted"):
            add_event(db, lead, "stage_changed", **actor, data={"from": lead.stage, "to": "lost"})
            lead.stage = "lost"
    return n


@router.post("/suppressions", status_code=201)
async def add_suppression(body: SuppressIn, request: Request, user: User = Depends(require("outreach.approve")),
                          db: AsyncSession = Depends(get_db)):
    row = await outreach.suppress(db, user.org_id, body.kind, body.value, reason="manual", user_id=user.id,
                                  note=body.note)
    if row is None:
        raise err(422, "invalid_value", field="value")
    cancelled = await stop_contact(db, user.org_id, row.kind, row.value, user=user, reason="manual")
    audit(db, action="suppression.add", user=user, entity="suppression", entity_id=row.id,
          after={"kind": row.kind, "value": row.value, "cancelled": cancelled}, ip=ratelimit.client_ip(request))
    await db.commit()
    return suppression_out(row)


@router.delete("/suppressions/{suppression_id}", status_code=204)
async def remove_suppression(suppression_id: int, request: Request, user: User = Depends(require("agents.configure")),
                             db: AsyncSession = Depends(get_db)):
    row = await db.get(Suppression, suppression_id)
    if row is None or row.org_id != user.org_id:
        raise err(404, "not_found")
    audit(db, action="suppression.remove", user=user, entity="suppression", entity_id=row.id,
          before={"kind": row.kind, "value": row.value, "reason": row.reason}, ip=ratelimit.client_ip(request))
    await db.delete(row)
    await db.commit()


# ---------- public unsubscribe page (link in every email) ----------

def _page(title: str, body: str) -> HTMLResponse:
    return HTMLResponse(
        f"<!doctype html><html><head><meta charset='utf-8'><meta name='viewport' content='width=device-width'>"
        f"<meta name='robots' content='noindex'><title>{html.escape(title)}</title><style>body{{font-family:Arial,"
        f"sans-serif;max-width:520px;margin:60px auto;padding:0 20px;color:#111}}button{{font-size:16px;padding:10px "
        f"20px;border:0;border-radius:6px;background:#111;color:#fff;cursor:pointer}}.m{{color:#6b7280}}</style>"
        f"</head><body>{body}</body></html>")


@router.get("/u/{token}", include_in_schema=False)
async def unsubscribe_page(token: str, request: Request):
    """Mail scanners open links, so the GET only asks; the button (or a one-click POST) unsubscribes."""
    ratelimit.check(f"unsub:{ratelimit.client_ip(request)}", 30, 300)
    found = outreach.read_unsubscribe_token(token)
    if found is None:
        return _page("Link not valid", "<h2>This link is not valid.</h2>")
    _org, email = found
    return _page("Unsubscribe", f"<h2>Stop emails to {html.escape(email)}?</h2><p class='m'>We will not write to "
                 "this address again.</p><form method='post'><button>Unsubscribe</button></form>")


@router.post("/u/{token}", include_in_schema=False)
async def unsubscribe(token: str, request: Request, db: AsyncSession = Depends(get_db)):
    ratelimit.check(f"unsub:{ratelimit.client_ip(request)}", 30, 300)
    found = outreach.read_unsubscribe_token(token)
    if found is None:
        return _page("Link not valid", "<h2>This link is not valid.</h2>")
    org_id, email = found
    if await db.get(Organization, org_id) is None:
        return _page("Link not valid", "<h2>This link is not valid.</h2>")
    row = await outreach.suppress(db, org_id, "email", email, reason="unsubscribe", note="unsubscribe link")
    if row is not None:
        await stop_contact(db, org_id, "email", row.value, user=None, reason="unsubscribe")
    await db.commit()
    return _page("Unsubscribed", f"<h2>Done.</h2><p class='m'>{html.escape(email)} will not get emails from us "
                 "again.</p>")
