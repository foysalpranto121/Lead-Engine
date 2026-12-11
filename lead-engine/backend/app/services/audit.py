from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import AuditLog, User


def audit(
    db: AsyncSession,
    *,
    action: str,
    user: User | None = None,
    org_id: int | None = None,
    entity: str | None = None,
    entity_id: int | str | None = None,
    before: dict | None = None,
    after: dict | None = None,
    ip: str | None = None,
) -> None:
    """Adds an audit row to the session; the caller commits it together with the change."""
    db.add(
        AuditLog(
            org_id=org_id if org_id is not None else (user.org_id if user else None),
            user_id=user.id if user else None,
            action=action,
            entity=entity,
            entity_id=str(entity_id) if entity_id is not None else None,
            before=before,
            after=after,
            ip=ip,
        )
    )


def diff(obj, fields: list[str], new: dict) -> tuple[dict, dict]:
    """Before/after of only the fields that change."""
    before, after = {}, {}
    for f in fields:
        if f in new and getattr(obj, f) != new[f]:
            before[f], after[f] = getattr(obj, f), new[f]
    return before, after
