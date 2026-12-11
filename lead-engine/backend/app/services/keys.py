"""The decrypted API key of a company's integration. Only agents call this; the key never leaves the server."""

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import decrypt_secret
from app.db.models import Integration


async def get_key(db: AsyncSession, org_id: int, kind: str) -> tuple[str | None, dict]:
    row = await db.scalar(select(Integration).where(Integration.org_id == org_id, Integration.kind == kind))
    if row is None or not row.secret_enc:
        return None, (row.config if row else {}) or {}
    return decrypt_secret(row.secret_enc), row.config or {}
