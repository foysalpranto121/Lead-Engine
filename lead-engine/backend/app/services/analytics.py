"""The Insights page and Farhan's weekly report: funnel, the path from message to meeting, sources, sequence steps,
templates, reply kinds, when replies come, where leads are, what it all cost and how each agent did.

Days and hours are counted in Dhaka time. `scope` limits the leads (a person sees their own; Farhan sees all)."""

from collections import Counter, defaultdict
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import case, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.timeutil import utcnow
from app.db.models import AgentRun, AiCall, Lead, LeadEvent, Message, Reply

DHAKA = ZoneInfo("Asia/Dhaka")
QUALIFIED_OR_LATER = ("qualified", "approval", "contacted", "replied", "meeting", "won")
INTEREST = ("Interested", "Question")


def period(days: int, now: datetime | None = None) -> tuple[datetime, datetime]:
    """The last `days` whole Dhaka days up to now."""
    now = now or utcnow()
    start = now.astimezone(DHAKA).replace(hour=0, minute=0, second=0, microsecond=0) - timedelta(days=days - 1)
    return start.astimezone(ZoneInfo("UTC")), now


async def deep(db: AsyncSession, org_id: int, scope: list, since: datetime, until: datetime) -> dict:
    lead_ids = select(Lead.id).where(*scope)

    async def leads_where(*conds) -> int:
        return await db.scalar(select(func.count()).select_from(Lead).where(*scope, *conds)) or 0

    sent_rows = (await db.execute(
        select(Message.lead_id, Message.channel, Message.kind, Message.step, Message.template_ref, Message.sent_at)
        .where(Message.org_id == org_id, Message.status == "sent", Message.lead_id.in_(lead_ids))
        .order_by(Message.sent_at))).all()
    reply_rows = (await db.execute(
        select(Reply.lead_id, Reply.category, Reply.received_at, Reply.channel)
        .where(Reply.org_id == org_id, Reply.lead_id.in_(lead_ids)).order_by(Reply.received_at))).all()
    stage_events = (await db.execute(
        select(LeadEvent.lead_id, LeadEvent.data).where(
            LeadEvent.org_id == org_id, LeadEvent.kind == "stage_changed", LeadEvent.created_at >= since,
            LeadEvent.created_at <= until, LeadEvent.lead_id.in_(lead_ids)))).all()
    reached = defaultdict(set)
    for lead_id, data in stage_events:
        reached[(data or {}).get("to")].add(lead_id)

    in_period = [r for r in sent_rows if r.sent_at and since <= r.sent_at <= until]
    replies_in = [r for r in reply_rows if since <= r.received_at <= until]
    contacted = {r.lead_id for r in in_period}
    replied = {r.lead_id for r in replies_in}
    interested = {r.lead_id for r in replies_in if r.category in INTEREST}
    funnel = {
        "captured": await leads_where(Lead.captured_at >= since, Lead.captured_at <= until),
        "qualified": await leads_where(Lead.qualified_at >= since, Lead.qualified_at <= until),
        "contacted": len(contacted),
        "replied": len(replied),
        "interested": len(interested),
        "meeting": len(reached.get("meeting", set())),
        "won": len(reached.get("won", set())),
    }
    # The path narrows at each step: only leads that took the step before are counted.
    path_replied = (replied & contacted) if contacted else replied
    path_interested = interested & path_replied
    pathway = {
        "sent": len(contacted),
        "replied": len(path_replied),
        "interested": len(path_interested),
        "meeting": len(reached.get("meeting", set()) & (path_interested or path_replied)),
    }

    # Each first reply goes to the last message sent to that lead before it: which step and template drew it.
    by_lead = defaultdict(list)
    for r in sent_rows:
        by_lead[r.lead_id].append(r)
    first_reply = {}
    for r in reply_rows:
        first_reply.setdefault(r.lead_id, r.received_at)
    steps: dict[int, dict] = defaultdict(lambda: {"sent": 0, "replied": 0})
    templates: dict[str, dict] = defaultdict(lambda: {"sent": 0, "replied": 0})
    for r in sent_rows:
        if r.channel != "email" or r.kind not in ("first", "followup"):
            continue
        step = r.step if r.kind == "followup" else 0
        steps[step]["sent"] += 1
        templates[r.template_ref or "—"]["sent"] += 1
    for lead_id, at in first_reply.items():
        before = [m for m in by_lead.get(lead_id, []) if m.sent_at and m.sent_at <= at and m.channel == "email"
                  and m.kind in ("first", "followup")]
        if before:
            last = before[-1]
            steps[last.step if last.kind == "followup" else 0]["replied"] += 1
            templates[last.template_ref or "—"]["replied"] += 1

    heat = [[0] * 24 for _ in range(7)]  # Monday first
    for r in reply_rows:
        local = r.received_at.astimezone(DHAKA)
        heat[local.weekday()][local.hour] += 1

    categories = Counter(r.category or "unread" for r in replies_in)
    channels = Counter(r.channel for r in in_period)

    source_rows = (await db.execute(
        select(Lead.source, func.count(), func.sum(case((Lead.stage.in_(QUALIFIED_OR_LATER), 1), else_=0)))
        .where(*scope).group_by(Lead.source).order_by(func.count().desc()))).all()
    replied_by_source = Counter()
    contacted_by_source = Counter()
    sent_leads = {r.lead_id for r in sent_rows}
    for source, lead_id in (await db.execute(select(Lead.source, Lead.id).where(*scope))).all():
        if lead_id in sent_leads:
            contacted_by_source[source or ""] += 1
        if lead_id in first_reply:
            replied_by_source[source or ""] += 1
    sources = [{"source": s or "", "leads": n, "qualified": int(q or 0), "contacted": contacted_by_source[s or ""],
                "replied": replied_by_source[s or ""]} for s, n, q in source_rows]

    city_rows = (await db.execute(
        select(Lead.city, func.count(), func.sum(case((Lead.stage.in_(QUALIFIED_OR_LATER), 1), else_=0)))
        .where(*scope, func.coalesce(Lead.city, "") != "").group_by(Lead.city).order_by(func.count().desc())
        .limit(15))).all()
    cities = [{"city": c, "leads": n, "qualified": int(q or 0)} for c, n, q in city_rows]

    ai_cost = float(await db.scalar(select(func.sum(AiCall.cost_usd)).where(
        AiCall.org_id == org_id, AiCall.created_at >= since, AiCall.created_at <= until)) or 0.0)
    run_rows = (await db.execute(
        select(AgentRun.agent, func.count(), func.sum(case((AgentRun.status == "error", 1), else_=0)),
               func.sum(AgentRun.items_out), func.sum(AgentRun.cost_usd))
        .where(AgentRun.org_id == org_id, AgentRun.started_at >= since, AgentRun.started_at <= until,
               AgentRun.mode == "live").group_by(AgentRun.agent))).all()
    agents = [{"agent": a, "runs": n, "errors": int(e or 0), "items": int(i or 0), "cost_usd": round(float(c or 0), 4)}
              for a, n, e, i, c in run_rows]
    run_cost = sum(a["cost_usd"] for a in agents)
    total_cost = max(run_cost, ai_cost)
    return {
        "since": since, "until": until, "funnel": funnel, "pathway": pathway,
        "steps": [{"step": k, **v} for k, v in sorted(steps.items())],
        "templates": sorted(({"template": k, **v} for k, v in templates.items()), key=lambda t: -t["sent"]),
        "heatmap": heat, "categories": dict(categories), "channels": dict(channels), "sources": sources,
        "cities": cities, "agents": sorted(agents, key=lambda a: -a["runs"]),
        "cost": {"ai_usd": round(ai_cost, 4), "total_usd": round(total_cost, 4),
                 "per_qualified": round(total_cost / funnel["qualified"], 4) if funnel["qualified"] else None},
    }
