"""The morning briefing: the last 24 hours and what waits now (Maya shows it on the Command Center)."""

from datetime import timedelta

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.timeutil import utcnow
from app.db.models import Agent, Call, Lead, Message, Reply
from app.services import analytics


async def briefing(db: AsyncSession, scope: list, org_id: int) -> dict:
    """The last 24 hours and what waits now, for the leads in `scope` (a person's own, or the company's)."""
    since = utcnow() - timedelta(hours=24)
    lead_ids = select(Lead.id).where(*scope)

    async def n(stmt) -> int:
        return await db.scalar(stmt) or 0

    out = {
        "found": await n(select(func.count()).select_from(Lead).where(*scope, Lead.captured_at >= since)),
        "qualified": await n(select(func.count()).select_from(Lead).where(*scope, Lead.qualified_at >= since)),
        "sent": await n(select(func.count()).select_from(Message).where(
            Message.org_id == org_id, Message.status == "sent", Message.sent_at >= since, Message.lead_id.in_(lead_ids))),
        "replies": await n(select(func.count()).select_from(Reply).where(
            Reply.org_id == org_id, Reply.received_at >= since, Reply.lead_id.in_(lead_ids))),
        "hot": await n(select(func.count()).select_from(Reply).where(
            Reply.org_id == org_id, Reply.hot.is_(True), Reply.status.in_(("new", "read")), Reply.lead_id.in_(lead_ids))),
        "approvals": await n(select(func.count(func.distinct(Message.lead_id))).where(
            Message.org_id == org_id, Message.status == "draft", Message.lead_id.in_(lead_ids))),
        "calls": await n(select(func.count()).select_from(Call).where(
            Call.org_id == org_id, Call.date == analytics.period(1)[0].astimezone(analytics.DHAKA).date(),
            or_(Call.outcome.is_(None), Call.outcome == ""), Call.lead_id.in_(lead_ids))),
        "errors": await n(select(func.count()).select_from(Agent).where(
            Agent.org_id == org_id, Agent.mode != "off", Agent.last_status == "error")),
    }
    return out
