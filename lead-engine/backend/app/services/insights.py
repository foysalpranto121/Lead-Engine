"""Command Center numbers: today's work, the stages, a 30-day trend, sources and recent activity.

Days are counted in Dhaka time. Everything is limited to the leads the person may see."""

from collections import Counter
from datetime import UTC, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import case, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.timeutil import utcnow
from app.db.models import Lead, LeadEvent, User
from app.services.lead_query import visible
from app.services.leads import PARKED, STAGES

DHAKA = ZoneInfo("Asia/Dhaka")
QUALIFIED_OR_LATER = ("qualified", "approval", "contacted", "replied", "meeting", "won")
TREND_DAYS = 30


async def overview(db: AsyncSession, user: User) -> dict:
    where = visible(user)
    now = utcnow()
    today = now.astimezone(DHAKA).replace(hour=0, minute=0, second=0, microsecond=0)
    today_utc = today.astimezone(UTC)
    week_utc = (today - timedelta(days=6)).astimezone(UTC)
    trend_start = today - timedelta(days=TREND_DAYS - 1)

    stage_counts = dict((await db.execute(select(Lead.stage, func.count()).where(*where).group_by(Lead.stage))).all())

    async def count(*conds) -> int:
        return await db.scalar(select(func.count()).select_from(Lead).where(*where, *conds)) or 0

    kpis = {
        "total": sum(stage_counts.values()),
        "new_today": await count(Lead.captured_at >= today_utc),
        "new_week": await count(Lead.captured_at >= week_utc),
        "qualified": stage_counts.get("qualified", 0),
        "approval": stage_counts.get("approval", 0),
        "contacted": await count(Lead.stage.in_(("contacted", "replied", "meeting", "won"))),
        "replied": await count(Lead.stage.in_(("replied", "meeting", "won"))),
        "hot": await count(Lead.intent_label == "Hot", Lead.stage.not_in(PARKED)),
        "meetings": stage_counts.get("meeting", 0),
        "won": stage_counts.get("won", 0),
        "needs_check": stage_counts.get("needs_check", 0),
    }

    # 30-day trend, bucketed by Dhaka day.
    days = [(trend_start + timedelta(days=i)).date() for i in range(TREND_DAYS)]
    since = trend_start.astimezone(UTC)
    new_by_day = Counter(
        d.astimezone(DHAKA).date()
        for d in await db.scalars(select(Lead.captured_at).where(*where, Lead.captured_at >= since))
    )
    qual_by_day = Counter(
        d.astimezone(DHAKA).date()
        for d in await db.scalars(select(Lead.qualified_at).where(*where, Lead.qualified_at >= since))
    )
    trend = [{"day": d.isoformat(), "new": new_by_day.get(d, 0), "qualified": qual_by_day.get(d, 0)} for d in days]

    qualified_case = func.sum(case((Lead.stage.in_(QUALIFIED_OR_LATER), 1), else_=0))
    sources = [
        {"source": s or "", "total": total, "qualified": int(q or 0)}
        for s, total, q in (
            await db.execute(
                select(Lead.source, func.count(), qualified_case).where(*where).group_by(Lead.source)
                .order_by(func.count().desc())
            )
        ).all()
    ]
    types = [
        {"type": t or "", "total": total}
        for t, total in (
            await db.execute(
                select(Lead.institution_type, func.count()).where(*where).group_by(Lead.institution_type)
                .order_by(func.count().desc())
            )
        ).all()
    ]

    events = (
        await db.execute(
            select(LeadEvent, Lead.institution_name, User.full_name)
            .join(Lead, Lead.id == LeadEvent.lead_id)
            .outerjoin(User, User.id == LeadEvent.user_id)
            .where(*where)
            .order_by(LeadEvent.created_at.desc(), LeadEvent.id.desc())
            .limit(12)
        )
    ).all()
    activity = [
        {
            "id": e.id, "kind": e.kind, "actor": e.actor, "agent": e.agent, "user_name": name, "data": e.data,
            "created_at": e.created_at, "lead_id": e.lead_id, "lead_name": lead_name,
        }
        for e, lead_name, name in events
    ]

    return {
        "kpis": kpis,
        "stages": [{"stage": s, "count": stage_counts.get(s, 0)} for s in STAGES],
        "trend": trend,
        "sources": sources,
        "types": types,
        "activity": activity,
    }
