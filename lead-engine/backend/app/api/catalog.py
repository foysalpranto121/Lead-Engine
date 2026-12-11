"""Products, lead sources, templates, call lists and the pipeline rules carried over from the old Sheet."""

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import ratelimit
from app.core.deps import err, get_active_user, require
from app.db.models import Call, DmRole, Lead, Product, Setting, Source, Template, User
from app.db.session import get_db
from app.schemas import (
    CallRow,
    DmRoleOut,
    ProductIn,
    ProductOut,
    SettingOut,
    SourceOut,
    TemplateOut,
)
from app.services.audit import audit
from app.services.lead_query import visible

router = APIRouter(tags=["catalog"])


@router.get("/products", response_model=list[ProductOut])
async def products(user: User = Depends(get_active_user), db: AsyncSession = Depends(get_db)):
    rows = await db.scalars(select(Product).where(Product.org_id == user.org_id).order_by(Product.active.desc(), Product.name))
    return [ProductOut.model_validate(p) for p in rows]


@router.post("/products", response_model=ProductOut, status_code=201)
async def create_product(
    body: ProductIn, request: Request,
    user: User = Depends(require("agents.configure")), db: AsyncSession = Depends(get_db),
):
    fields = {
        k: (v.strip() or None) if isinstance(v, str) else v
        for k, v in body.model_dump(exclude_unset=True).items()
        if v is not None
    }
    if not fields.get("name"):
        raise err(422, "name_required")
    refs = set(await db.scalars(select(Product.ref).where(Product.org_id == user.org_id)))
    n = len(refs) + 1
    while f"P{n}" in refs:
        n += 1
    product = Product(org_id=user.org_id, ref=f"P{n}", **fields)
    db.add(product)
    await db.flush()
    audit(db, action="product.create", user=user, entity="product", entity_id=product.id,
          after={"name": product.name}, ip=ratelimit.client_ip(request))
    await db.commit()
    await db.refresh(product)
    return ProductOut.model_validate(product)


@router.patch("/products/{product_id}", response_model=ProductOut)
async def update_product(
    product_id: int, body: ProductIn, request: Request,
    user: User = Depends(require("agents.configure")), db: AsyncSession = Depends(get_db),
):
    product = await db.get(Product, product_id)
    if product is None or product.org_id != user.org_id:
        raise err(404, "not_found")
    before, after = {}, {}
    for field, value in body.model_dump(exclude_unset=True).items():
        if isinstance(value, str):
            value = value.strip() or None
        if field == "name" and not value:
            continue
        if value != getattr(product, field):
            before[field], after[field] = getattr(product, field), value
            setattr(product, field, value)
    if after:
        audit(db, action="product.update", user=user, entity="product", entity_id=product.id, before=before,
              after=after, ip=ratelimit.client_ip(request))
    await db.commit()
    await db.refresh(product)
    return ProductOut.model_validate(product)


@router.get("/sources", response_model=list[SourceOut])
async def sources(user: User = Depends(require("agents.configure")), db: AsyncSession = Depends(get_db)):
    rows = await db.scalars(select(Source).where(Source.org_id == user.org_id).order_by(Source.type, Source.id))
    return [SourceOut.model_validate(s) for s in rows]


@router.get("/templates", response_model=list[TemplateOut])
async def templates(user: User = Depends(require("agents.configure")), db: AsyncSession = Depends(get_db)):
    rows = await db.scalars(select(Template).where(Template.org_id == user.org_id).order_by(Template.channel, Template.ref))
    return [TemplateOut.model_validate(t) for t in rows]


@router.get("/calls", response_model=list[CallRow])
async def calls(user: User = Depends(require("leads.read.own")), db: AsyncSession = Depends(get_db)):
    """Call list lines of the leads the person may see, newest list first."""
    rows = (
        await db.execute(
            select(Call, Lead.institution_name)
            .join(Lead, Lead.id == Call.lead_id)
            .where(*visible(user))
            .order_by(Call.date.desc(), Call.id)
            .limit(500)
        )
    ).all()
    out = []
    for call, name in rows:
        row = CallRow.model_validate(call)
        row.lead_name = name
        out.append(row)
    return out


@router.get("/rules")
async def rules(user: User = Depends(require("agents.configure")), db: AsyncSession = Depends(get_db)):
    """Decision-maker roles and the pipeline settings (scores, gates, limits) from the old Sheet."""
    roles = await db.scalars(select(DmRole).where(DmRole.org_id == user.org_id).order_by(DmRole.priority, DmRole.id))
    settings = await db.scalars(select(Setting).where(Setting.org_id == user.org_id).order_by(Setting.id))
    return {
        "dm_roles": [DmRoleOut.model_validate(r) for r in roles],
        "settings": [SettingOut.model_validate(s) for s in settings],
    }


# ---------- editing the sources, the rules and the templates ----------

SOURCE_TYPES = ("maps_query", "fb_search", "bdjobs_query", "maps_country", "maps_max_per_query",
                # Zara's searches abroad, and the company's own scraping tools read as feeds (any country)
                "global_query", "octoparse_task", "webscraper_sitemap")


def _clean_country(code: str | None, kind: str) -> str | None:
    from app.services import countries

    c = (code or "").strip().upper() or None
    if c and not countries.valid_code(c):
        raise err(422, "invalid_value", field="country")
    if kind == "global_query" and (not c or c == "BD"):
        raise err(422, "invalid_value", field="country")  # a search abroad names its country; Bangladesh is Rafi's
    if kind in ("octoparse_task", "webscraper_sitemap"):
        return c or "BD"
    if kind in ("maps_query", "fb_search", "bdjobs_query"):
        return None  # Rafi's Bangladesh searches
    return c


def _clean_options(kind: str, raw: dict | None) -> dict:
    raw = raw or {}
    out: dict = {}
    if kind in ("octoparse_task", "webscraper_sitemap") and "start" in raw:
        out["start"] = bool(raw.get("start"))
    if kind == "webscraper_sitemap" and isinstance(raw.get("start_urls"), list):
        out["start_urls"] = [str(u).strip() for u in raw["start_urls"] if str(u).strip().startswith(("http://", "https://"))][:200]
    return out
_SECRETISH = ("key", "token", "secret", "password")


class SourceIn(BaseModel):
    type: str = Field(max_length=40)
    value: str = Field(min_length=1, max_length=300)
    note: str | None = Field(default=None, max_length=300)
    country: str | None = Field(default=None, max_length=2)
    options: dict | None = None


class SourcePatch(BaseModel):
    active: bool | None = None
    value: str | None = Field(default=None, min_length=1, max_length=300)
    note: str | None = Field(default=None, max_length=300)
    country: str | None = Field(default=None, max_length=2)
    options: dict | None = None


async def _source(db: AsyncSession, user: User, source_id: int) -> Source:
    s = await db.get(Source, source_id)
    if s is None or s.org_id != user.org_id:
        raise err(404, "not_found")
    return s


@router.post("/sources", response_model=SourceOut, status_code=201)
async def add_source(body: SourceIn, request: Request, user: User = Depends(require("agents.configure")),
                     db: AsyncSession = Depends(get_db)):
    if body.type not in SOURCE_TYPES:
        raise err(422, "invalid_value", field="type")
    value = " ".join(body.value.split())
    if body.type == "webscraper_sitemap" and not value.isdigit():
        raise err(422, "invalid_value", field="value")  # a Web Scraper sitemap id is a number
    country = _clean_country(body.country, body.type)
    if await db.scalar(select(Source).where(Source.org_id == user.org_id, Source.type == body.type, Source.value == value)):
        raise err(409, "exists")
    s = Source(org_id=user.org_id, type=body.type, value=value, active=True, note=body.note, country=country,
               options=_clean_options(body.type, body.options))
    db.add(s)
    await db.flush()
    audit(db, action="source.add", user=user, entity="source", entity_id=s.id, after={"type": s.type, "value": value},
          ip=ratelimit.client_ip(request))
    await db.commit()
    return SourceOut.model_validate(s)


@router.patch("/sources/{source_id}", response_model=SourceOut)
async def edit_source(source_id: int, body: SourcePatch, request: Request,
                      user: User = Depends(require("agents.configure")), db: AsyncSession = Depends(get_db)):
    s = await _source(db, user, source_id)
    before = {"active": s.active, "value": s.value, "note": s.note}
    if body.active is not None:
        s.active = body.active
    if body.value is not None:
        s.value = " ".join(body.value.split())
    if body.note is not None:
        s.note = body.note.strip() or None
    if "country" in body.model_fields_set:
        s.country = _clean_country(body.country, s.type)
    if body.options is not None:
        s.options = {**(s.options or {}), **_clean_options(s.type, body.options)}
    after = {k: v for k, v in {"active": s.active, "value": s.value, "note": s.note}.items() if before[k] != v}
    if after:
        audit(db, action="source.edit", user=user, entity="source", entity_id=s.id,
              before={"name": before["value"], **{k: before[k] for k in after}}, after=after,
              ip=ratelimit.client_ip(request))
    await db.commit()
    return SourceOut.model_validate(s)


@router.delete("/sources/{source_id}", status_code=204)
async def delete_source(source_id: int, request: Request, user: User = Depends(require("agents.configure")),
                        db: AsyncSession = Depends(get_db)):
    s = await _source(db, user, source_id)
    audit(db, action="source.delete", user=user, entity="source", entity_id=s.id,
          before={"type": s.type, "value": s.value}, ip=ratelimit.client_ip(request))
    await db.delete(s)
    await db.commit()


class RulesIn(BaseModel):
    settings: dict[str, str]


def _valid_setting(key: str, old: str | None, value: str) -> str:
    """A rule keeps its kind: a number stays a number, yes/no stays yes/no; key-like rules are never edited here."""
    from app.api.outreach import SEQ_KEYS, _check_value

    if any(word in key.lower() for word in _SECRETISH):
        raise err(422, "not_editable", field=key)
    v = value.strip()
    if key in SEQ_KEYS:
        return _check_value(key, v)
    old = (old or "").strip()
    if old.lower() in ("yes", "no"):
        if v.lower() not in ("yes", "no"):
            raise err(422, "invalid_value", field=key)
        return v.lower()
    try:
        float(old)
        is_number = bool(old)
    except ValueError:
        is_number = False
    if is_number:
        try:
            n = float(v)
        except ValueError as exc:
            raise err(422, "invalid_value", field=key) from exc
        if n < 0 or n > 1_000_000:
            raise err(422, "invalid_value", field=key)
        return str(int(n)) if n.is_integer() and "." not in v else str(n)
    if len(v) > 4000:
        raise err(422, "invalid_value", field=key)
    return v


@router.put("/rules/settings")
async def edit_rules(body: RulesIn, request: Request, user: User = Depends(require("agents.configure")),
                     db: AsyncSession = Depends(get_db)):
    rows = {s.key: s for s in await db.scalars(select(Setting).where(Setting.org_id == user.org_id))}
    before, after = {}, {}
    for key, raw in body.settings.items():
        row = rows.get(key)
        if row is None:
            raise err(422, "unknown_setting", field=key)
        value = _valid_setting(key, row.value, str(raw))
        if value != (row.value or ""):
            before[key], after[key] = (row.value or "")[:200], value[:200]
            row.value = value
    if after:
        audit(db, action="rules.update", user=user, entity="settings", entity_id="rules", before=before, after=after,
              ip=ratelimit.client_ip(request))
    await db.commit()
    return await rules(user, db)


class RoleIn(BaseModel):
    role: str = Field(min_length=2, max_length=200)
    priority: str = Field(pattern=r"^P[123]$")
    keywords: str | None = Field(default=None, max_length=1000)


@router.post("/rules/roles", response_model=DmRoleOut, status_code=201)
async def add_role(body: RoleIn, request: Request, user: User = Depends(require("agents.configure")),
                   db: AsyncSession = Depends(get_db)):
    name = " ".join(body.role.split())
    if await db.scalar(select(DmRole).where(DmRole.org_id == user.org_id, DmRole.role == name)):
        raise err(409, "exists")
    r = DmRole(org_id=user.org_id, role=name, priority=body.priority, keywords=(body.keywords or "").strip() or None)
    db.add(r)
    await db.flush()
    audit(db, action="role.add", user=user, entity="dm_role", entity_id=r.id, after={"role": name, "priority": r.priority},
          ip=ratelimit.client_ip(request))
    await db.commit()
    return DmRoleOut.model_validate(r)


@router.put("/rules/roles/{role_id}", response_model=DmRoleOut)
async def edit_role(role_id: int, body: RoleIn, request: Request, user: User = Depends(require("agents.configure")),
                    db: AsyncSession = Depends(get_db)):
    r = await db.get(DmRole, role_id)
    if r is None or r.org_id != user.org_id:
        raise err(404, "not_found")
    before = {"role": r.role, "priority": r.priority, "keywords": r.keywords}
    r.role, r.priority, r.keywords = " ".join(body.role.split()), body.priority, (body.keywords or "").strip() or None
    audit(db, action="role.edit", user=user, entity="dm_role", entity_id=r.id, before=before,
          after={"role": r.role, "priority": r.priority, "keywords": r.keywords}, ip=ratelimit.client_ip(request))
    await db.commit()
    return DmRoleOut.model_validate(r)


@router.delete("/rules/roles/{role_id}", status_code=204)
async def delete_role(role_id: int, request: Request, user: User = Depends(require("agents.configure")),
                      db: AsyncSession = Depends(get_db)):
    r = await db.get(DmRole, role_id)
    if r is None or r.org_id != user.org_id:
        raise err(404, "not_found")
    audit(db, action="role.delete", user=user, entity="dm_role", entity_id=r.id, before={"role": r.role},
          ip=ratelimit.client_ip(request))
    await db.delete(r)
    await db.commit()
