"""The search loop shared by Rafi (Bangladesh) and Zara (the rest of the world).

Maps-style searches go through a chain of tools in the order the company set (rule `search_order`, default
"google_places,apify"): a tool without a key is passed over; one that fails or finds nothing hands the query to
the next. Octoparse tasks and Web Scraper sitemaps are read as feeds every turn. Every outcome is written on the
source (last_result) and in the run log, so a tool that keeps failing shows up in Sentinel's alerts.
"""

from __future__ import annotations

import httpx

from app.agents.base import RunContext
from app.agents.scout_logic import Known, dedupe
from app.core.timeutil import utcnow
from app.db.models import Lead, Source
from app.services import apify, countries, feeds, places
from app.services.crawler import norm_phone
from app.services.keys import get_key
from app.services.leads import add_event, new_ref
from app.services.profile import Profile

FEED_TYPES = ("octoparse_task", "webscraper_sitemap")
DEFAULT_ORDER = "google_places,apify"


def order_of(ctx: RunContext) -> list[str]:
    out = [x.strip() for x in ctx.rules.text("search_order", DEFAULT_ORDER).split(",") if x.strip()]
    return [x for x in out if x in ("google_places", "apify")] or ["google_places", "apify"]


async def available(ctx: RunContext) -> dict[str, str | None]:
    """The tools this company has a key for."""
    out: dict[str, str | None] = {}
    for kind in ("google_places", "apify", "octoparse", "webscraper"):
        key, _cfg = await get_key(ctx.db, ctx.org_id, kind)
        out[kind] = key
    return out


async def maps_places(ctx: RunContext, keys: dict, queries: list[str], *, country: str | None, per_query: int,
                      cap_usd: float, apify_body: dict | None = None) -> tuple[list[dict], str]:
    """Places for the queries from the first tool in the chain that answers with results. (places, tool or why)."""
    tried: list[str] = []
    for tool in order_of(ctx):
        if tool == "google_places":
            if not keys.get("google_places"):
                tried.append("Google Places: no key")
                continue
            found: list[dict] = []
            spent = 0.0
            try:
                for q in queries:
                    if spent + places.PRICE_PER_REQUEST > cap_usd:
                        ctx.log(f"Google Places: budget for this run reached after {len(found)} places", "warning")
                        break
                    rows, n = await places.search(ctx.client, keys["google_places"], q,
                                                  region=(country or None), max_results=per_query)
                    spent += n * places.PRICE_PER_REQUEST
                    found += rows
            except (places.PlacesError, httpx.HTTPError) as exc:
                ctx.log(f"Google Places failed: {exc or type(exc).__name__}; trying the next tool", "warning")
                tried.append(f"Google Places: {exc or type(exc).__name__}")
                ctx.add_cost(spent)
                continue
            ctx.add_cost(spent)
            if found:
                ctx.log(f"Google Places: {len(found)} places for {len(queries)} searches (about ${spent:.3f})")
                return found, "google_places"
            tried.append("Google Places: nothing found")
            ctx.log("Google Places found nothing; trying the next tool")
        elif tool == "apify":
            if not keys.get("apify"):
                tried.append("Apify: no key")
                continue
            body = dict(apify_body or {"searchStringsArray": queries, "maxCrawledPlacesPerSearch": per_query,
                                       "language": "en", "skipClosedPlaces": True})
            if country and "countryCode" not in body:
                body["countryCode"] = country.lower()
            try:
                items = await apify.run_actor(ctx.client, keys["apify"], apify.MAPS, body, cap_usd)
            except (apify.ApifyError, httpx.HTTPError) as exc:
                ctx.log(f"Apify Google Maps failed: {exc or type(exc).__name__}; trying the next tool", "warning")
                tried.append(f"Apify: {exc or type(exc).__name__}")
                continue
            if items:
                ctx.log(f"Apify Google Maps: {len(items)} places (cost cap ${cap_usd:.2f})")
                return items, "apify"
            tried.append("Apify: nothing found")
    why = "; ".join(tried) or "no search tool has a key"
    ctx.log(f"No search tool answered: {why}", "warning")
    return [], why


async def run_feeds(ctx: RunContext, keys: dict, sources: list[Source], prof: Profile) -> tuple[list[dict], list]:
    """New rows from the Octoparse tasks and Web Scraper sitemaps. Returns (candidates, steps to run after the
    leads are saved), so Octoparse rows are marked exported only once they are stored."""
    candidates: list[dict] = []
    after: list = []
    for s in sources:
        if not s.active:
            continue
        country = (s.country or "BD").upper()
        try:
            if s.type == "octoparse_task":
                if not keys.get("octoparse"):
                    s.last_result = "no Octoparse key"
                    continue
                rows = await feeds.octo_new_rows(ctx.client, keys["octoparse"], s.value)
                got = feeds.rows_to_leads(rows, source="octoparse", source_url=f"octoparse:{s.value}",
                                          country=country, prof=prof)
                candidates += got
                if rows:
                    async def _mark(task=s.value):
                        await feeds.octo_mark_exported(ctx.client, keys["octoparse"], task)
                    after.append(_mark)
                if (s.options or {}).get("start"):
                    try:
                        await feeds.octo_start(ctx.client, keys["octoparse"], s.value)
                    except feeds.FeedError as exc:
                        ctx.log(f"Octoparse task {s.value}: cloud run not started ({exc})", "warning")
                s.last_result = f"Octoparse: {len(rows)} new rows, {len(got)} possible customers"
            elif s.type == "webscraper_sitemap":
                if not keys.get("webscraper"):
                    s.last_result = "no Web Scraper token"
                    continue
                job = await feeds.ws_latest_finished(ctx.client, keys["webscraper"], s.value)
                seen = int((s.options or {}).get("last_job_id") or 0)
                rows: list[dict] = []
                if job and int(job.get("id") or 0) > seen:
                    rows = await feeds.ws_rows(ctx.client, keys["webscraper"], int(job["id"]))
                    s.options = {**(s.options or {}), "last_job_id": int(job["id"])}
                got = feeds.rows_to_leads(rows, source="webscraper", source_url=f"webscraper:{s.value}",
                                          country=country, prof=prof)
                candidates += got
                if (s.options or {}).get("start"):
                    try:
                        await feeds.ws_start(ctx.client, keys["webscraper"], s.value, (s.options or {}).get("start_urls"))
                    except (feeds.FeedError, ValueError) as exc:
                        ctx.log(f"Web Scraper sitemap {s.value}: new job not started ({exc})", "warning")
                s.last_result = f"Web Scraper: {len(rows)} new rows, {len(got)} possible customers"
            else:
                continue
            s.last_run_at = utcnow()
            ctx.log(f"{s.last_result} ({s.type} {s.value})")
        except (feeds.FeedError, httpx.HTTPError) as exc:
            s.last_result = f"failed: {exc or type(exc).__name__}"
            ctx.log(f"{s.type} {s.value}: {s.last_result}", "warning")
    return candidates, after


def _phone(raw: str | None, country: str | None) -> str | None:
    if countries.region(country) == "bd":
        return norm_phone(raw) or None
    return countries.intl_phone(raw, country) or norm_phone(raw) or None


async def add_leads(ctx: RunContext, candidates: list[dict], known: Known, agent: str) -> list[Lead]:
    """The new ones among the candidates, saved as leads (stage new) with a "captured" event."""
    new = dedupe(candidates, known)
    now = utcnow()
    out = []
    for c in new:
        country = (c.get("country") or "").upper() or None
        lead = Lead(
            org_id=ctx.org_id, ref=new_ref(), stage="new", dedupe_key=c["dedupe_key"][:1000],
            source=c.get("source"), source_url=c.get("source_url") or None, signal_type=c.get("signal_type"),
            signal_count=c.get("signal_count") or 1, post_text=c.get("post_text"),
            institution_name=str(c.get("institution_name") or "")[:500] or "(no name)",
            institution_type=c.get("institution_type") or None, country=country,
            city=c.get("city") or None, website=c.get("website") or None,
            email=(str(c.get("email") or "").lower() or None), phone=_phone(c.get("phone"), country),
            whatsapp=_phone(c.get("whatsapp"), country), fb_page_url=c.get("fb_page_url") or None,
            captured_at=now,
        )
        ctx.db.add(lead)
        await ctx.db.flush()
        add_event(ctx.db, lead, "captured", actor="agent", agent=agent,
                  data={"source": lead.source, "signal": lead.signal_type})
        out.append(lead)
    return out
