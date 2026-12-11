"""Kabir, Enricher (floor 3A): finds what is missing for leads already judged worth contacting (qualified, needs
check, nurture): an email, a phone, a decision maker.

In order, cheapest first: the lead's own website (free; emails with a mail-server check, phones), Google Places
by name and city (a website and phone for a lead without one), and Hunter for the decision makers of the domain
(credits). A lead parked in Needs check only because nobody could be reached moves to Qualified once it can be.
Each lead is tried once every enrich_repeat_days (default 30).

He also verifies the address of every email waiting in Approvals with Hunter's Email Verifier (rule verify_emails,
default yes; verify_per_run, default 20). An address that does not exist is never sent to: a bounce hurts the
sender's reputation for every later email.
"""

from __future__ import annotations

from datetime import timedelta

import httpx
from sqlalchemy import exists, or_, select

from app.agents.base import RunContext
from app.agents.mithila import save_contacts
from app.agents.qualify_logic import NO_HUNTER, hunter_contacts, website_url_of
from app.agents.scout_logic import SOCIAL, domain_of
from app.core.timeutil import utcnow
from app.db.models import Contact, Lead, LeadEvent, Message
from app.services import countries, hunter, places
from app.services.crawler import is_bd_mobile, norm_phone, read_site
from app.services.keys import get_key
from app.services.leads import add_event
from app.services.rules import load_roles

STAGES = ("qualified", "needs_check", "nurture")
UNREACHABLE = ("no email or phone found", "no P1/P2 decision maker with contact")


def queue_stmt(org_id: int, days: int):
    recent = exists().where(LeadEvent.lead_id == Lead.id, LeadEvent.kind == "enriched",
                            LeadEvent.created_at >= utcnow() - timedelta(days=days))
    no_dm = ~exists().where(Contact.lead_id == Lead.id, Contact.priority.in_(("P1", "P2")), Contact.email.is_not(None))
    return (select(Lead).where(Lead.org_id == org_id, Lead.stage.in_(STAGES), ~recent,
                               or_(Lead.email.is_(None), Lead.phone.is_(None), no_dm))
            .order_by(Lead.intent_score.desc().nulls_last(), Lead.id))


async def verify_queue(db, org_id: int, limit: int) -> list[tuple[Message, Lead]]:
    """Emails waiting to go whose address was never verified."""
    rows = (await db.execute(select(Message, Lead).join(Lead, Lead.id == Message.lead_id).where(
        Message.org_id == org_id, Message.channel == "email", Message.status.in_(("draft", "approved")))
        .order_by(Message.created_at))).all()
    return [(m, lead) for m, lead in rows if m.to_addr and not (m.meta or {}).get("verify")][:limit]


async def queue_size(db, org_id: int, rules) -> int:
    return len(list(await db.scalars(queue_stmt(org_id, rules.int("enrich_repeat_days", 30)).limit(500)))) + len(
        await verify_queue(db, org_id, 500))


def _phone(raw: str | None, country: str | None) -> str:
    if countries.region(country) == "bd":
        return norm_phone(raw)
    return countries.intl_phone(raw, country) or norm_phone(raw)


async def enrich(ctx: RunContext, lead: Lead, keys: dict, roles) -> dict:
    """What was found for one lead (the lead and its contacts are updated)."""
    found: dict = {}
    # 1. its own website
    url, _fb = website_url_of({"website": lead.website, "fb_page_url": lead.fb_page_url})
    if not url and keys.get("google_places") and lead.institution_name:
        # 2. Google Places by name and city: a website and a phone for a lead that has none
        try:
            hits, n = await places.search(ctx.client, keys["google_places"],
                                          f"{lead.institution_name} {lead.city or ''}".strip(),
                                          region=lead.country or None, max_results=1)
            ctx.add_cost(n * places.PRICE_PER_REQUEST)
            if hits:
                h = hits[0]
                site = h.get("website") or ""
                if site and not SOCIAL.search(domain_of(site)):
                    lead.website = site
                    url = site
                    found["website"] = site
                if h.get("phone") and not lead.phone:
                    lead.phone = _phone(h["phone"], lead.country) or None
                    found["phone"] = lead.phone
        except (places.PlacesError, httpx.HTTPError) as exc:
            ctx.log(f"{lead.institution_name}: Google Places failed ({exc})", "warning")
    if url:
        site = await read_site(ctx.client, url, 3)
        if site.get("ok"):
            emails = [e["email"] for e in site.get("emails") or [] if e.get("mx") is not False]
            if emails and not lead.email:
                lead.email, lead.email_status = emails[0], "unverified"
                found["email"] = emails[0]
            phones = site.get("phones") or []
            if phones and not lead.phone:
                lead.phone = next((p for p in phones if is_bd_mobile(p)), phones[0])
                found["phone"] = lead.phone
            if emails or phones:
                await save_contacts(ctx, lead, [{"full_name": "", "role": "Office (general contact)",
                                                 "email": emails[0] if emails else "",
                                                 "phone": phones[0] if phones else "", "source": "website (Kabir)"}])
        else:
            found["website_error"] = site.get("error") or "not read"
    # 3. Hunter: decision makers of the domain
    dom = domain_of(lead.website)
    has_dm = await ctx.db.scalar(select(Contact.id).where(Contact.lead_id == lead.id,
                                                          Contact.priority.in_(("P1", "P2")),
                                                          Contact.email.is_not(None)).limit(1))
    if (keys.get("hunter") and ctx.rules.on("hunter_enabled") and dom and not has_dm
            and not SOCIAL.search(dom) and not NO_HUNTER.search(dom)):
        try:
            people = hunter_contacts(await hunter.domain_search(ctx.client, keys["hunter"], dom))
            for p in people:
                p["priority"] = roles.priority(p.get("role"))
            added = await save_contacts(ctx, lead, people)
            if added:
                found["contacts"] = added
            top = next((p for p in people if p["priority"] in ("P1", "P2") and p.get("email")), None)
            if top:
                lead.top_contact_name = top.get("full_name") or lead.top_contact_name
                lead.top_contact_role = top.get("role") or lead.top_contact_role
                lead.top_contact_priority = top["priority"]
                lead.email, lead.email_status = top["email"], top.get("email_status") or "unverified"
                found["decision_maker"] = top.get("full_name") or top["email"]
        except (hunter.HunterError, httpx.HTTPError) as exc:
            ctx.log(f"{lead.institution_name}: Hunter failed ({exc})", "warning")
    if countries.region(lead.country) == "bd" and lead.phone and is_bd_mobile(lead.phone) and not lead.whatsapp:
        lead.whatsapp = lead.phone
    elif lead.phone and not lead.whatsapp and countries.is_mobile(lead.phone):
        lead.whatsapp = lead.phone
    # a lead parked only because nobody could be reached goes back in line
    if lead.stage == "needs_check" and (lead.email or lead.phone) and any(
            r in (lead.gate_fail_reason or "") for r in UNREACHABLE) and (found.get("email") or found.get("phone")
                                                                       or found.get("decision_maker")):
        lead.stage = "qualified"
        lead.is_qualified = "yes"
        lead.gate_fail_reason = None
        lead.qualified_at = utcnow()
        found["moved"] = "qualified"
    add_event(ctx.db, lead, "enriched", actor="agent", agent="kabir", data=found)
    return found


async def run(ctx: RunContext) -> None:
    rules = ctx.rules
    batch = int(ctx.cfg("batch_size", rules.int("enrich_per_run", 10)))
    leads = list(await ctx.db.scalars(queue_stmt(ctx.org_id, rules.int("enrich_repeat_days", 30)).limit(batch)))
    keys = {k: (await get_key(ctx.db, ctx.org_id, k))[0] for k in ("google_places", "hunter")}
    checks = (await verify_queue(ctx.db, ctx.org_id, rules.int("verify_per_run", 20))
              if keys.get("hunter") and rules.on("verify_emails") else [])
    ctx.count(items_in=len(leads) + len(checks))
    ctx.plan(leads=[{"id": lead.id, "name": lead.institution_name, "stage": lead.stage,
                     "missing": [x for x, v in (("email", lead.email), ("phone", lead.phone)) if not v]}
                    for lead in leads],
             tools=["website"] + [k for k, v in keys.items() if v],
             verify=[{"id": lead.id, "name": lead.institution_name, "email": m.to_addr} for m, lead in checks])
    if not leads and not checks:
        ctx.summary("Nothing to do: every lead in play has its contacts, and every waiting email's address is checked.")
        return
    if ctx.dry:
        no_site = sum(1 for lead in leads if not lead.website)
        est = (no_site * places.PRICE_PER_REQUEST) if keys.get("google_places") else 0
        ctx.summary(f"Dry run: would look for contacts of {len(leads)} leads (their websites"
                    + (f", Google Places for {no_site} without one (about ${est:.2f})" if keys.get("google_places") and no_site else "")
                    + (", Hunter for decision makers" if keys.get("hunter") else "") + ")"
                    + (f" and verify {len(checks)} email addresses (Hunter credits)." if checks else "."))
        return
    roles = await load_roles(ctx.db, ctx.org_id)
    better = moved = 0
    for lead in leads:
        found = await enrich(ctx, lead, keys, roles)
        if any(k in found for k in ("email", "phone", "decision_maker", "contacts", "website")):
            better += 1
            ctx.count(items_out=1)
        moved += found.get("moved") == "qualified"
        ctx.log(f"{lead.institution_name}: " + (", ".join(f"{k} {v}" for k, v in found.items()) or "nothing new"))
        await ctx.commit()
    bad = 0
    for m, lead in checks:
        try:
            verdict = await hunter.verify(ctx.client, keys["hunter"], m.to_addr)
        except (hunter.HunterError, httpx.HTTPError) as exc:
            ctx.log(f"{m.to_addr}: not verified ({exc})", "warning")
            if "429" in str(exc) or "403" in str(exc):
                break  # out of credits or rate-limited: the rest wait for the next turn
            continue
        if verdict == "unknown":
            continue  # asked again next turn
        m.meta = {**(m.meta or {}), "verify": verdict}
        if verdict == "invalid":
            bad += 1
            if (lead.email or "").lower() == m.to_addr.lower():
                lead.email_status = "invalid"
        elif (lead.email or "").lower() == m.to_addr.lower():
            lead.email_status = verdict
        ctx.log(f"{lead.institution_name}: {m.to_addr} is {verdict}")
        await ctx.commit()
    ctx.summary(f"Found new contact details for {better} of {len(leads)} leads"
                + (f"; {moved} moved from Needs check to Qualified" if moved else "")
                + (f"; verified {len(checks)} addresses, {bad} do not exist" if checks else "")
                + f". Cost ${ctx.run.cost_usd:.2f}.")
