"""Leads, their contacts and timeline, and the Pipeline board."""

from typing import Literal

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import ratelimit
from app.core.deps import err, has_perm, require
from app.core.rbac import Status
from app.db.models import Call, Contact, Lead, LeadEvent, User
from app.db.session import get_db
from app.schemas import (
    BulkIn,
    CallOut,
    ContactOut,
    ContactPage,
    ContactRow,
    EventOut,
    LeadCreateIn,
    LeadDetailOut,
    LeadOut,
    LeadPage,
    LeadRow,
    LeadUpdateIn,
    NoteIn,
    PipelineCard,
    PipelineColumn,
)
from app.services import leads as L
from app.services.audit import audit
from app.services.lead_query import LeadFilter, order, scope, visible
from app.services.phone import normalize_phone

router = APIRouter(tags=["leads"])


def lead_filter(
    q: str | None = Query(default=None, max_length=200),
    stage: list[str] = Query(default=[]),
    source: list[str] = Query(default=[]),
    intent: list[str] = Query(default=[]),
    itype: list[str] = Query(default=[], alias="type"),
    owner: str | None = Query(default=None, max_length=20),
    has: list[str] = Query(default=[]),
    product: str | None = Query(default=None, max_length=60),
) -> LeadFilter:
    return LeadFilter(q=q, stages=stage, sources=source, intents=intent, types=itype, owner=owner, has=has,
                      product=product)


async def visible_lead(db: AsyncSession, user: User, lead_id: int) -> Lead:
    """A lead the person may see; anything else looks like it does not exist."""
    lead = await db.scalar(select(Lead).where(Lead.id == lead_id, *visible(user)))
    if lead is None:
        raise err(404, "not_found")
    return lead


async def _check_owner(db: AsyncSession, actor: User, owner_id: int) -> User:
    owner = await db.get(User, owner_id)
    if owner is None or owner.org_id != actor.org_id or owner.status != Status.active:
        raise err(422, "invalid_owner")
    return owner


def _short(v: object) -> object:
    return v[:200] + "…" if isinstance(v, str) and len(v) > 200 else v


@router.get("/leads", response_model=LeadPage)
async def list_leads(
    f: LeadFilter = Depends(lead_filter),
    sort: str = Query(default="captured_at", max_length=30),
    direction: Literal["asc", "desc"] = Query(default="desc", alias="dir"),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=200),
    user: User = Depends(require("leads.read.own")),
    db: AsyncSession = Depends(get_db),
):
    base = f.apply(scope(select(Lead), user), user)
    total = await db.scalar(select(func.count()).select_from(base.order_by(None).subquery())) or 0
    rows = await db.scalars(order(base, sort, direction).offset((page - 1) * page_size).limit(page_size))
    return LeadPage(items=[LeadRow.model_validate(r) for r in rows], total=total, page=page, page_size=page_size)


@router.get("/leads/facets")
async def facets(user: User = Depends(require("leads.read.own")), db: AsyncSession = Depends(get_db)):
    """How many leads per stage, source, intent, type, product and owner: for filters and counts."""
    where = visible(user)

    async def group(col) -> dict:
        rows = (await db.execute(select(col, func.count()).where(*where).group_by(col))).all()
        return {(k if k is not None else ""): n for k, n in rows}

    owner_rows = (
        await db.execute(
            select(Lead.owner_id, User.full_name, func.count())
            .outerjoin(User, User.id == Lead.owner_id)
            .where(*where)
            .group_by(Lead.owner_id, User.full_name)
        )
    ).all()
    return {
        "total": await db.scalar(select(func.count()).select_from(Lead).where(*where)) or 0,
        "stages": await group(Lead.stage),
        "sources": await group(Lead.source),
        "intents": await group(Lead.intent_label),
        "types": await group(Lead.institution_type),
        "products": await group(Lead.product),
        "owners": [{"id": oid, "name": name, "count": n} for oid, name, n in owner_rows],
    }


@router.post("/leads", response_model=LeadOut, status_code=201)
async def create_lead(
    body: LeadCreateIn, request: Request,
    user: User = Depends(require("leads.edit")), db: AsyncSession = Depends(get_db),
):
    dedupe = L.dedupe_key_for(body.website, body.institution_name, body.city)
    if dedupe:
        same = await db.scalar(select(Lead.id).where(Lead.org_id == user.org_id, Lead.dedupe_key == dedupe))
        if same:
            raise err(409, "duplicate_lead", lead_id=same)
    lead = Lead(
        org_id=user.org_id, ref=L.new_ref(), dedupe_key=dedupe, stage="new", source="manual",
        institution_name=body.institution_name, institution_type=body.institution_type, city=body.city,
        website=body.website, email=str(body.email).lower() if body.email else None,
        phone=normalize_phone(body.phone), whatsapp=normalize_phone(body.whatsapp), fb_page_url=body.fb_page_url,
        notes=body.notes, product=body.product, country="BD",
        # Someone who sees only their own leads keeps what they add.
        owner_id=None if has_perm(user, "leads.read.all") else user.id,
    )
    db.add(lead)
    await db.flush()
    L.add_event(db, lead, "created", user=user)
    audit(db, action="lead.create", user=user, entity="lead", entity_id=lead.id,
          after={"name": lead.institution_name}, ip=ratelimit.client_ip(request))
    await db.commit()
    return LeadOut.model_validate(lead)


@router.get("/leads/{lead_id}", response_model=LeadDetailOut)
async def lead_detail(lead_id: int, user: User = Depends(require("leads.read.own")), db: AsyncSession = Depends(get_db)):
    lead = await visible_lead(db, user, lead_id)
    owner = await db.get(User, lead.owner_id) if lead.owner_id else None
    contacts = await db.scalars(select(Contact).where(Contact.lead_id == lead.id).order_by(Contact.priority, Contact.id))
    events = (
        await db.execute(
            select(LeadEvent, User.full_name)
            .outerjoin(User, User.id == LeadEvent.user_id)
            .where(LeadEvent.lead_id == lead.id)
            .order_by(LeadEvent.created_at.desc(), LeadEvent.id.desc())
            .limit(200)
        )
    ).all()
    calls = await db.scalars(select(Call).where(Call.lead_id == lead.id).order_by(Call.date.desc(), Call.id.desc()))
    out_events = []
    for e, name in events:
        ev = EventOut.model_validate(e)
        ev.user_name = name
        out_events.append(ev)
    return LeadDetailOut(
        lead=LeadOut.model_validate(lead),
        owner_name=owner.full_name if owner else None,
        contacts=[ContactOut.model_validate(c) for c in contacts],
        events=out_events,
        calls=[CallOut.model_validate(c) for c in calls],
    )


@router.patch("/leads/{lead_id}", response_model=LeadOut)
async def update_lead(
    lead_id: int, body: LeadUpdateIn, request: Request,
    user: User = Depends(require("leads.edit")), db: AsyncSession = Depends(get_db),
):
    lead = await visible_lead(db, user, lead_id)
    data = body.model_dump(exclude_unset=True)
    data.pop("clear_owner", None)
    before, after = {}, {}

    if "owner_id" in data or body.clear_owner:
        if not has_perm(user, "leads.assign"):
            raise err(403, "forbidden")
        new_owner = None if body.clear_owner else data.get("owner_id")
        owner = await _check_owner(db, user, new_owner) if new_owner is not None else None
        if new_owner != lead.owner_id:
            before["owner_id"], after["owner_id"] = lead.owner_id, new_owner
            L.add_event(db, lead, "assigned", user=user,
                        data={"from": lead.owner_id, "to": new_owner, "to_name": owner.full_name if owner else None})
            lead.owner_id = new_owner
    data.pop("owner_id", None)

    if "stage" in data and data["stage"] and data["stage"] != lead.stage:
        before["stage"], after["stage"] = lead.stage, data["stage"]
        L.add_event(db, lead, "stage_changed", user=user, data={"from": lead.stage, "to": data["stage"]})
        lead.stage = data["stage"]
    data.pop("stage", None)

    for field in ("phone", "whatsapp"):
        if field in data and data[field]:
            data[field] = normalize_phone(data[field])
    if data.get("email"):
        data["email"] = str(data["email"]).lower()
    edited = []
    for field, value in data.items():
        if isinstance(value, str):
            value = value.strip() or None
        if value != getattr(lead, field) and not (field == "institution_name" and not value):
            before[field], after[field] = _short(getattr(lead, field)), _short(value)
            setattr(lead, field, value)
            edited.append(field)
    if edited:
        if {"website", "institution_name", "city"} & set(edited):
            lead.dedupe_key = L.dedupe_key_for(lead.website, lead.institution_name, lead.city)
        L.add_event(db, lead, "edited", user=user, data={"fields": edited})
    if after:
        audit(db, action="lead.update", user=user, entity="lead", entity_id=lead.id,
              before={"name": lead.institution_name, **before}, after=after,
              ip=ratelimit.client_ip(request))
    await db.commit()
    await db.refresh(lead)
    return LeadOut.model_validate(lead)


@router.post("/leads/{lead_id}/notes", response_model=EventOut, status_code=201)
async def add_note(
    lead_id: int, body: NoteIn,
    user: User = Depends(require("leads.edit")), db: AsyncSession = Depends(get_db),
):
    lead = await visible_lead(db, user, lead_id)
    event = L.add_event(db, lead, "note", user=user, data={"text": body.text.strip()})
    await db.commit()
    out = EventOut.model_validate(event)
    out.user_name = user.full_name
    return out


@router.post("/leads/bulk")
async def bulk(
    body: BulkIn, request: Request,
    user: User = Depends(require("leads.edit")), db: AsyncSession = Depends(get_db),
):
    if body.action == "assign" and not has_perm(user, "leads.assign"):
        raise err(403, "forbidden")
    if body.action == "delete" and not has_perm(user, "data.delete"):
        raise err(403, "forbidden")
    if body.action == "stage" and not body.stage:
        raise err(422, "stage_required")
    owner = await _check_owner(db, user, body.owner_id) if body.action == "assign" and body.owner_id else None
    leads = list(await db.scalars(select(Lead).where(Lead.id.in_(body.ids), *visible(user))))
    changed = 0
    for lead in leads:
        if body.action == "stage" and lead.stage != body.stage:
            L.add_event(db, lead, "stage_changed", user=user, data={"from": lead.stage, "to": body.stage, "bulk": True})
            lead.stage = body.stage
            changed += 1
        elif body.action == "assign" and lead.owner_id != body.owner_id:
            L.add_event(db, lead, "assigned", user=user,
                        data={"from": lead.owner_id, "to": body.owner_id, "to_name": owner.full_name if owner else None})
            lead.owner_id = body.owner_id
            changed += 1
        elif body.action == "delete":
            await db.delete(lead)
            changed += 1
    if changed:
        audit(db, action=f"lead.bulk_{body.action}", user=user, entity="lead",
              after={"count": changed, "stage": body.stage, "owner_id": body.owner_id,
                     "refs": [ld.ref for ld in leads][:50]},
              ip=ratelimit.client_ip(request))
    await db.commit()
    return {"changed": changed}


@router.delete("/leads/{lead_id}", status_code=204)
async def delete_lead(
    lead_id: int, request: Request,
    user: User = Depends(require("data.delete")), db: AsyncSession = Depends(get_db),
):
    lead = await visible_lead(db, user, lead_id)
    audit(db, action="lead.delete", user=user, entity="lead", entity_id=lead.id,
          before={"ref": lead.ref, "name": lead.institution_name}, ip=ratelimit.client_ip(request))
    await db.delete(lead)
    await db.commit()


@router.get("/contacts", response_model=ContactPage)
async def list_contacts(
    q: str | None = Query(default=None, max_length=200),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=200),
    user: User = Depends(require("leads.read.own")),
    db: AsyncSession = Depends(get_db),
):
    stmt = select(Contact, Lead.institution_name).join(Lead, Lead.id == Contact.lead_id).where(*visible(user))
    if has_perm(user, "leads.read.all"):  # contacts whose lead was not found are still the company's
        stmt = (
            select(Contact, Lead.institution_name)
            .outerjoin(Lead, Lead.id == Contact.lead_id)
            .where(Contact.org_id == user.org_id)
        )
    if q:
        like = f"%{q.strip()}%"
        stmt = stmt.where(
            Contact.full_name.ilike(like) | Contact.email.ilike(like) | Contact.phone.like(like)
            | Contact.role.ilike(like) | Contact.institution_name.ilike(like)
        )
    total = await db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    rows = (await db.execute(stmt.order_by(Contact.id.desc()).offset((page - 1) * page_size).limit(page_size))).all()
    items = []
    for contact, lead_name in rows:
        row = ContactRow.model_validate(contact)
        row.lead_name = lead_name
        items.append(row)
    return ContactPage(items=items, total=total, page=page, page_size=page_size)


@router.get("/pipeline", response_model=list[PipelineColumn])
async def pipeline(
    f: LeadFilter = Depends(lead_filter),
    limit: int = Query(default=30, ge=1, le=200),
    user: User = Depends(require("leads.read.own")),
    db: AsyncSession = Depends(get_db),
):
    """Each stage with its count and its first cards (hottest first)."""
    f.stages = []
    base = f.apply(scope(select(Lead), user), user)
    sub = base.subquery()
    counts = dict((await db.execute(select(sub.c.stage, func.count()).group_by(sub.c.stage))).all())
    columns = []
    for stage in L.STAGES:
        rows = await db.scalars(
            base.where(Lead.stage == stage)
            .order_by(Lead.intent_score.desc().nulls_last(), Lead.updated_at.desc(), Lead.id.desc())
            .limit(limit)
        )
        columns.append(PipelineColumn(
            stage=stage,
            count=counts.get(stage, 0),
            items=[
                PipelineCard(
                    id=ld.id, institution_name=ld.institution_name, city=ld.city, institution_type=ld.institution_type,
                    source=ld.source, intent_label=ld.intent_label, intent_score=ld.intent_score, owner_id=ld.owner_id,
                    has_email=bool(ld.email), has_phone=bool(ld.phone or ld.whatsapp), updated_at=ld.updated_at,
                )
                for ld in rows
            ],
        ))
    return columns
