"""Audit log, notifications, setup checklist and public app info."""

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app import __version__
from app.core.config import get_settings
from app.core.deps import err, get_active_user, has_perm, require
from app.core.rbac import Status
from app.core.timeutil import utcnow
from app.db.models import (
    AuditLog,
    ImportJob,
    Integration,
    Notification,
    Organization,
    User,
)
from app.db.session import get_db
from app.schemas import (
    AuditOut,
    ChecklistItem,
    MetaOut,
    NotificationOut,
    NotificationsOut,
)
from app.services import outreach
from app.services.images import upload_url
from app.services.rules import load_rules

router = APIRouter(tags=["misc"])


@router.get("/health")
async def health():
    return {"ok": True}


@router.get("/meta", response_model=MetaOut)
async def meta(db: AsyncSession = Depends(get_db)):
    """Public: what the login page needs (company name/logo, default language)."""
    s = get_settings()
    org = await db.scalar(select(Organization).where(Organization.slug == s.default_org_slug))
    return MetaOut(
        app_name=s.app_name,
        version=__version__,
        org_name=org.name if org else None,
        org_logo_url=upload_url(org.logo_path) if org else None,
        default_language=org.default_language if org else "bn",
        registration_open=s.registration_open and org is not None,
    )


@router.get("/audit", response_model=list[AuditOut])
async def audit_log(
    action: str | None = Query(default=None, max_length=60),
    user_id: int | None = None,
    before_id: int | None = None,
    limit: int = Query(default=50, ge=1, le=200),
    actor: User = Depends(require("audit.read")),
    db: AsyncSession = Depends(get_db),
):
    stmt = (
        select(AuditLog, User.full_name)
        .outerjoin(User, User.id == AuditLog.user_id)
        .where(AuditLog.org_id == actor.org_id)
    )
    if not has_perm(actor, "audit.read.all"):  # supervisor: self + own team
        team = select(User.id).where(User.org_id == actor.org_id, User.supervisor_id == actor.id)
        stmt = stmt.where(or_(AuditLog.user_id == actor.id, AuditLog.user_id.in_(team)))
    if action:
        stmt = stmt.where(AuditLog.action.like(f"{action}%"))
    if user_id:
        stmt = stmt.where(AuditLog.user_id == user_id)
    if before_id:
        stmt = stmt.where(AuditLog.id < before_id)
    rows = await db.execute(stmt.order_by(AuditLog.id.desc()).limit(limit))
    return [
        AuditOut(
            id=a.id, action=a.action, entity=a.entity, entity_id=a.entity_id, before=a.before, after=a.after,
            ip=a.ip, created_at=a.created_at, user_id=a.user_id, user_name=name,
        )
        for a, name in rows
    ]


@router.get("/notifications", response_model=NotificationsOut)
async def notifications(user: User = Depends(get_active_user), db: AsyncSession = Depends(get_db)):
    items = await db.scalars(
        select(Notification).where(Notification.user_id == user.id).order_by(Notification.id.desc()).limit(30)
    )
    unread = await db.scalar(
        select(func.count()).where(Notification.user_id == user.id, Notification.read_at.is_(None))
    )
    return NotificationsOut(unread=unread or 0, items=[NotificationOut.model_validate(n) for n in items])


@router.post("/notifications/{notification_id}/read", status_code=204)
async def read_one(notification_id: int, user: User = Depends(get_active_user), db: AsyncSession = Depends(get_db)):
    n = await db.get(Notification, notification_id)
    if n is None or n.user_id != user.id:
        raise err(404, "not_found")
    n.read_at = n.read_at or utcnow()
    await db.commit()


@router.post("/notifications/read-all", status_code=204)
async def read_all(user: User = Depends(get_active_user), db: AsyncSession = Depends(get_db)):
    await db.execute(
        update(Notification)
        .where(Notification.user_id == user.id, Notification.read_at.is_(None))
        .values(read_at=utcnow())
    )
    await db.commit()


@router.get("/setup/checklist", response_model=list[ChecklistItem])
async def checklist(user: User = Depends(get_active_user), db: AsyncSession = Depends(get_db)):
    """First steps for a new company, shown on the home page."""
    org = await db.get(Organization, user.org_id)
    keys = set(
        await db.scalars(
            select(Integration.kind).where(Integration.org_id == org.id, Integration.secret_enc.is_not(None))
        )
    )
    team = await db.scalar(
        select(func.count()).where(User.org_id == org.id, User.status == Status.active, User.id != user.id)
    )
    imported = await db.scalar(
        select(func.count()).where(ImportJob.org_id == org.id, ImportJob.status == "done")
    )
    items = [
        ChecklistItem(key="password", done=not user.must_change_password, link="/profile?tab=security"),
        ChecklistItem(key="2fa", done=user.totp_enabled, link="/profile?tab=security"),
        ChecklistItem(key="profile", done=bool(user.title and user.phone), link="/profile"),
    ]
    if has_perm(user, "org.manage"):
        items += [
            ChecklistItem(key="company", done=bool(org.website and org.whatsapp_number), link="/settings/company"),
            ChecklistItem(key="openrouter", done="openrouter" in keys, link="/settings/integrations"),
            ChecklistItem(key="lead_keys", done={"apify", "hunter"} <= keys, link="/settings/integrations"),
            ChecklistItem(key="sender", done=(await outreach.sender_of(db, org.id, await load_rules(db, org.id))).ok,
                          link="/settings/integrations"),
            ChecklistItem(key="team", done=(team or 0) > 0, link="/admin/users"),
            ChecklistItem(key="import", done=(imported or 0) > 0, link="/data"),
        ]
    return items
