"""Maya, Chief of Staff (penthouse): every morning she sends the team a short briefing (in the app): what came in
over the last 24 hours and what waits now. Free: numbers only, no AI. Her chat (tools, with the asking person's
rights) is on the Penthouse page.

A dry run shows the numbers without sending them.
"""

from zoneinfo import ZoneInfo

from sqlalchemy import select

from app.agents.base import RunContext, next_dhaka_hour
from app.core.rbac import Status
from app.core.timeutil import utcnow
from app.db.models import Lead, User
from app.services.briefing import briefing
from app.services.notify import notify_user

MORNING = (6, 11)  # the briefing goes out between 6:00 and 11:00 in Dhaka


async def run(ctx: RunContext) -> None:
    numbers = await briefing(ctx.db, [Lead.org_id == ctx.org_id], ctx.org_id)
    ctx.plan(**numbers)
    ctx.next_run_at = next_dhaka_hour(8)
    hour = utcnow().astimezone(ZoneInfo("Asia/Dhaka")).hour
    line = (f"{numbers['found']} found, {numbers['qualified']} qualified, {numbers['approvals']} waiting for approval, "
            f"{numbers['hot']} hot replies, {numbers['calls']} calls today")
    if ctx.dry:
        ctx.summary(f"Dry run: the briefing would say: {line}.")
        return
    if not MORNING[0] <= hour < MORNING[1]:
        ctx.summary(f"The briefing goes out in the morning (6:00-11:00 Dhaka); next at 8:00. Now: {line}.")
        return
    users = list(await ctx.db.scalars(select(User).where(User.org_id == ctx.org_id, User.status == Status.active)))
    for u in users:
        notify_user(ctx.db, u, "briefing", numbers, link="/")
    ctx.count(items_out=len(users))
    await ctx.commit()
    ctx.summary(f"Morning briefing sent to {len(users)} people: {line}.")
