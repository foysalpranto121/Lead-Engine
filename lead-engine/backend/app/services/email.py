"""Transactional email (password reset, approval). Uses the company's Brevo key when one is set up;
otherwise sending is skipped and the caller falls back to in-app notifications."""

import logging

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import decrypt_secret
from app.db.models import Integration

log = logging.getLogger(__name__)


async def _brevo(db: AsyncSession, org_id: int) -> tuple[str, dict] | None:
    row = await db.scalar(select(Integration).where(Integration.org_id == org_id, Integration.kind == "brevo"))
    if row is None or not row.secret_enc or not row.config.get("sender_email") or row.status != "ok":
        return None
    secret = decrypt_secret(row.secret_enc)
    return (secret, row.config) if secret else None


async def email_configured(db: AsyncSession, org_id: int) -> bool:
    return await _brevo(db, org_id) is not None


async def send_email(db: AsyncSession, org_id: int, to: str, subject: str, html: str) -> bool:
    found = await _brevo(db, org_id)
    if found is None:
        return False
    secret, config = found
    body = {
        "sender": {"email": config["sender_email"], "name": config.get("sender_name") or "LEAD ENGINE"},
        "to": [{"email": to}],
        "subject": subject,
        "htmlContent": html,
    }
    try:
        async with httpx.AsyncClient(timeout=15) as client:
            r = await client.post("https://api.brevo.com/v3/smtp/email", json=body, headers={"api-key": secret})
        if r.status_code >= 300:
            log.warning("brevo send failed: HTTP %s", r.status_code)
            return False
        return True
    except httpx.HTTPError as exc:
        log.warning("brevo send failed: %s", type(exc).__name__)
        return False
