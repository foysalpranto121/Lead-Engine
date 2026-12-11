"""The email knowledge base: the company's material for Tania, her style guide, and the look of designed emails."""

from typing import Literal

import httpx
from fastapi import APIRouter, Depends, File, Form, Request, UploadFile
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents import tania
from app.core import ratelimit
from app.core.deps import err, require
from app.db.models import KnowledgeDoc, Organization, User
from app.db.session import get_db
from app.services import ai, email_design, knowledge
from app.services.audit import audit
from app.services.images import ImageError, delete_upload, save_image, upload_url
from app.services.outreach import public_base
from app.services.rules import load_rules

router = APIRouter(prefix="/knowledge", tags=["knowledge"])
CONF = "agents.configure"


def doc_out(d: KnowledgeDoc, full: bool = False) -> dict:
    out = {
        "id": d.id, "title": d.title, "kind": d.kind, "source": d.source, "filename": d.filename, "size": d.size,
        "chars": len(d.text or ""), "active": d.active, "has_html": bool(d.html), "image_url": upload_url(d.image_path),
        "excerpt": (d.text or "")[:280], "created_at": d.created_at, "updated_at": d.updated_at,
    }
    if full:
        out.update(text=d.text, html=d.html)
    return out


def guide_out(g: KnowledgeDoc | None) -> dict | None:
    if g is None:
        return None
    data = g.data or {}
    return {"id": g.id, "text": g.text, "source": g.source, "model": g.model, "active": g.active,
            "brand_color": data.get("brand_color") or "", "logo_id": data.get("logo_id"),
            "written_at": data.get("written_at"), "based_on": data.get("based_on") or [], "updated_at": g.updated_at}


async def _doc(db: AsyncSession, user: User, doc_id: int) -> KnowledgeDoc:
    d = await db.get(KnowledgeDoc, doc_id)
    if d is None or d.org_id != user.org_id or d.kind == "style_guide":
        raise err(404, "not_found")
    return d


async def _room(db: AsyncSession, org_id: int) -> None:
    n = await db.scalar(select(func.count()).select_from(KnowledgeDoc).where(KnowledgeDoc.org_id == org_id)) or 0
    if n >= knowledge.MAX_DOCS:
        raise err(409, "too_many_documents")


@router.get("")
async def list_docs(user: User = Depends(require(CONF)), db: AsyncSession = Depends(get_db)):
    docs = await db.scalars(select(KnowledgeDoc).where(KnowledgeDoc.org_id == user.org_id, KnowledgeDoc.kind != "style_guide")
                            .order_by(KnowledgeDoc.created_at.desc()))
    return {"items": [doc_out(d) for d in docs], "guide": guide_out(await knowledge.style_guide(db, user.org_id))}


@router.get("/{doc_id:int}")
async def get_doc(doc_id: int, user: User = Depends(require(CONF)), db: AsyncSession = Depends(get_db)):
    return doc_out(await _doc(db, user, doc_id), full=True)


@router.post("/upload", status_code=201)
async def upload(request: Request, file: UploadFile = File(...),
                 kind: Literal["guide", "example", "product", "brand", "image", "other"] = Form("other"),
                 title: str | None = Form(None), user: User = Depends(require(CONF)), db: AsyncSession = Depends(get_db)):
    """A document, a past email, a brochure or a picture. Its words are kept for the agents; nothing in it runs."""
    ratelimit.check(f"kb:{user.id}", 60, 600)
    await _room(db, user.org_id)
    raw = await file.read(knowledge.MAX_FILE_BYTES + 1)
    name = (file.filename or "file").replace("\\", "/").split("/")[-1][:255]
    try:
        got = knowledge.extract(name, raw)
    except knowledge.KnowledgeError as exc:
        raise err(422, str(exc)) from exc
    image_path = None
    if got.image:
        try:
            image_path = save_image(raw, "email", str(user.org_id), 1200, square=False, fmt="PNG")
        except ImageError as exc:
            raise err(422, str(exc)) from exc
        kind = "image"
    elif not got.text.strip():
        raise err(422, "no_text")  # e.g. a scanned PDF: its pages are pictures
    doc = KnowledgeDoc(org_id=user.org_id, title=(title or got.title or name.rsplit(".", 1)[0])[:200].strip() or name,
                       kind=kind, source="upload", filename=name, mime=file.content_type, text=got.text, html=got.html,
                       image_path=image_path, size=len(raw), data={}, created_by_id=user.id)
    db.add(doc)
    await db.flush()
    audit(db, action="knowledge.add", user=user, entity="knowledge", entity_id=doc.id,
          after={"title": doc.title, "kind": doc.kind, "file": name}, ip=ratelimit.client_ip(request))
    await db.commit()
    return doc_out(doc)


class PasteIn(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    kind: Literal["guide", "example", "product", "brand", "other"] = "example"
    text: str = Field(min_length=1, max_length=knowledge.MAX_TEXT)

    @field_validator("title", "text")
    @classmethod
    def _strip(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("empty")
        return v.strip()


@router.post("/paste", status_code=201)
async def paste(body: PasteIn, request: Request, user: User = Depends(require(CONF)), db: AsyncSession = Depends(get_db)):
    await _room(db, user.org_id)
    text = knowledge.tidy(body.text)
    doc = KnowledgeDoc(org_id=user.org_id, title=body.title, kind=body.kind, source="paste", text=text, size=len(text),
                       data={}, created_by_id=user.id)
    db.add(doc)
    await db.flush()
    audit(db, action="knowledge.add", user=user, entity="knowledge", entity_id=doc.id,
          after={"title": doc.title, "kind": doc.kind, "pasted": True}, ip=ratelimit.client_ip(request))
    await db.commit()
    return doc_out(doc)


class DocPatch(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=200)
    kind: Literal["guide", "example", "product", "brand", "other"] | None = None
    active: bool | None = None


@router.patch("/{doc_id:int}")
async def edit_doc(doc_id: int, body: DocPatch, user: User = Depends(require(CONF)), db: AsyncSession = Depends(get_db)):
    d = await _doc(db, user, doc_id)
    if body.title is not None:
        d.title = body.title.strip()
    if body.kind is not None and d.kind != "image":
        d.kind = body.kind
    if body.active is not None:
        d.active = body.active
    await db.commit()
    return doc_out(d)


@router.delete("/{doc_id:int}", status_code=204)
async def delete_doc(doc_id: int, request: Request, user: User = Depends(require(CONF)), db: AsyncSession = Depends(get_db)):
    d = await _doc(db, user, doc_id)
    guide = await knowledge.style_guide(db, user.org_id)
    if guide is not None and (guide.data or {}).get("logo_id") == d.id:
        guide.data = {**(guide.data or {}), "logo_id": None}
    path = d.image_path
    audit(db, action="knowledge.remove", user=user, entity="knowledge", entity_id=d.id,
          before={"title": d.title, "kind": d.kind}, ip=ratelimit.client_ip(request))
    await db.delete(d)
    await db.commit()
    delete_upload(path)


# ---------- the style guide and the look ----------

class GuideIn(BaseModel):
    text: str | None = Field(default=None, max_length=12000)
    brand_color: str | None = None
    logo_id: int | None = None
    active: bool | None = None

    @field_validator("brand_color")
    @classmethod
    def _hex(cls, v: str | None) -> str | None:
        if v and not email_design.HEX.match(v):
            raise ValueError("a colour like #5B4CF0")
        return v


@router.put("/guide")
async def save_guide(body: GuideIn, request: Request, user: User = Depends(require(CONF)), db: AsyncSession = Depends(get_db)):
    """A person edits the guide (Tania then leaves it alone), or sets the brand colour and the logo."""
    guide = await knowledge.style_guide(db, user.org_id)
    if guide is None:
        guide = KnowledgeDoc(org_id=user.org_id, title="Email style guide", kind="style_guide", source="person", text="",
                             data={}, created_by_id=user.id)
        db.add(guide)
    data = dict(guide.data or {})
    if body.text is not None and body.text.strip() != (guide.text or "").strip():
        guide.text = body.text.strip()
        guide.source = "person"
    if body.brand_color is not None:
        data["brand_color"] = body.brand_color
    if "logo_id" in body.model_fields_set:
        if body.logo_id is not None:
            logo = await db.get(KnowledgeDoc, body.logo_id)
            if logo is None or logo.org_id != user.org_id or not logo.image_path:
                raise err(422, "not_an_image")
        data["logo_id"] = body.logo_id
    if body.active is not None:
        guide.active = body.active
    guide.data = data
    audit(db, action="knowledge.guide", user=user, entity="knowledge", entity_id="style_guide",
          after={k: v for k, v in body.model_dump(exclude_unset=True).items() if k != "text"} | (
              {"text": "edited"} if body.text is not None else {}), ip=ratelimit.client_ip(request))
    await db.commit()
    return guide_out(guide)


@router.post("/guide/write")
async def write_guide_now(user: User = Depends(require(CONF)), db: AsyncSession = Depends(get_db)):
    """Tania writes the style guide from the material now (one AI call). Replaces a person's edits."""
    ratelimit.check(f"kbguide:{user.id}", 10, 600)
    org = await db.get(Organization, user.org_id)
    rules = await load_rules(db, user.org_id)
    async with httpx.AsyncClient(timeout=90) as client:
        try:
            guide, _cost = await tania.write_style_guide(db, client, org=org, rules=rules, user=user)
        except ai.AiError as exc:
            await db.commit()
            if exc.code == "no_material":
                raise err(409, "no_material") from exc
            raise err(502 if exc.code not in ("budget", "no_key") else 409, exc.code) from exc
    await db.commit()
    return guide_out(guide)


class SampleIn(BaseModel):
    brand_color: str | None = None
    logo_id: int | None = None
    text: str | None = Field(default=None, max_length=20000)  # a template's text, shown in the layout


@router.post("/preview")
async def preview(body: SampleIn, user: User = Depends(require(CONF)), db: AsyncSession = Depends(get_db)):
    """A sample designed email in the company's colours, for the Email studio page."""
    org = await db.get(Organization, user.org_id)
    guide = await knowledge.style_guide(db, user.org_id)
    data = dict((guide.data if guide else None) or {})
    brand = body.brand_color if body.brand_color and email_design.HEX.match(body.brand_color) else data.get("brand_color")
    sample = email_design.Design(
        preheader="A shorter week for your office", headline="Less paperwork for your team",
        greeting="Dear Mr. Rahman,",
        paragraphs=["This is how a designed email from your company looks. The words come from the draft; the colours "
                    "and the layout come from here."],
        highlight="One clear point in a box, taken from the draft.",
        points=["A benefit from your own material", "Another one, short and concrete"],
        chart_title="Hours a week on manual work", bars=[{"label": "Today", "value": 12}, {"label": "After", "value": 3}],
        button_label="Book a 15-minute demo", closing=["Best regards,", org.name if org else ""],
    )
    if body.text and body.text.strip():
        sample = email_design.from_plain(body.text)
    logo_url = None
    logo_id = body.logo_id if body.logo_id is not None else data.get("logo_id")
    if logo_id:
        logo = await db.get(KnowledgeDoc, int(logo_id))
        if logo is not None and logo.org_id == user.org_id and logo.image_path:
            logo_url = upload_url(logo.image_path)
    page = email_design.render(sample, brand=brand, company=org.name if org else "", logo_url=logo_url,
                               button_url="https://example.com/demo", footer_lines=[org.name if org else ""],
                               unsubscribe_url="https://example.com/unsubscribe", lang="en", preview=True)
    return {"html": page, "logo_public": bool(public_base())}

