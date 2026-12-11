import pyotp
from fastapi import APIRouter, Depends, File, Request, UploadFile
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import ratelimit
from app.core.config import get_settings
from app.core.deps import err, get_active_user, get_current_user, needs_2fa_setup
from app.core.rbac import Role, permissions_for
from app.core.security import (
    decrypt_secret,
    encrypt_secret,
    hash_password,
    password_problem,
    verify_password,
)
from app.core.timeutil import utcnow
from app.db.models import AuditLog, Organization, Session, User
from app.db.session import get_db
from app.schemas import (
    AuditOut,
    MeOut,
    MeUpdateIn,
    OrgOut,
    PasswordChangeIn,
    SessionOut,
    TotpCodeIn,
    TotpDisableIn,
    TotpSetupOut,
    UserOut,
)
from app.services.audit import audit, diff
from app.services.images import ImageError, delete_upload, save_image

router = APIRouter(prefix="/me", tags=["me"])

PROFILE_FIELDS = [
    "full_name", "title", "department", "phone", "whatsapp", "language", "theme", "timezone",
    "email_signature", "notify_prefs",
]


async def _me(db: AsyncSession, user: User) -> MeOut:
    org = await db.get(Organization, user.org_id)
    return MeOut(
        user=UserOut.of(user),
        org=OrgOut.of(org),
        email_signature=user.email_signature,
        notify_prefs=user.notify_prefs or {},
        permissions=sorted(permissions_for(user.role, user.is_platform_owner)),
        needs_password_change=user.must_change_password,
        needs_2fa_setup=needs_2fa_setup(user),
    )


@router.get("", response_model=MeOut)
async def get_me(user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    return await _me(db, user)


@router.patch("", response_model=MeOut)
async def update_me(body: MeUpdateIn, user: User = Depends(get_active_user), db: AsyncSession = Depends(get_db)):
    new = body.model_dump(exclude_unset=True)
    if "full_name" in new and not new["full_name"]:
        raise err(422, "name_required")
    before, after = diff(user, PROFILE_FIELDS, new)
    for key, value in after.items():
        setattr(user, key, value)
    if after:
        audit(db, action="me.update", user=user, entity="user", entity_id=user.id, before=before, after=after)
    await db.commit()
    return await _me(db, user)


@router.post("/avatar", response_model=MeOut)
async def upload_avatar(
    file: UploadFile = File(...), user: User = Depends(get_active_user), db: AsyncSession = Depends(get_db)
):
    try:
        path = save_image(await file.read(), "avatars", str(user.id), 256, square=True)
    except ImageError as exc:
        raise err(422, str(exc)) from exc
    old, user.avatar_path = user.avatar_path, path
    audit(db, action="me.avatar", user=user, entity="user", entity_id=user.id)
    await db.commit()
    delete_upload(old)
    return await _me(db, user)


@router.delete("/avatar", response_model=MeOut)
async def delete_avatar(user: User = Depends(get_active_user), db: AsyncSession = Depends(get_db)):
    old, user.avatar_path = user.avatar_path, None
    await db.commit()
    delete_upload(old)
    return await _me(db, user)


@router.post("/password")
async def change_password(
    body: PasswordChangeIn, request: Request, user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)
):
    ratelimit.check(f"pw:{user.id}", limit=10, window_seconds=900)
    if not verify_password(user.password_hash, body.current_password):
        raise err(400, "wrong_password")
    if problem := password_problem(body.new_password):
        raise err(422, problem)
    if body.new_password == body.current_password:
        raise err(422, "password_same")
    user.password_hash = hash_password(body.new_password)
    user.must_change_password = False
    # Sign out every other device; keep this one.
    for s in await db.scalars(select(Session).where(Session.user_id == user.id, Session.revoked_at.is_(None))):
        if s.id != request.state.session_id:
            s.revoked_at = utcnow()
    audit(db, action="me.password", user=user, entity="user", entity_id=user.id, ip=ratelimit.client_ip(request))
    await db.commit()
    return {"ok": True}


# ---------- two-factor (TOTP) ----------
@router.post("/2fa/setup", response_model=TotpSetupOut)
async def totp_setup(user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    if user.must_change_password:
        raise err(403, "password_change_required")
    if user.totp_enabled:
        raise err(409, "2fa_already_on")
    secret = pyotp.random_base32()
    user.totp_secret_enc = encrypt_secret(secret)
    await db.commit()
    org = await db.get(Organization, user.org_id)
    uri = pyotp.TOTP(secret).provisioning_uri(name=user.email, issuer_name=f"LEAD ENGINE ({org.name})")
    return TotpSetupOut(secret=secret, otpauth_uri=uri)


@router.post("/2fa/enable", response_model=MeOut)
async def totp_enable(body: TotpCodeIn, user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    ratelimit.check(f"totp:{user.id}", limit=10, window_seconds=300)
    secret = decrypt_secret(user.totp_secret_enc) if user.totp_secret_enc else None
    if not secret:
        raise err(400, "2fa_not_started")
    if not pyotp.TOTP(secret).verify(body.code.strip(), valid_window=1):
        raise err(400, "invalid_code")
    user.totp_enabled = True
    audit(db, action="me.2fa_on", user=user, entity="user", entity_id=user.id)
    await db.commit()
    return await _me(db, user)


@router.post("/2fa/disable", response_model=MeOut)
async def totp_disable(body: TotpDisableIn, user: User = Depends(get_active_user), db: AsyncSession = Depends(get_db)):
    ratelimit.check(f"totp:{user.id}", limit=10, window_seconds=300)
    if get_settings().enforce_admin_2fa and (user.role == Role.admin or user.is_platform_owner):
        raise err(403, "2fa_required_for_role")
    secret = decrypt_secret(user.totp_secret_enc) if user.totp_secret_enc else None
    if not verify_password(user.password_hash, body.password):
        raise err(400, "wrong_password")
    if not secret or not pyotp.TOTP(secret).verify(body.code.strip(), valid_window=1):
        raise err(400, "invalid_code")
    user.totp_enabled = False
    user.totp_secret_enc = None
    audit(db, action="me.2fa_off", user=user, entity="user", entity_id=user.id)
    await db.commit()
    return await _me(db, user)


# ---------- sessions ----------
@router.get("/sessions", response_model=list[SessionOut])
async def list_sessions(request: Request, user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    rows = await db.scalars(
        select(Session)
        .where(Session.user_id == user.id, Session.revoked_at.is_(None), Session.expires_at > utcnow())
        .order_by(Session.last_used_at.desc())
    )
    out = []
    for s in rows:
        item = SessionOut.model_validate(s)
        item.current = s.id == request.state.session_id
        out.append(item)
    return out


@router.delete("/sessions/{session_id}", status_code=204)
async def revoke_session(session_id: int, user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    s = await db.get(Session, session_id)
    if s is None or s.user_id != user.id:
        raise err(404, "not_found")
    s.revoked_at = utcnow()
    audit(db, action="me.session_revoke", user=user, entity="session", entity_id=s.id)
    await db.commit()


@router.post("/sessions/revoke-others")
async def revoke_others(request: Request, user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    count = 0
    for s in await db.scalars(select(Session).where(Session.user_id == user.id, Session.revoked_at.is_(None))):
        if s.id != request.state.session_id:
            s.revoked_at = utcnow()
            count += 1
    audit(db, action="me.session_revoke_all", user=user, entity="user", entity_id=user.id, after={"count": count})
    await db.commit()
    return {"revoked": count}


@router.get("/activity", response_model=list[AuditOut])
async def my_activity(user: User = Depends(get_active_user), db: AsyncSession = Depends(get_db)):
    rows = await db.scalars(
        select(AuditLog).where(AuditLog.user_id == user.id).order_by(AuditLog.id.desc()).limit(50)
    )
    return [
        AuditOut(
            id=r.id, action=r.action, entity=r.entity, entity_id=r.entity_id, before=r.before, after=r.after,
            ip=r.ip, created_at=r.created_at, user_id=r.user_id, user_name=user.full_name,
        )
        for r in rows
    ]
