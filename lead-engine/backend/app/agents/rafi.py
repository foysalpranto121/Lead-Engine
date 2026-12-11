"""Rafi, Lead Scout (floor 1): Bangladesh. Google Maps (Google Places first, then Apify: the search chain),
Facebook pages and search, bdjobs, and the company's Octoparse / Web Scraper feeds for Bangladesh. Leads abroad are
Zara's. The n8n "01 Lead Collector".

A dry run reads the Apify usage (free) and shows the plan: which searches would run and what they would cost.
Only a live run starts paid Apify actors, each with a hard cost cap, and adds the new leads.
"""

import re
from urllib.parse import quote

import httpx
from sqlalchemy import select

from app.agents import search_chain
from app.agents.base import RunContext
from app.agents.scout_logic import (
    Known,
    add_fb_info,
    add_maps_info_to_jobs,
    fb_pages_to_read,
    new_fb_pages,
    normalize_fb_search,
    normalize_maps,
    parse_bdjobs,
    plan_sources,
)
from app.core.timeutil import utcnow
from app.db.models import Lead, Source
from app.services import apify
from app.services.crawler import get_page, html_to_text
from app.services.keys import get_key
from app.services.profile import profile_of

_PLAN_KEYS = ("note", "allowance", "monthly", "used", "maps_queries", "fb_queries", "job_queries", "jobs_max",
              "pages_budget", "caps", "estimate_usd", "waiting")


async def known_leads(ctx: RunContext) -> Known:
    rows = await ctx.db.execute(
        select(Lead.dedupe_key, Lead.fb_page_url, Lead.institution_name).where(Lead.org_id == ctx.org_id))
    return Known([{"dedupe_key": k, "fb_page_url": fb, "institution_name": n} for k, fb, n in rows])


async def read_job_board(ctx: RunContext, query: str) -> list[str]:
    """The bdjobs search page as text lines. A bot-protection page is left alone, never worked around."""
    url = f"https://www.bdjobs.com/h/jobs?txtsearch={quote(query)}"
    page = await get_page(ctx.client, url)
    if not page["html"]:
        ctx.log(f'bdjobs "{query}": not read ({page["error"]})', "warning")
        return []
    return [s.strip() for s in html_to_text(page["html"]).split("\n") if s.strip()]


async def _actor(ctx: RunContext, token: str, actor: str, body: dict, cap: float, what: str) -> list[dict] | None:
    try:
        items = await apify.run_actor(ctx.client, token, actor, body, cap)
    except (apify.ApifyError, httpx.HTTPError) as exc:
        ctx.log(f"{what} failed: {exc or type(exc).__name__}", "error")
        ctx.run.error = f"{what} failed"
        return None
    ctx.log(f"{what}: {len(items)} results (cost cap ${cap:.2f})")
    return items


async def run(ctx: RunContext) -> None:
    db, rules = ctx.db, ctx.rules
    prof = profile_of(ctx.org, rules)
    # Bangladesh only: a source with another country is Zara's
    rows = [s for s in await db.scalars(select(Source).where(Source.org_id == ctx.org_id))
            if (s.country or "BD").upper() == "BD"]
    keys = await search_chain.available(ctx)
    sources = [{"id": s.id, "type": s.type, "value": s.value, "active": s.active, "last_run_at": s.last_run_at}
               for s in rows]
    token, _cfg = await get_key(db, ctx.org_id, "apify")
    usage = None
    if token:
        try:
            usage = await apify.limits(ctx.client, token)
        except (apify.ApifyError, httpx.HTTPError) as exc:
            ctx.log(f"Apify usage could not be read: {exc or type(exc).__name__}", "warning")
    elif keys.get("google_places"):
        ctx.log("No Apify token: Google Maps searches go to Google Places; Facebook is skipped")
    else:
        ctx.log("No Apify token and no Google Places key: Google Maps and Facebook are skipped", "warning")
    now = utcnow()
    plan = plan_sources(sources, rules, usage, now)
    if not token and not keys.get("google_places"):
        plan.update(maps_queries=[], fb_queries=[], maps=[], fbs=[], estimate_usd=0.0)
    elif not token:
        plan.update(fb_queries=[], fbs=[])
    feed_rows = [s for s in rows if s.type in search_chain.FEED_TYPES and s.active]
    ctx.plan(**{k: plan[k] for k in _PLAN_KEYS})
    ctx.log(plan["note"])
    n_maps, n_fbs, n_jobs = len(plan["maps_queries"]), len(plan["fb_queries"]), len(plan["job_queries"])
    ctx.count(items_in=n_maps + n_fbs + n_jobs)

    if ctx.dry:
        ctx.summary(
            f"Dry run: would search {n_maps} Google Maps queries (tools in order: "
            f"{', '.join(t for t in search_chain.order_of(ctx) if keys.get(t)) or 'none with a key'}), {n_fbs} "
            f"Facebook searches, {n_jobs} bdjobs searches and {len(feed_rows)} feeds. Estimated cost "
            f"${plan['estimate_usd']:.2f} (allowed for this run ${plan['allowance']:.2f}).")
        return

    known = await known_leads(ctx)
    candidates: list[dict] = []
    picked = {s["id"] for s in sources if s["id"] in set(plan["maps"]) | set(plan["fbs"])}

    # 1. Google Maps, then the Facebook pages of the new places
    if plan["maps_queries"]:
        places, via = await search_chain.maps_places(
            ctx, keys, plan["maps_queries"], country=plan["maps_country"] or "BD",
            per_query=int(plan["maps_body"].get("maxCrawledPlacesPerSearch") or 20), cap_usd=plan["caps"]["maps"],
            apify_body=plan["maps_body"])
        if places:
            maps_leads = normalize_maps(places, prof)
            ctx.log(f"Google Maps: {len(maps_leads)} of {len(places)} places look like possible customers")
            urls, cap = fb_pages_to_read(maps_leads, known, rules, plan["pages_budget"])
            if urls and token:
                pages = await _actor(ctx, token, apify.FB_PAGES, {"startUrls": [{"url": u} for u in urls]}, cap,
                                     "Facebook pages")
                maps_leads = add_fb_info(maps_leads, pages or [])
            candidates += maps_leads

    # 2. bdjobs: possible customers that are hiring (a buying signal)
    jobs: list[dict] = []
    for q in plan["job_queries"]:
        jobs += parse_bdjobs(await read_job_board(ctx, q), q, known, prof)
    if jobs:
        new_qs = list(dict.fromkeys(j["maps_query"] for j in jobs if j["is_new"]))
        looked: set[str] | None = None
        places: list[dict] = []
        if new_qs and rules.on("jobs_maps_lookup"):
            qs = new_qs[: plan["jobs_max"]]
            looked = {q.lower() for q in qs}
            if qs and token:
                body = {"searchStringsArray": qs, "maxCrawledPlacesPerSearch": 1, "language": "en", "skipClosedPlaces": True}
                if plan["maps_country"]:
                    body["countryCode"] = plan["maps_country"]
                cap = round(max(0.5, len(qs) * apify.PRICE["place"] * 1.3 + 0.01), 3)
                places = await _actor(ctx, token, apify.MAPS, body, cap, "Google Maps (job posts)") or []
            if len(new_qs) > len(qs):
                ctx.log(f"{len(new_qs) - len(qs)} hiring institutions wait for a later run (budget)")
        candidates += add_maps_info_to_jobs(jobs, places, looked)

    # 3. Facebook page search: possible customers that have only a Facebook page
    if token and plan["fb_queries"]:
        results = await _actor(ctx, token, apify.FB_SEARCH, plan["fbs_body"], plan["caps"]["fbs"], "Facebook search")
        if results:
            found = new_fb_pages(results, known, prof)
            ctx.log(f"Facebook search: {len(found)} new pages of possible customers")
            if found:
                cap = round(max(0.02, len(found) * apify.PRICE["fb_page"] * 1.3 + 0.01), 3)
                pages = await _actor(ctx, token, apify.FB_PAGES, {"startUrls": [{"url": f["url"]} for f in found]}, cap,
                                     "Facebook pages (search)")
                candidates += normalize_fb_search(found, pages or [], prof)

    # 4. The company's own scraping tools (Octoparse tasks, Web Scraper sitemaps)
    feed_cands, after = await search_chain.run_feeds(ctx, keys, feed_rows, profile_of(ctx.org, rules))
    candidates += feed_cands

    # Rotation: the searches that ran now wait search_repeat_days.
    for s in rows:
        if s.id in picked:
            s.last_run_at = now

    new = await search_chain.add_leads(ctx, candidates, known, "rafi")
    await ctx.commit()
    for step in after:  # Octoparse rows are marked exported only now that they are saved
        try:
            await step()
        except Exception as exc:  # noqa: BLE001 - a feed's bookkeeping must not undo the saved leads
            ctx.log(f"feed bookkeeping failed: {exc}", "warning")
    ctx.count(items_out=len(new))

    # What it really cost: the month's Apify usage before and after.
    if token and plan["used"] is not None and (plan["maps_queries"] or plan["fb_queries"] or jobs):  # Apify
        try:
            after = await apify.limits(ctx.client, token)
            spent = float((after.get("current") or {}).get("monthlyUsageUsd") or 0) - float(plan["used"])
            if spent > 0:
                ctx.add_cost(spent)
        except (apify.ApifyError, httpx.HTTPError, ValueError):
            pass
    by_source: dict[str, int] = {}
    for c in new:
        by_source[c.source or "?"] = by_source.get(c.source or "?", 0) + 1
    detail = ", ".join(f"{n} from {re.sub('_', ' ', s)}" for s, n in by_source.items())
    ctx.summary(f"{len(new)} new leads{' (' + detail + ')' if detail else ''}; {len(candidates) - len(new)} already known. "
                f"Apify cost ${ctx.run.cost_usd:.2f}.")
    await ctx.commit()
