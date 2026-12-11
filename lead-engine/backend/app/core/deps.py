from fastapi import Depends, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.rbac import Role, Status, permissions_for
from app.core.security import decode_jwt
from app.core.timeutil import utcnow
from app.db.models import Organization, Session, User
from app.db.session import get_db

_bearer = HTTPBearer(auto_error=False)


def err(status: int, code: str, **extra) -> HTTPException:
    """Errors carry a code; the frontend turns it into Bengali or English text."""
    return HTTPException(status, {"code": code, **extra})


def needs_2fa_setup(user: User) -> bool:
    return (
        get_settings().enforce_admin_2fa
        and (user.role == Role.admin or user.is_platform_owner)
        and not user.totp_enabled
    )


async def get_current_user(
    request: Request,
    creds: HTTPAuthorizationCredentials | None = Depends(_bearer),
    db: AsyncSession = Depends(get_db),
) -> User:
    """Any logged-in, active user, even one who still has to change password or set up 2FA.

    The token's session must still be live: signing a device out takes effect at once,
    not when its access token runs out. The session id is kept on request.state.
    """
    if creds is None:
        raise err(401, "not_authenticated")
    data = decode_jwt(creds.credentials, "access")
    if data is None or not isinstance(data.get("sid"), int):
        raise err(401, "token_invalid")
    session = await db.get(Session, data["sid"])
    if (
        session is None
        or session.user_id != int(data["sub"])
        or session.revoked_at is not None
        or session.expires_at < utcnow()
    ):
        raise err(401, "token_invalid")
    request.state.session_id = session.id
    user = await db.get(User, int(data["sub"]))
    if user is None or user.status != Status.active:
        raise err(401, "token_invalid")
    org = await db.get(Organization, user.org_id)
    if org is None or (org.status != "active" and not user.is_platform_owner):
        raise err(403, "org_inactive")
    return user


async def get_active_user(user: User = Depends(get_current_user)) -> User:
    """A user who has finished the security steps and may use the app."""
    if user.must_change_password:
        raise err(403, "password_change_required")
    if needs_2fa_setup(user):
        raise err(403, "2fa_required")
    return user


def has_perm(user: User, perm: str) -> bool:
    return perm in permissions_for(user.role, user.is_platform_owner)


def require(*perms: str):
    async def dependency(user: User = Depends(get_active_user)) -> User:
        if not all(has_perm(user, p) for p in perms):
            raise err(403, "forbidden")
        return user

    return dependency
