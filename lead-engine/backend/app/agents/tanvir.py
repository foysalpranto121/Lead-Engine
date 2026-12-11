"""Tanvir, Investigator (floor 3): reads each new lead's website (contact, management, people and about pages),
finds emails (with a mail-server check), phones and Facebook / LinkedIn links. Free: no paid service is used.
The n8n "02 Lead Processor" website step and the old fetcher."""

import asyncio

from sqlalchemy import select

from app.agents.base import RunContext
from app.agents.qualify_logic import website_url_of
from app.db.models import Lead, LeadResearch
from app.services.crawler import read_site
from app.services.leads import add_event
from app.services.profile import agent_name, profile_of

READ_AT_ONCE = 3


async def queue(ctx: RunContext, limit: int) -> list[Lead]:
    stmt = (
        select(Lead)
        .outerjoin(LeadResearch, LeadResearch.lead_id == Lead.id)
        .where(Lead.org_id == ctx.org_id, Lead.stage == "new", LeadResearch.id.is_(None))
        .order_by(Lead.captured_at, Lead.id)
        .limit(limit)
    )
    return list(await ctx.db.scalars(stmt))


async def run(ctx: RunContext) -> None:
    batch = int(ctx.cfg("batch_size", ctx.rules.int("batch_size", 10)))
    pages = max(1, min(8, ctx.rules.int("site_pages", 4)))
    leads = await queue(ctx, batch)
    systems_rx = profile_of(ctx.org, ctx.rules).system_pattern()
    ctx.count(items_in=len(leads))
    targets = []
    for lead in leads:
        url, fb = website_url_of({"website": lead.website, "fb_page_url": lead.fb_page_url})
        targets.append((lead, url, fb))
    ctx.plan(leads=[{"id": lead.id, "name": lead.institution_name, "website": url or None} for lead, url, _ in targets])
    with_site = sum(1 for _, url, _ in targets if url)
    if not leads:
        ctx.summary("Nothing waiting: every new lead has been read.")
        return
    if ctx.dry:
        ctx.summary(f"Dry run: would read {with_site} websites (up to {pages} pages each); "
                    f"{len(leads) - with_site} leads have no website. Free: no paid service.")
        return

    sem = asyncio.Semaphore(READ_AT_ONCE)

    async def read(url: str) -> dict:
        async with sem:
            return await read_site(ctx.client, url, pages, systems_rx)

    sites = await asyncio.gather(*(read(url) if url else asyncio.sleep(0, {"ok": False, "error": "no website"})
                                   for _, url, _ in targets))
    ok = 0
    for (lead, url, fb), site in zip(targets, sites, strict=True):
        if fb and not lead.fb_page_url:
            lead.fb_page_url = fb
        if not url and lead.website:  # a Facebook link in the website column is not a website
            lead.website = None
        ctx.db.add(LeadResearch(
            org_id=ctx.org_id, lead_id=lead.id, website=url or None, ok=bool(site.get("ok")),
            error=(site.get("error") or None) and str(site["error"])[:300], via=site.get("via"),
            title=site.get("title") or None, pages=site.get("pages") or [], text=site.get("text") or None,
            emails=site.get("emails") or [], phones=site.get("phones") or [], facebook=site.get("facebook") or [],
            linkedin=site.get("linkedin") or [], powered_by=site.get("powered_by") or [],
            system_hints=site.get("system_hints") or [], copyright_year=site.get("copyright_year"),
        ))
        ok += bool(site.get("ok"))
        add_event(ctx.db, lead, "researched", actor="agent", agent="tanvir", data={
            "ok": bool(site.get("ok")), "pages": len(site.get("pages") or []), "emails": len(site.get("emails") or []),
            "phones": len(site.get("phones") or []), "error": site.get("error") or None,
        })
        ctx.count(items_out=1)
        await ctx.commit()
    ctx.log(f"read {ok} of {with_site} websites")
    ctx.summary(f"Read {ok} of {with_site} websites; {len(leads) - with_site} leads have no website. Ready for {agent_name(ctx.org, 'mithila')}.")
