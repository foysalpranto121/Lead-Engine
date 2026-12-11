"""The Calls page: today's call list (Rakib's), writing down how a call went, and adding a lead by hand."""

from datetime import date

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents import rakib
from app.core import ratelimit
from app.core.deps import err, require
from app.db.models import Call, Lead, User
from app.db.session import get_db
from app.services.audit import audit
from app.services.leads import add_event
from app.services.lead_query import visible
from app.services.rules import load_catalog, load_rules

router = APIRouter(tags=["calls"])


def call_out(c: Call, lead: Lead | None) -> dict:
    return {
        "id": c.id, "ref": c.ref, "date": c.date, "lead_id": c.lead_id, "institution": c.institution,
        "contact": c.contact, "role": c.role, "phone": c.phone, "whatsapp_link": c.whatsapp_link, "product": c.product,
        "reason": c.reason, "script": c.script, "outcome": c.outcome, "callback_date": c.callback_date,
        "notes": c.notes, "caller": c.caller, "created_at": c.created_at,
        "lead": {
            "id": lead.id, "name": lead.institution_name, "stage": lead.stage, "intent_label": lead.intent_label,
            "intent_score": lead.intent_score, "call_count": lead.call_count or 0,
            "last_call_outcome": lead.last_call_outcome, "email": lead.email, "whatsapp": lead.whatsapp,
            "call_line": lead.call_line, "city": lead.city,
        } if lead else None,
    }


@router.get("/calls/today")
async def calls_today(day: date | None = None, user: User = Depends(require("calls.log")),
                      db: AsyncSession = Depends(get_db)):
    day = day or rakib.dhaka_today()
    rows = (await db.execute(select(Call, Lead).join(Lead, Lead.id == Call.lead_id)
                             .where(Call.org_id == user.org_id, Call.date == day, *visible(user))
                             .order_by(Call.outcome.is_not(None), Call.id))).all()
    return {"date": day, "calls": [call_out(c, lead) for c, lead in rows], "outcomes": list(rakib.OUTCOMES)}


class OutcomeIn(BaseModel):
    outcome: str = Field(max_length=30)
    callback_date: date | None = None
    notes: str | None = Field(default=None, max_length=1000)


@router.patch("/calls/{call_id}")
async def call_outcome(call_id: int, body: OutcomeIn, request: Request, user: User = Depends(require("calls.log")),
                       db: AsyncSession = Depends(get_db)):
    row = (await db.execute(select(Call, Lead).join(Lead, Lead.id == Call.lead_id)
                            .where(Call.id == call_id, Call.org_id == user.org_id, *visible(user)))).first()
    if row is None:
        raise err(404, "not_found")
    call, lead = row
    if body.outcome not in rakib.OUTCOMES:
        raise err(422, "invalid_value", field="outcome")
    if body.callback_date and body.callback_date < rakib.dhaka_today():
        raise err(422, "invalid_value", field="callback_date")
    await rakib.record_outcome(db, call, lead, outcome=body.outcome, callback_date=body.callback_date,
                               notes=body.notes, user=user)
    audit(db, action="call.outcome", user=user, entity="lead", entity_id=lead.id,
          before={"name": lead.institution_name}, after={"outcome": body.outcome}, ip=ratelimit.client_ip(request))
    await db.commit()
    return call_out(call, lead)


class AddCallIn(BaseModel):
    lead_id: int


@router.post("/calls", status_code=201)
async def add_call(body: AddCallIn, user: User = Depends(require("calls.log")), db: AsyncSession = Depends(get_db)):
    """Puts a lead on today's list by hand."""
    lead = await db.scalar(select(Lead).where(Lead.id == body.lead_id, *visible(user)))
    if lead is None:
        raise err(404, "not_found")
    phone = rakib._phone(lead)
    if not phone:
        raise err(409, "no_phone")
    today = rakib.dhaka_today()
    existing = await db.scalar(select(Call).where(Call.org_id == user.org_id, Call.lead_id == lead.id, Call.date == today))
    if existing is not None:
        return call_out(existing, lead)
    rules = await load_rules(db, user.org_id)
    product = (await load_catalog(db, user.org_id)).by_id(lead.product)
    template = await rakib.call_template(db, user.org_id)
    call = rakib.make_call(user.org_id, lead, phone, f"Added by {user.full_name}", product,
                           rakib.script_for(lead, product, rules, template), today)
    db.add(call)
    add_event(db, lead, "call_listed", user=user, data={"why": "by hand"})
    await db.commit()
    return call_out(call, lead)
