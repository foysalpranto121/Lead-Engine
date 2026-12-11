"""Sentinel, Ops Guard (basement): hourly health check. The n8n "07 Alerts".

Checks the AI models, OpenRouter credit, Apify and Hunter limits (all free, read-only calls), stuck leads,
failed sends, a quiet collector, the day's AI spend and agents whose last run failed. A problem is reported
when it is new, when its level changes, again after alert_repeat_hours while it lasts, and once more as
"resolved". Alerts go to the admins' notifications, and to Telegram in a live run.
"""

from datetime import timedelta

import httpx
from sqlalchemy import func, select

from app.agents.base import RunContext
from app.core.timeutil import utcnow
from app.db.models import Agent, AgentRun, Alert, Call, Lead, LeadResearch, Message, Reply
from app.services.profile import agent_name
from app.services import ai, apify, hunter, outreach, telegram
from app.services.keys import get_key
from app.services.notify import notify_admins

ICON = {"critical": "🔴", "warning": "🟠", "resolved": "🟢"}


class Checks:
    def __init__(self) -> None:
        self.issues: dict[str, dict] = {}
        self.unknown: set[str] = set()

    def add(self, key: str, level: str, title: str, detail: str = "", **data) -> None:
        self.issues[key] = {"key": key, "level": level, "title": title, "detail": detail, "data": data}


async def check_services(ctx: RunContext, c: Checks) -> None:
    rules, client = ctx.rules, ctx.client
    # 1. The AI models in use are still offered by OpenRouter
    try:
        models = await ai.catalog(client, max_age=600)
    except (httpx.HTTPError, ValueError) as exc:
        models = {}
        c.add("openrouter_down", "warning", "Could not reach OpenRouter", f"{type(exc).__name__}")
    if models:
        in_use = {ai.route(rules, t).model for t in ("score",)}
        fallback = ai.route(rules, "score").fallback
        for m in sorted(in_use):
            if m not in models:
                ok_fb = bool(fallback and fallback in models)
                c.add("ai_model", "warning" if ok_fb else "critical", f'AI model "{m}" is no longer on OpenRouter',
                      "The fallback model answers for now. Choose another model on the Models page." if ok_fb
                      else "The fallback is gone too, so every AI step fails. Choose models on the Models page.",
                      model=m)
        if fallback and fallback not in models:
            c.add("ai_fallback", "warning", f'The fallback AI model "{fallback}" is no longer on OpenRouter',
                  "Choose another fallback on the Models page.", model=fallback)
    else:
        c.unknown |= {"ai_model", "ai_fallback"}

    # 2. OpenRouter credit
    key, _ = await get_key(ctx.db, ctx.org_id, "openrouter")
    if key:
        try:
            r = await client.get(f"{ai.API}/credits", headers={"Authorization": f"Bearer {key}"},
                                 timeout=httpx.Timeout(20.0))
            if r.status_code == 200:
                d = r.json().get("data") or {}
                left = float(d.get("total_credits") or 0) - float(d.get("total_usage") or 0)
                ctx.plan(openrouter_credit=round(left, 2))
                floor = rules.num("alert_openrouter_min_usd", 1)
                if left < floor:
                    c.add("openrouter_credit", "critical" if left < floor / 4 else "warning",
                          f"OpenRouter credit is low: ${left:.2f} left",
                          "Top up at openrouter.ai/settings/credits. When it reaches zero every AI step fails.",
                          left=round(left, 2))
            else:
                c.add("openrouter_key", "critical", "OpenRouter rejected the API key", f"HTTP {r.status_code}")
                c.unknown.add("openrouter_credit")
        except (httpx.HTTPError, ValueError):
            c.unknown.add("openrouter_credit")
    else:
        c.unknown |= {"openrouter_credit", "openrouter_key"}

    # 3. Apify monthly credit
    token, _ = await get_key(ctx.db, ctx.org_id, "apify")
    if token:
        try:
            d = await apify.limits(client, token)
            used = float((d.get("current") or {}).get("monthlyUsageUsd") or 0)
            cap = float((d.get("limits") or {}).get("maxMonthlyUsageUsd") or 0)
            ctx.plan(apify_used=round(used, 2), apify_limit=cap)
            if cap > 0 and used / cap >= 0.75:
                pct = round(used / cap * 100)
                ends = str((d.get("monthlyUsageCycle") or {}).get("endAt") or "")[:10]
                c.add("apify", "critical" if used / cap >= 0.9 else "warning",
                      f"Apify credit {pct}% used (${used:.2f} of ${cap:.2f})",
                      f"It resets on {ends}. To save credit lower maps_max_per_query or fb_max_pages, "
                      "or set fb_enrich / jobs_maps_lookup to no.", pct=pct, used=round(used, 2), cap=cap)
        except (apify.ApifyError, httpx.HTTPError, ValueError) as exc:
            c.add("apify_key", "warning", "Apify did not answer or rejected the token", str(exc))
            c.unknown.add("apify")
    else:
        c.unknown |= {"apify", "apify_key"}

    # 4. Hunter searches left
    hkey, _ = await get_key(ctx.db, ctx.org_id, "hunter")
    if hkey and rules.on("hunter_enabled"):
        try:
            d = await hunter.account(client, hkey)
            s = (d.get("requests") or {}).get("searches") or {}
            left = int(s.get("available") or 0) - int(s.get("used") or 0)
            ctx.plan(hunter_left=left)
            if left <= 5:
                c.add("hunter", "warning", f"Hunter: {left} searches left this month",
                      f"It resets on {d.get('reset_date') or '?'}. settings > hunter_enabled = no stops using it.",
                      left=left)
        except (hunter.HunterError, httpx.HTTPError, ValueError):
            c.unknown.add("hunter")
    else:
        c.unknown.add("hunter")


async def check_data(ctx: RunContext, c: Checks) -> None:
    db, rules, org_id = ctx.db, ctx.rules, ctx.org_id
    now = utcnow()
    agents = {a.code: a for a in await db.scalars(select(Agent).where(Agent.org_id == org_id))}

    def on(code: str) -> bool:
        a = agents.get(code)
        return bool(a and a.mode != "off")

    failed = await db.scalar(select(func.count()).select_from(LeadResearch).where(
        LeadResearch.org_id == org_id, LeadResearch.scored_at.is_(None), LeadResearch.score_attempts > 0,
        LeadResearch.last_error.is_not(None))) or 0
    if failed:
        c.add("lead_errors", "warning", f"{failed} lead(s): the AI step failed",
              f"{agent_name(ctx.org, 'mithila')} tries each lead up to 3 times, then moves it to Needs check.", count=failed)

    send_failed = await db.scalar(select(func.count()).select_from(Lead).where(
        Lead.org_id == org_id, Lead.delivery_status.ilike("%failed%"), Lead.updated_at >= now - timedelta(hours=24))) or 0
    if send_failed:
        c.add("send_failed", "warning", f"{send_failed} message(s) failed to send in the last 24 hours", count=send_failed)

    waiting = await db.scalar(select(func.count()).select_from(Lead).where(Lead.org_id == org_id, Lead.stage == "new")) or 0
    if waiting and on("mithila"):
        last = await db.scalar(select(func.max(AgentRun.finished_at)).where(
            AgentRun.org_id == org_id, AgentRun.agent == "mithila", AgentRun.status == "ok", AgentRun.items_out > 0))
        hours = rules.num("alert_stall_hours", 3)
        started = agents["mithila"].updated_at
        since = last or started
        if since and now - since > timedelta(hours=hours):
            c.add("processor_stalled", "warning",
                  f"{waiting} new lead(s) waiting, none scored for {round((now - since).total_seconds() / 3600)} hours",
                  f"Look at {agent_name(ctx.org, 'mithila')}'s and {agent_name(ctx.org, 'tanvir')}'s last runs in the Agent Tower.", count=waiting)

    if on("rafi"):
        last_captured = await db.scalar(select(func.max(Lead.captured_at)).where(Lead.org_id == org_id))
        days = rules.num("alert_collector_days", 3)
        if last_captured and now - last_captured > timedelta(days=days):
            n = (now - last_captured).days
            c.add("collector_quiet", "warning", f"No new leads for {n} days",
                  "The sources may only return places that are already known: add new areas on the Sources page.",
                  days=n)

    approved = await db.scalar(select(func.count()).select_from(Message).where(
        Message.org_id == org_id, Message.channel == "email", Message.status == "approved")) or 0
    if approved:
        sender = await outreach.sender_of(db, org_id, rules)
        if not sender.ok:
            c.add("no_sender", "warning", f"{approved} approved email(s) cannot be sent",
                  "API keys > Brevo has no sender email. It must be an address verified in Brevo.", count=approved)
        elif not on("imran"):
            c.add("sender_off", "warning", f"{approved} approved email(s) wait: {agent_name(ctx.org, 'imran')} is off",
                  f"Switch {agent_name(ctx.org, 'imran')} on in the Agent Tower (or run once) to send them.", count=approved)

    hours = rules.num("alert_reply_hours", 4)
    hot = await db.scalar(select(func.count()).select_from(Reply).where(
        Reply.org_id == org_id, Reply.hot.is_(True), Reply.status.in_(("new", "read")),
        Reply.received_at <= now - timedelta(hours=hours))) or 0
    if hot:
        c.add("hot_waiting", "critical", f"{hot} hot repl{'y' if hot == 1 else 'ies'} not answered for {hours:g}+ hours",
              "Open the Inbox: someone interested is waiting for an answer.", count=hot, hours=hours)

    two_days = (now + timedelta(hours=6) - timedelta(days=2)).date()  # dates are Dhaka days
    open_calls = await db.scalar(select(func.count()).select_from(Call).where(
        Call.org_id == org_id, (Call.outcome.is_(None)) | (Call.outcome == ""), Call.date < two_days)) or 0
    if open_calls:
        c.add("calls_open", "warning", f"{open_calls} call(s) older than 2 days have no outcome",
              "Fill in the outcome on the Calls page, otherwise these leads are not followed up.", count=open_calls)

    budget = rules.num("ai_daily_budget_usd", ai.DEFAULT_DAILY_BUDGET)
    spent = await ai.spent_since(db, org_id, ai.day_start(now))
    ctx.plan(ai_spent_today=round(spent, 4), ai_budget=budget)
    if budget > 0 and spent >= 0.8 * budget:
        c.add("ai_budget", "critical" if spent >= budget else "warning",
              f"AI spend today ${spent:.2f} of ${budget:.2f}",
              "At 100% the agents stop calling AI until midnight (Dhaka). Raise ai_daily_budget_usd on the Models page.",
              spent=round(spent, 2), budget=budget)

    for code, a in agents.items():
        if code != "sentinel" and a.mode != "off" and a.last_status == "error":
            c.add(f"agent_{code}", "warning", f"{code.title()}'s last run failed",
                  (a.last_summary or "")[:300], agent=code)


def _message(rows: list[dict]) -> str:
    when = (utcnow() + timedelta(hours=6)).strftime("%Y-%m-%d %H:%M")
    body = "\n\n".join(f"{ICON.get(r['level'], '•')} {r['title']}{' (still open)' if r['state'] == 'still open' else ''}"
                       + (f"\n{r['detail']}" if r.get("detail") else "") for r in rows)
    return f"LEAD ENGINE health check ({when} Dhaka)\n\n{body}"


async def run(ctx: RunContext) -> None:
    c = Checks()
    await check_services(ctx, c)
    await check_data(ctx, c)
    now = utcnow()
    repeat = timedelta(hours=ctx.rules.num("alert_repeat_hours", 12))
    open_rows = {a.key: a for a in await ctx.db.scalars(
        select(Alert).where(Alert.org_id == ctx.org_id, Alert.status == "open"))}
    to_send: list[dict] = []
    for key, i in c.issues.items():
        prev = open_rows.get(key)
        if prev is None or prev.level != i["level"] or not prev.last_sent_at or now - prev.last_sent_at > repeat:
            to_send.append({**i, "state": "still open" if prev else "new"})
    resolved = [a for k, a in open_rows.items() if k not in c.issues and k not in c.unknown]
    to_send += [{"key": a.key, "level": "resolved", "title": a.title, "detail": "Back to normal.", "state": "resolved",
                 "data": a.data or {}} for a in resolved]
    ctx.plan(issues=list(c.issues.values()), resolved=[a.key for a in resolved], unknown=sorted(c.unknown))
    ctx.count(items_in=len(c.issues), items_out=len(to_send))
    names = "; ".join(i["title"] for i in c.issues.values())

    if ctx.dry:
        ctx.summary((f"Dry run: {len(c.issues)} problem(s): {names}." if c.issues else "Dry run: all checks passed.")
                    + (f" Would report {len(to_send)}." if to_send else ""))
        return

    sent_keys = {r["key"] for r in to_send}
    for key, i in c.issues.items():
        row = open_rows.get(key)
        if row is None:
            row = Alert(org_id=ctx.org_id, key=key, level=i["level"], title=i["title"], detail=i["detail"],
                        data=i["data"], first_seen_at=now, last_seen_at=now, count=1)
            ctx.db.add(row)
        else:
            row.level, row.title, row.detail, row.data = i["level"], i["title"], i["detail"], i["data"]
            row.last_seen_at, row.count = now, (row.count or 0) + 1
        if key in sent_keys:
            row.last_sent_at = now
    for a in resolved:
        a.status, a.resolved_at = "resolved", now
    for r in to_send:
        await notify_admins(ctx.db, ctx.org_id, "alert",
                            {"key": r["key"], "level": r["level"], "title": r["title"], "state": r["state"],
                             **(r.get("data") or {})}, link="/tower?agent=sentinel")
    if to_send:
        token, cfg = await get_key(ctx.db, ctx.org_id, "telegram")
        chat = str((cfg or {}).get("chat_id") or "").strip()
        if token and chat:
            try:
                ok = await telegram.send(ctx.client, token, chat, _message(to_send))
                ctx.log("Telegram: sent" if ok else "Telegram: not accepted", "info" if ok else "warning")
            except httpx.HTTPError as exc:
                ctx.log(f"Telegram failed: {type(exc).__name__}", "warning")
        else:
            ctx.log("Telegram is not set up (bot token and chat id): alerts are in the app only")
    ctx.summary((f"{len(c.issues)} problem(s): {names}." if c.issues else "All checks passed.")
                + (f" Reported {len(to_send)}." if to_send else ""))
    await ctx.commit()
