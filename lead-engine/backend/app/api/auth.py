from datetime import timedelta

import pyotp
from fastapi import APIRouter, Depends, Request, Response
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import ratelimit
from app.core.config import get_settings
from app.core.deps import err
from app.core.rbac import Role, Status
from app.core.security import (
    DUMMY_HASH,
    create_jwt,
    decode_jwt,
    decrypt_secret,
    hash_password,
    new_token,
    password_problem,
    token_hash,
    verify_password,
)
from app.core.timeutil import utcnow
from app.db.models import Organization, PasswordReset, Session, User
from app.db.session import get_db
from app.schemas import (
    ForgotIn,
    LoginIn,
    LoginOut,
    MfaLoginIn,
    RegisterIn,
    ResetIn,
    TokenOut,
)
from app.services.audit import audit
from app.services.email import email_configured, send_email
from app.services.notify import notify_admins

router = APIRouter(prefix="/auth", tags=["auth"])

COOKIE = "le_refresh"
COOKIE_PATH = "/api/v1/auth"


def _set_cookie(response: Response, token: str) -> None:
    s = get_settings()
    response.set_cookie(
        COOKIE,
        token,
        max_age=s.refresh_token_days * 86400,
        httponly=True,
        secure=s.cookie_secure,
        samesite="strict",
        path=COOKIE_PATH,
    )


def _clear_cookie(response: Response) -> None:
    response.delete_cookie(COOKIE, path=COOKIE_PATH)


def _access_token(user: User, session_id: int) -> TokenOut:
    """The token names its session, so revoking a session cuts off its access token at once."""
    minutes = get_settings().access_token_minutes
    token = create_jwt(user.id, "access", minutes, org=user.org_id, sid=session_id)
    return TokenOut(access_token=token, expires_in=minutes * 60)


async def _issue_session(db: AsyncSession, user: User, request: Request, response: Response) -> LoginOut:
    token = new_token()
    now = utcnow()
    session = Session(
        user_id=user.id,
        token_hash=token_hash(token),
        user_agent=(request.headers.get("user-agent") or "")[:300],
        ip=ratelimit.client_ip(request),
        expires_at=now + timedelta(days=get_settings().refresh_token_days),
    )
    db.add(session)
    user.failed_logins = 0
    user.locked_until = None
    user.last_login_at = now
    audit(db, action="auth.login", user=user, entity="user", entity_id=user.id, ip=ratelimit.client_ip(request))
    await db.commit()
    _set_cookie(response, token)
    tok = _access_token(user, session.id)
    return LoginOut(access_token=tok.access_token, expires_in=tok.expires_in)


async def _register_failure(db: AsyncSession, user: User, request: Request) -> None:
    s = get_settings()
    user.failed_logins += 1
    if user.failed_logins >= s.login_max_failures:
        user.locked_until = utcnow() + timedelta(minutes=s.login_lock_minutes)
        user.failed_logins = 0
        audit(db, action="auth.locked", user=user, entity="user", entity_id=user.id, ip=ratelimit.client_ip(request))
    else:
        audit(db, action="auth.login_failed", user=user, entity="user", entity_id=user.id, ip=ratelimit.client_ip(request))
    await db.commit()


def _check_locked(user: User) -> None:
    if user.locked_until and user.locked_until > utcnow():
        raise err(423, "account_locked", retry_after=int((user.locked_until - utcnow()).total_seconds()) + 1)


def _check_status(user: User) -> None:
    if user.status == Status.pending:
        raise err(403, "account_pending")
    if user.status == Status.rejected:
        raise err(403, "account_rejected")
    if user.status != Status.active:
        raise err(403, "account_disabled")


@router.post("/login", response_model=LoginOut)
async def login(body: LoginIn, request: Request, response: Response, db: AsyncSession = Depends(get_db)):
    ratelimit.check(f"login:{ratelimit.client_ip(request)}", limit=20, window_seconds=300)
    user = await db.scalar(select(User).where(User.email == body.email.lower()))
    if user is None:
        verify_password(DUMMY_HASH, body.password)
        raise err(401, "invalid_credentials")
    _check_locked(user)
    if not verify_password(user.password_hash, body.password):
        await _register_failure(db, user, request)
        _check_locked(user)
        raise err(401, "invalid_credentials")
    _check_status(user)
    if user.totp_enabled:
        token = create_jwt(user.id, "mfa", get_settings().mfa_token_minutes)
        return LoginOut(mfa_required=True, mfa_token=token)
    return await _issue_session(db, user, request, response)


@router.post("/login/mfa", response_model=LoginOut)
async def login_mfa(body: MfaLoginIn, request: Request, response: Response, db: AsyncSession = Depends(get_db)):
    ratelimit.check(f"mfa:{ratelimit.client_ip(request)}", limit=20, window_seconds=300)
    data = decode_jwt(body.mfa_token, "mfa")
    if data is None:
        raise err(401, "mfa_expired")
    user = await db.get(User, int(data["sub"]))
    if user is None or not user.totp_enabled or not user.totp_secret_enc:
        raise err(401, "mfa_expired")
    _check_locked(user)
    _check_status(user)
    secret = decrypt_secret(user.totp_secret_enc)
    if not secret or not pyotp.TOTP(secret).verify(body.code.strip(), valid_window=1):
        await _register_failure(db, user, request)
        _check_locked(user)
        raise err(401, "invalid_code")
    return await _issue_session(db, user, request, response)


@router.post("/refresh", response_model=TokenOut)
async def refresh(request: Request, response: Response, db: AsyncSession = Depends(get_db)):
    token = request.cookies.get(COOKIE)
    if not token:
        raise err(401, "no_session")
    session = await db.scalar(select(Session).where(Session.token_hash == token_hash(token)))
    now = utcnow()
    if session is None or session.revoked_at is not None or session.expires_at < now:
        _clear_cookie(response)
        raise err(401, "no_session")
    user = await db.get(User, session.user_id)
    if user is None or user.status != Status.active:
        session.revoked_at = now
        await db.commit()
        _clear_cookie(response)
        raise err(401, "no_session")
    new = new_token()  # rotate: the old cookie value stops working
    session.token_hash = token_hash(new)
    session.last_used_at = now
    await db.commit()
    _set_cookie(response, new)
    return _access_token(user, session.id)


@router.post("/logout", status_code=204)
async def logout(request: Request, response: Response, db: AsyncSession = Depends(get_db)):
    token = request.cookies.get(COOKIE)
    if token:
        session = await db.scalar(select(Session).where(Session.token_hash == token_hash(token)))
        if session and session.revoked_at is None:
            session.revoked_at = utcnow()
            user = await db.get(User, session.user_id)
            audit(db, action="auth.logout", user=user, entity="user", entity_id=session.user_id)
            await db.commit()
    _clear_cookie(response)


@router.post("/register", status_code=201)
async def register(body: RegisterIn, request: Request, db: AsyncSession = Depends(get_db)):
    """Request access to the company. The account stays pending until an Admin approves it."""
    s = get_settings()
    if not s.registration_open:
        raise err(403, "registration_closed")
    ratelimit.check(f"register:{ratelimit.client_ip(request)}", limit=5, window_seconds=3600)
    if problem := password_problem(body.password):
        raise err(422, problem)
    org = await db.scalar(select(Organization).where(Organization.slug == s.default_org_slug))
    if org is None or org.status != "active":
        raise err(503, "org_not_ready")
    email = body.email.lower()
    if await db.scalar(select(User.id).where(User.email == email)):
        raise err(409, "email_taken")
    user = User(
        org_id=org.id,
        email=email,
        password_hash=hash_password(body.password),
        full_name=body.full_name,
        phone=body.phone,
        title=body.title,
        request_note=body.note,
        role=Role.user,
        status=Status.pending,
    )
    db.add(user)
    await db.flush()
    audit(db, action="user.request", user=user, entity="user", entity_id=user.id, ip=ratelimit.client_ip(request))
    await notify_admins(
        db, org.id, "access_request", {"name": user.full_name, "email": email}, link="/admin/users?tab=pending"
    )
    await db.commit()
    return {"status": "pending"}


@router.post("/forgot")
async def forgot(body: ForgotIn, request: Request, db: AsyncSession = Depends(get_db)):
    """Always answers the same way, so it never reveals whether an email has an account."""
    s = get_settings()
    ratelimit.check(f"forgot:{ratelimit.client_ip(request)}", limit=5, window_seconds=3600)
    org = await db.scalar(select(Organization).where(Organization.slug == s.default_org_slug))
    can_email = org is not None and await email_configured(db, org.id)
    user = await db.scalar(select(User).where(User.email == body.email.lower()))
    if user is not None and user.status == Status.active:
        if can_email:
            token = new_token()
            db.add(
                PasswordReset(
                    user_id=user.id,
                    token_hash=token_hash(token),
                    expires_at=utcnow() + timedelta(hours=s.reset_token_hours),
                )
            )
            await db.commit()
            url = f"{s.public_base_url}/reset-password?token={token}"
            await send_email(
                db,
                user.org_id,
                user.email,
                "LEAD ENGINE: password reset",
                f'<p>Reset your password: <a href="{url}">{url}</a></p><p>Valid for {s.reset_token_hours} hours.</p>',
            )
        else:
            await notify_admins(
                db,
                user.org_id,
                "reset_request",
                {"name": user.full_name, "email": user.email, "user_id": user.id},
                link="/admin/users",
            )
        audit(db, action="auth.forgot", user=user, entity="user", entity_id=user.id, ip=ratelimit.client_ip(request))
        await db.commit()
    return {"ok": True, "email_sent": can_email}


async def _valid_reset(db: AsyncSession, token: str) -> PasswordReset | None:
    row = await db.scalar(select(PasswordReset).where(PasswordReset.token_hash == token_hash(token)))
    if row is None or row.used_at is not None or row.expires_at < utcnow():
        return None
    return row


@router.get("/reset/{token}")
async def check_reset(token: str, db: AsyncSession = Depends(get_db)):
    return {"valid": await _valid_reset(db, token) is not None}


@router.post("/reset")
async def do_reset(body: ResetIn, request: Request, db: AsyncSession = Depends(get_db)):
    ratelimit.check(f"reset:{ratelimit.client_ip(request)}", limit=10, window_seconds=3600)
    row = await _valid_reset(db, body.token)
    if row is None:
        raise err(400, "reset_invalid")
    if problem := password_problem(body.password):
        raise err(422, problem)
    user = await db.get(User, row.user_id)
    if user is None or user.status != Status.active:
        raise err(400, "reset_invalid")
    now = utcnow()
    user.password_hash = hash_password(body.password)
    user.must_change_password = False
    user.failed_logins = 0
    user.locked_until = None
    row.used_at = now
    for session in await db.scalars(select(Session).where(Session.user_id == user.id, Session.revoked_at.is_(None))):
        session.revoked_at = now
    audit(db, action="auth.reset", user=user, entity="user", entity_id=user.id, ip=ratelimit.client_ip(request))
    await db.commit()
    return {"ok": True}
