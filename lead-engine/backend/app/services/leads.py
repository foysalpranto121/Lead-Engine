"""Lead stages, timeline events and the small rules every part of the app shares."""

import re
import secrets
import time
from datetime import datetime
from urllib.parse import urlsplit

from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Lead, LeadEvent, User

# Kanban order: the working flow first, then the leads parked for now.
STAGES: tuple[str, ...] = (
    "new", "needs_check", "qualified", "approval", "contacted", "replied", "meeting", "won", "lost", "nurture", "cold",
)
PARKED = {"lost", "nurture", "cold"}

# The old Sheet's status words. Export writes these back, so a round trip keeps the column as it was.
STATUS_LABEL = {
    "new": "New", "needs_check": "Needs check", "qualified": "Qualified", "approval": "Approval",
    "contacted": "Contacted", "replied": "Replied", "meeting": "Meeting", "won": "Won", "lost": "Lost",
    "nurture": "Nurture", "cold": "Cold",
}
_STATUS_ALIASES = {
    "new": "new", "processing": "new",
    "needs check": "needs_check", "needs_check": "needs_check", "error": "needs_check", "needs attention": "needs_check",
    "qualified": "qualified",
    "approval": "approval", "pending approval": "approval", "approved": "approval",
    "contacted": "contacted", "sent": "contacted", "delivered": "contacted", "follow-up": "contacted",
    "followup": "contacted", "follow up": "contacted", "follow-up 1": "contacted", "follow-up 2": "contacted",
    "replied": "replied", "reply": "replied", "interested": "replied",
    "meeting": "meeting", "demo": "meeting",
    "won": "won", "customer": "won", "closed won": "won",
    "lost": "lost", "not interested": "lost", "unsubscribed": "lost", "bounced": "lost", "skipped": "lost",
    "closed lost": "lost",
    "nurture": "nurture", "cold": "cold",
}


def stage_from_status(raw: str | None) -> tuple[str, bool]:
    """(stage, known). An empty status is a new lead; an unknown word also becomes new, and the caller warns."""
    if raw is None or not str(raw).strip():
        return "new", True
    stage = _STATUS_ALIASES.get(re.sub(r"\s+", " ", str(raw).strip().lower()))
    return (stage, True) if stage else ("new", False)


def domain_of(url: str | None) -> str | None:
    if not url:
        return None
    u = url.strip().lower()
    if "://" not in u:
        u = "http://" + u
    host = urlsplit(u).hostname or ""
    host = host.removeprefix("www.")
    # Facebook/Google pages are not the institution's own site, so they don't identify it.
    if not host or "." not in host or host.endswith(("facebook.com", "google.com", "goo.gl", "fb.com")):
        return None
    return host


def dedupe_key_for(website: str | None, name: str | None, city: str | None) -> str | None:
    """Same rule as the n8n collector: the website's domain, else the name (and city) in plain lower case."""
    domain = domain_of(website)
    if domain:
        return domain
    text = " ".join(p for p in (name, city) if p)
    text = re.sub(r"[^\w\s]", " ", text.lower())
    text = re.sub(r"\s+", " ", text).strip()
    return text[:300] or None


def new_ref() -> str:
    """Like the Sheet's ids (LMX3F6CXQO70): L + time in base 36 + random tail."""
    n = int(time.time() * 1000)
    chars = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"
    out = ""
    while n:
        n, r = divmod(n, 36)
        out = chars[r] + out
    return "L" + out + "".join(secrets.choice(chars) for _ in range(4))


def add_event(
    db: AsyncSession,
    lead: Lead,
    kind: str,
    *,
    actor: str = "user",
    user: User | None = None,
    agent: str | None = None,
    data: dict | None = None,
    at: datetime | None = None,
) -> LeadEvent:
    """The lead must already have its id (flush first when it is new)."""
    event = LeadEvent(
        org_id=lead.org_id, lead_id=lead.id, kind=kind, actor=actor, user_id=user.id if user else None,
        agent=agent, data=data or {},
    )
    if at is not None:
        event.created_at = at
    db.add(event)
    return event
