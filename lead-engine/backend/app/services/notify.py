from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.rbac import Role, Status
from app.db.models import Notification, User


async def notify_admins(db: AsyncSession, org_id: int, kind: str, data: dict, link: str | None = None) -> None:
    admins = await db.scalars(
        select(User).where(User.org_id == org_id, User.role == Role.admin, User.status == Status.active)
    )
    for admin in admins:
        db.add(Notification(org_id=org_id, user_id=admin.id, kind=kind, data=data, link=link))


def notify_user(db: AsyncSession, user: User, kind: str, data: dict, link: str | None = None) -> None:
    db.add(Notification(org_id=user.org_id, user_id=user.id, kind=kind, data=data, link=link))
