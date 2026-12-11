"""Zara, Global Scout (floor 1A): leads outside Bangladesh, in any country the company names.

Her searches are the sources of type "global_query" with a country ("dental clinic in Dubai", AE), taken in turn
(search_repeat_days, like Rafi's) and run through the search chain: Google Places first, then Apify, each with
this run's budget (rule global_budget_usd). She also reads the Octoparse tasks and Web Scraper sitemaps marked
with a foreign country. New leads keep their country, so their phone numbers, language, send hours and email
rules follow it. A dry run only shows the plan and the cost.
"""

from __future__ import annotations

import math
from collections import defaultdict

from sqlalchemy import select

from app.agents import search_chain
from app.agents.base import RunContext
from app.agents.rafi import known_leads
from app.agents.scout_logic import normalize_maps
from app.core.timeutil import utcnow
from app.db.models import Source
from app.services import apify, countries, places
from app.services.profile import profile_of


def _foreign(s: Source) -> bool:
    return bool(s.country) and (s.country or "").upper() != "BD"


async def due_queries(db, org_id: int, rules) -> tuple[list[Source], list[Source]]:
    """(searches due, feeds): the foreign ones only."""
    rows = [s for s in await db.scalars(select(Source).where(Source.org_id == org_id)) if s.active]
    repeat = rules.num("search_repeat_days", 30) * 86400
    now = utcnow().timestamp()
    queries = sorted(
        [s for s in rows if s.type == "global_query" and _foreign(s)
         and (s.last_run_at is None or now - s.last_run_at.timestamp() >= repeat)],
        key=lambda s: s.last_run_at.timestamp() if s.last_run_at else 0,
    )
    feeds_ = [s for s in rows if s.type in search_chain.FEED_TYPES and _foreign(s)]
    return queries, feeds_


async def queue_size(db, org_id: int, rules) -> int:
    q, f = await due_queries(db, org_id, rules)
    return len(q) + len(f)


async def run(ctx: RunContext) -> None:
    rules = ctx.rules
    prof = profile_of(ctx.org, rules)
    keys = await search_chain.available(ctx)
    queries, feed_rows = await due_queries(ctx.db, ctx.org_id, rules)
    per_run = max(1, rules.int("global_per_run", 5))
    per_query = max(1, min(60, rules.int("global_max_places", 20)))
    budget = max(0.05, rules.num("global_budget_usd", 1.0))
    picked = queries[:per_run]
    tools = [t for t in search_chain.order_of(ctx) if keys.get(t)]
    by_country: dict[str, list[Source]] = defaultdict(list)
    for s in picked:
        by_country[(s.country or "").upper()].append(s)
    if tools and tools[0] == "google_places":
        est = sum(math.ceil(per_query / 20) for _ in picked) * places.PRICE_PER_REQUEST
    else:
        est = len(picked) * per_query * apify.PRICE["place"]
    ctx.plan(tools=tools, budget_usd=budget, estimate_usd=round(min(est, budget), 3),
             searches=[{"id": s.id, "query": s.value, "country": s.country, "name": countries.name(s.country)}
                       for s in picked],
             waiting=len(queries) - len(picked), feeds=[{"id": s.id, "type": s.type, "value": s.value,
                                                          "country": s.country} for s in feed_rows])
    ctx.count(items_in=len(picked) + len(feed_rows))
    if not picked and not feed_rows:
        ctx.summary("Nothing to search: no foreign search is due. Add searches with a country on the Sources page.")
        return
    if ctx.dry:
        ctx.summary(f"Dry run: would run {len(picked)} searches in {len(by_country)} countries with "
                    f"{', '.join(tools) or 'no tool (no key set)'} (about ${min(est, budget):.2f}) and read "
                    f"{len(feed_rows)} feeds.")
        return
    if picked and not tools:
        ctx.log("No Google Places key and no Apify token: searches wait", "warning")

    known = await known_leads(ctx)
    candidates: list[dict] = []
    left = budget
    now = utcnow()
    for country, srcs in by_country.items():
        if not tools or left <= 0.01:
            break
        found, via = await search_chain.maps_places(
            ctx, keys, [s.value for s in srcs], country=country, per_query=per_query,
            cap_usd=max(0.02, left / max(1, len(by_country))),
            apify_body={"searchStringsArray": [s.value for s in srcs], "maxCrawledPlacesPerSearch": per_query,
                        "language": "en", "skipClosedPlaces": True, "countryCode": country.lower()})
        left = budget - ctx.run.cost_usd
        got = normalize_maps(found, prof)
        for c in got:
            c["country"] = (c.get("country") or country).upper()
            c["source"] = "google_places" if via == "google_places" else "google_maps"
        candidates += got
        for s in srcs:
            s.last_run_at = now
            s.last_result = f"{via}: {len(found)} places, {len(got)} possible customers" if found else f"none: {via}"
        ctx.log(f"{countries.name(country)}: {len(got)} possible customers from {len(found)} places")

    feed_cands, after = await search_chain.run_feeds(ctx, keys, feed_rows, prof)
    candidates += feed_cands
    new = await search_chain.add_leads(ctx, candidates, known, "zara")
    ctx.count(items_out=len(new))
    await ctx.commit()
    for step in after:
        try:
            await step()
        except Exception as exc:  # noqa: BLE001 - a feed's bookkeeping must not undo the saved leads
            ctx.log(f"feed bookkeeping failed: {exc}", "warning")
    where = sorted({lead.country or "?" for lead in new})
    ctx.summary(f"{len(new)} new leads abroad" + (f" ({', '.join(where)})" if where else "")
                + f"; {len(candidates) - len(new)} already known. Cost ${ctx.run.cost_usd:.2f}.")
    await ctx.commit()
