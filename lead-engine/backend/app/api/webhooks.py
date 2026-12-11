"""Calls from outside: the website's forms (the n8n "01b Website Form Inbound")."""

import hmac
import json

from fastapi import APIRouter, Depends, Header, Request
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import ratelimit
from app.core.deps import err
from app.core.security import decrypt_secret
from app.core.timeutil import utcnow
from app.db.models import Integration, Lead, Organization
from app.db.session import get_db
from app.services.crawler import norm_phone
from app.services.leads import add_event, domain_of, new_ref
from app.services.notify import notify_admins

router = APIRouter(prefix="/webhooks", tags=["webhooks"])


class FormIn(BaseModel):
    """The fields of eduvas.com's Readiness Checker / ROI calculator / contact forms."""

    model_config = ConfigDict(extra="ignore", str_strip_whitespace=True)
    institution_name: str = Field(default="", max_length=300)
    name: str = Field(default="", max_length=120)
    role: str = Field(default="", max_length=120)
    email: str = Field(default="", max_length=254)
    phone: str = Field(default="", max_length=40)
    website: str = Field(default="", max_length=300)
    country: str = Field(default="", max_length=60)
    city: str = Field(default="", max_length=120)
    student_count: str = Field(default="", max_length=12)
    message: str = Field(default="", max_length=4000)
    form_type: str = Field(default="", max_length=60)

    @field_validator("*", mode="before")
    @classmethod
    def _text(cls, v):
        return "" if v is None else str(v)


@router.post("/form/{org_slug}", status_code=202)
async def website_form(
    org_slug: str, request: Request,
    x_form_token: str | None = Header(default=None),
    db: AsyncSession = Depends(get_db),
):
    ratelimit.check(f"form:{ratelimit.client_ip(request)}", 30, 3600)
    org = await db.scalar(select(Organization).where(Organization.slug == org_slug, Organization.status == "active"))
    row = org and await db.scalar(select(Integration).where(Integration.org_id == org.id,
                                                            Integration.kind == "website_form"))
    secret = decrypt_secret(row.secret_enc) if row and row.secret_enc else None
    if not secret:
        raise err(404, "not_found")
    given = x_form_token or request.query_params.get("token") or ""
    if not hmac.compare_digest(given.encode(), secret.encode()):
        raise err(401, "token_invalid")
    try:
        if "json" in request.headers.get("content-type", ""):
            raw = await request.json()
        else:
            raw = dict(await request.form())
        f = FormIn.model_validate(raw if isinstance(raw, dict) else {})
    except (ValidationError, ValueError, json.JSONDecodeError) as exc:
        raise err(422, "invalid_form") from exc
    if not (f.institution_name or f.email or f.phone):
        raise err(422, "invalid_form")

    now = utcnow()
    phone = norm_phone(f.phone)
    who = ", ".join(x for x in (f.name, f.role) if x)
    text = (f"Website form ({f.form_type or 'contact'}): {f.message}\n"
            f"Submitted by {who or 'unknown'}; email {f.email or '-'}; phone {f.phone or '-'}; "
            f"students {f.student_count or '-'}.")
    key = (domain_of(f.website) or (f.email or phone or now.isoformat())).lower()
    lead = await db.scalar(select(Lead).where(Lead.org_id == org.id, func.lower(Lead.dedupe_key) == key))
    again = lead is not None
    if lead:  # they wrote before: a stacked signal on the same lead
        lead.signal_count = (lead.signal_count or 1) + 1
        lead.post_text = ((lead.post_text or "") + "\n---\n" + text)[:4000]
    else:
        digits = "".join(ch for ch in f.student_count if ch.isdigit())[:7]
        lead = Lead(
            org_id=org.id, ref="F" + new_ref()[1:], dedupe_key=key, stage="new", source="website_form",
            signal_type="inbound", signal_count=1, post_text=text, post_date=now, author_name=f.name or None,
            author_title=f.role or None, institution_name=f.institution_name or f.name or f.email or phone,
            country=f.country or None, city=f.city or None, website=f.website or None,
            email=f.email.lower() or None, phone=phone or None, student_count=int(digits) if digits else None,
            captured_at=now,
        )
        db.add(lead)
        await db.flush()
    add_event(db, lead, "form", actor="agent", agent="rafi", data={"form": f.form_type or "contact", "again": again})
    await notify_admins(db, org.id, "lead.inbound", {"name": lead.institution_name, "again": again},
                        link=f"/leads?lead={lead.id}")
    await db.commit()
    return {"ok": True}
