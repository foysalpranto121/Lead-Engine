from fastapi import APIRouter, Depends, Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import ratelimit
from app.core.deps import err, require
from app.core.security import decrypt_secret, encrypt_secret, secret_hint
from app.core.timeutil import utcnow
from app.db.models import Integration, User
from app.db.session import get_db
from app.schemas import IntegrationIn, IntegrationOut
from app.services.audit import audit
from app.services.integrations import KINDS, IntegrationKind, run_test

router = APIRouter(prefix="/integrations", tags=["integrations"])


def _out(kind: IntegrationKind, row: Integration | None) -> IntegrationOut:
    return IntegrationOut(
        kind=kind.kind,
        group=kind.group,
        phase=kind.phase,
        available=kind.available,
        secret_label=kind.secret_label,
        config_fields=[{"key": f.key, "kind": f.kind} for f in kind.config_fields],
        docs_url=kind.docs_url,
        configured=bool(row and row.secret_enc),
        secret_hint=row.secret_hint if row else None,
        config=row.config if row else {},
        status=row.status if row else None,
        last_test_at=row.last_test_at if row else None,
        last_test_message=row.last_test_message if row else None,
        updated_at=row.updated_at if row else None,
    )


def _kind(kind: str) -> IntegrationKind:
    found = KINDS.get(kind)
    if found is None:
        raise err(404, "not_found")
    if not found.available:
        raise err(409, "not_available_yet")
    return found


async def _row(db: AsyncSession, org_id: int, kind: str) -> Integration | None:
    return await db.scalar(select(Integration).where(Integration.org_id == org_id, Integration.kind == kind))


@router.get("", response_model=list[IntegrationOut])
async def list_integrations(user: User = Depends(require("integrations.read")), db: AsyncSession = Depends(get_db)):
    rows = {r.kind: r for r in await db.scalars(select(Integration).where(Integration.org_id == user.org_id))}
    return [_out(k, rows.get(k.kind)) for k in KINDS.values()]


@router.put("/{kind}", response_model=IntegrationOut)
async def set_integration(
    kind: str, body: IntegrationIn, request: Request,
    user: User = Depends(require("integrations.manage")), db: AsyncSession = Depends(get_db),
):
    k = _kind(kind)
    row = await _row(db, user.org_id, kind)
    if row is None:
        if not body.secret:
            raise err(422, "secret_required")
        row = Integration(org_id=user.org_id, kind=kind, config={})
        db.add(row)
    changed = []
    if body.secret:
        secret = body.secret.strip()
        row.secret_enc = encrypt_secret(secret)
        row.secret_hint = secret_hint(secret)
        changed.append("secret")
    if body.config is not None:
        allowed = {f.key for f in k.config_fields}
        clean = {key: value.strip() for key, value in body.config.items() if key in allowed}
        if clean != (row.config or {}):
            row.config = clean
            changed.append("config")
    if changed:
        row.status = "untested"
        row.last_test_message = None
        row.updated_by_id = user.id
        row.updated_at = utcnow()
        # Never log the secret itself, only which parts changed and the hint.
        audit(db, action="integration.set", user=user, entity="integration", entity_id=kind,
              after={"changed": changed, "hint": row.secret_hint}, ip=ratelimit.client_ip(request))
    await db.commit()
    return _out(k, row)


@router.delete("/{kind}", status_code=204)
async def delete_integration(
    kind: str, request: Request,
    user: User = Depends(require("integrations.manage")), db: AsyncSession = Depends(get_db),
):
    _kind(kind)
    row = await _row(db, user.org_id, kind)
    if row is None:
        raise err(404, "not_found")
    await db.delete(row)
    audit(db, action="integration.delete", user=user, entity="integration", entity_id=kind,
          ip=ratelimit.client_ip(request))
    await db.commit()


@router.post("/{kind}/test", response_model=IntegrationOut)
async def test_integration(
    kind: str, request: Request,
    user: User = Depends(require("integrations.manage")), db: AsyncSession = Depends(get_db),
):
    k = _kind(kind)
    ratelimit.check(f"itest:{user.org_id}:{kind}", limit=10, window_seconds=300)
    row = await _row(db, user.org_id, kind)
    secret = decrypt_secret(row.secret_enc) if row and row.secret_enc else None
    if row is None or not secret:
        raise err(409, "not_configured")
    result = await run_test(kind, secret, row.config or {})
    row.status = "ok" if result.ok else "error"
    row.last_test_at = utcnow()
    row.last_test_message = result.message[:300]
    audit(db, action="integration.test", user=user, entity="integration", entity_id=kind,
          after={"ok": result.ok, "message": row.last_test_message}, ip=ratelimit.client_ip(request))
    await db.commit()
    return _out(k, row)
