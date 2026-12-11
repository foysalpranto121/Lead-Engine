from datetime import timedelta

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import ratelimit
from app.core.config import get_settings
from app.core.deps import err, has_perm, require
from app.core.rbac import Role, Status
from app.core.security import new_token, token_hash
from app.core.timeutil import utcnow
from app.db.models import PasswordReset, Session, User
from app.db.session import get_db
from app.schemas import ApproveIn, RejectIn, ResetLinkOut, UserOut, UserUpdateIn
from app.services.audit import audit
from app.services.notify import notify_user

router = APIRouter(prefix="/users", tags=["users"])


async def _org_user(db: AsyncSession, actor: User, user_id: int) -> User:
    """Only users of the actor's own company exist for the actor (others look like 404)."""
    target = await db.get(User, user_id)
    if target is None or target.org_id != actor.org_id:
        raise err(404, "not_found")
    return target


def _protect(actor: User, target: User) -> None:
    if target.id == actor.id:
        raise err(403, "cannot_change_self")
    if target.is_org_owner or target.is_platform_owner:
        raise err(403, "owner_protected")


async def _check_supervisor(db: AsyncSession, actor: User, supervisor_id: int | None) -> None:
    if supervisor_id is None:
        return
    sup = await db.get(User, supervisor_id)
    if sup is None or sup.org_id != actor.org_id or sup.status != Status.active or sup.role not in (
        Role.supervisor,
        Role.admin,
    ):
        raise err(422, "invalid_supervisor")


@router.get("", response_model=list[UserOut])
async def list_users(
    status: str | None = Query(default=None),
    q: str | None = Query(default=None, max_length=100),
    actor: User = Depends(require("users.read")),
    db: AsyncSession = Depends(get_db),
):
    stmt = select(User).where(User.org_id == actor.org_id)
    if not has_perm(actor, "users.manage"):  # supervisor: self + own team
        stmt = stmt.where(or_(User.id == actor.id, User.supervisor_id == actor.id))
    if status:
        stmt = stmt.where(User.status == status)
    if q:
        like = f"%{q.lower()}%"
        stmt = stmt.where(or_(User.email.like(like), User.full_name.ilike(like)))
    rows = await db.scalars(stmt.order_by(User.status.desc(), User.created_at.desc()))
    return [UserOut.of(u) for u in rows]


@router.post("/{user_id}/approve", response_model=UserOut)
async def approve(
    user_id: int, body: ApproveIn, request: Request,
    actor: User = Depends(require("users.manage")), db: AsyncSession = Depends(get_db),
):
    target = await _org_user(db, actor, user_id)
    if target.status not in (Status.pending, Status.rejected):
        raise err(409, "not_pending")
    await _check_supervisor(db, actor, body.supervisor_id)
    target.status = Status.active
    target.role = body.role
    target.supervisor_id = body.supervisor_id
    target.approved_by_id = actor.id
    target.approved_at = utcnow()
    audit(db, action="user.approve", user=actor, entity="user", entity_id=target.id,
          after={"role": body.role, "email": target.email}, ip=ratelimit.client_ip(request))
    notify_user(db, target, "welcome", {"role": body.role}, link="/")
    await db.commit()
    return UserOut.of(target)


@router.post("/{user_id}/reject", response_model=UserOut)
async def reject(
    user_id: int, body: RejectIn, request: Request,
    actor: User = Depends(require("users.manage")), db: AsyncSession = Depends(get_db),
):
    target = await _org_user(db, actor, user_id)
    if target.status != Status.pending:
        raise err(409, "not_pending")
    target.status = Status.rejected
    audit(db, action="user.reject", user=actor, entity="user", entity_id=target.id,
          after={"email": target.email, "reason": body.reason}, ip=ratelimit.client_ip(request))
    await db.commit()
    return UserOut.of(target)


@router.patch("/{user_id}", response_model=UserOut)
async def update_user(
    user_id: int, body: UserUpdateIn, request: Request,
    actor: User = Depends(require("users.manage")), db: AsyncSession = Depends(get_db),
):
    target = await _org_user(db, actor, user_id)
    before, after = {}, {}
    if body.role is not None and body.role != target.role:
        _protect(actor, target)
        before["role"], after["role"] = target.role, body.role
        target.role = body.role
    if body.clear_supervisor or body.supervisor_id is not None:
        new_sup = None if body.clear_supervisor else body.supervisor_id
        if new_sup == target.id:
            raise err(422, "invalid_supervisor")
        await _check_supervisor(db, actor, new_sup)
        if new_sup != target.supervisor_id:
            before["supervisor_id"], after["supervisor_id"] = target.supervisor_id, new_sup
            target.supervisor_id = new_sup
    for field in ("title", "department"):
        value = getattr(body, field)
        if value is not None and value != getattr(target, field):
            before[field], after[field] = getattr(target, field), value
            setattr(target, field, value)
    if after:
        audit(db, action="user.update", user=actor, entity="user", entity_id=target.id,
              before=before, after=after, ip=ratelimit.client_ip(request))
    await db.commit()
    return UserOut.of(target)


@router.post("/{user_id}/deactivate", response_model=UserOut)
async def deactivate(
    user_id: int, request: Request,
    actor: User = Depends(require("users.manage")), db: AsyncSession = Depends(get_db),
):
    target = await _org_user(db, actor, user_id)
    _protect(actor, target)
    if target.status != Status.active:
        raise err(409, "not_active")
    target.status = Status.disabled
    now = utcnow()
    for s in await db.scalars(select(Session).where(Session.user_id == target.id, Session.revoked_at.is_(None))):
        s.revoked_at = now
    audit(db, action="user.deactivate", user=actor, entity="user", entity_id=target.id,
          after={"email": target.email}, ip=ratelimit.client_ip(request))
    await db.commit()
    return UserOut.of(target)


@router.post("/{user_id}/reactivate", response_model=UserOut)
async def reactivate(
    user_id: int, request: Request,
    actor: User = Depends(require("users.manage")), db: AsyncSession = Depends(get_db),
):
    target = await _org_user(db, actor, user_id)
    if target.status != Status.disabled:
        raise err(409, "not_disabled")
    target.status = Status.active
    audit(db, action="user.reactivate", user=actor, entity="user", entity_id=target.id,
          after={"email": target.email}, ip=ratelimit.client_ip(request))
    await db.commit()
    return UserOut.of(target)


@router.post("/{user_id}/reset-link", response_model=ResetLinkOut)
async def reset_link(
    user_id: int, request: Request,
    actor: User = Depends(require("users.manage")), db: AsyncSession = Depends(get_db),
):
    """For when email is not set up: the Admin copies this one-time link and sends it to the person."""
    target = await _org_user(db, actor, user_id)
    _protect(actor, target)
    if target.status != Status.active:
        raise err(409, "not_active")
    s = get_settings()
    token = new_token()
    expires = utcnow() + timedelta(hours=s.reset_token_hours)
    db.add(PasswordReset(user_id=target.id, token_hash=token_hash(token), expires_at=expires, created_by_id=actor.id))
    audit(db, action="user.reset_link", user=actor, entity="user", entity_id=target.id,
          after={"email": target.email}, ip=ratelimit.client_ip(request))
    await db.commit()
    return ResetLinkOut(url=f"{s.public_base_url}/reset-password?token={token}", expires_at=expires)
