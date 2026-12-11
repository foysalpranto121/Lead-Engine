from fastapi import APIRouter, Depends, File, UploadFile
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.deps import err, get_active_user, require
from app.db.models import Organization, User
from app.db.session import get_db
from app.schemas import OrgOut, OrgUpdateIn
from app.services.audit import audit, diff
from app.services.images import ImageError, delete_upload, save_image
from app.services.profile import TEMPLATES, clean_agent_names, clean_profile, effective_profile

router = APIRouter(prefix="/org", tags=["org"])

FIELDS = ["name", "website", "email", "phone", "whatsapp_number", "address", "default_language", "timezone", "description",
          "industry", "profile", "agent_names"]


@router.get("", response_model=OrgOut)
async def get_org(user: User = Depends(get_active_user), db: AsyncSession = Depends(get_db)):
    return OrgOut.of(await db.get(Organization, user.org_id))


@router.patch("", response_model=OrgOut)
async def update_org(body: OrgUpdateIn, user: User = Depends(require("org.manage")), db: AsyncSession = Depends(get_db)):
    org = await db.get(Organization, user.org_id)
    new = body.model_dump(exclude_unset=True)
    if "name" in new and not new["name"]:
        raise err(422, "name_required")
    if new.get("email"):
        new["email"] = str(new["email"]).lower()
    if "profile" in new:
        # a partial profile updates only the keys it names
        new["profile"] = {**(org.profile or {}), **clean_profile(new["profile"] or {})}
    if "agent_names" in new:
        new["agent_names"] = clean_agent_names(new["agent_names"] or {})
    before, after = diff(org, FIELDS, new)
    for key, value in after.items():
        setattr(org, key, value)
    if after:
        audit(db, action="org.update", user=user, entity="org", entity_id=org.id, before=before, after=after)
    await db.commit()
    return OrgOut.of(org)


@router.post("/logo", response_model=OrgOut)
async def upload_logo(
    file: UploadFile = File(...), user: User = Depends(require("org.manage")), db: AsyncSession = Depends(get_db)
):
    org = await db.get(Organization, user.org_id)
    try:
        path = save_image(await file.read(), "logos", str(org.id), 512, square=False)
    except ImageError as exc:
        raise err(422, str(exc)) from exc
    old, org.logo_path = org.logo_path, path
    audit(db, action="org.logo", user=user, entity="org", entity_id=org.id)
    await db.commit()
    delete_upload(old)
    return OrgOut.of(org)


@router.get("/templates")
async def profile_templates(user: User = Depends(require("org.manage"))):
    """Starting points for the company profile: "education" (what Eduvas uses) and "general"."""
    return {name: {k: v for k, v in t.items() if k != "product"} for name, t in TEMPLATES.items()}


@router.post("/templates/{name}", response_model=OrgOut)
async def use_template(name: str, user: User = Depends(require("org.manage")), db: AsyncSession = Depends(get_db)):
    """Fills the "who we sell to" part of the profile from a template. Name, description and products stay."""
    if name not in TEMPLATES:
        raise err(404, "not_found")
    org = await db.get(Organization, user.org_id)
    before = effective_profile(org)
    keep = {k: v for k, v in (org.profile or {}).items() if k == "product"}
    org.profile = {**{k: v for k, v in TEMPLATES[name].items() if k != "product"}, **keep}
    audit(db, action="org.profile_template", user=user, entity="org", entity_id=org.id,
          before={"profile": before}, after={"template": name})
    await db.commit()
    return OrgOut.of(org)

