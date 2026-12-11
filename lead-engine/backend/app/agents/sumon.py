"""Sumon, Data Cleaner (basement B2): keeps the lead list tidy. Free: no paid service.

Each turn he
- tidies what is written: extra spaces in names, phone numbers in the international form of the lead's country,
  emails in lower case;
- finds the same organisation entered twice (the same website, the same phone, or the same name in the same city)
  and proposes to merge them. Nothing is merged until a person approves the proposal on the Penthouse page: the
  oldest record stays, the copies' contacts and history move to it, and the copies are closed as duplicates;
- counts what needs a person: bounced emails and websites that could not be read.
"""

from __future__ import annotations

import re
from collections import defaultdict

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.base import RunContext
from app.agents.scout_logic import SOCIAL, domain_of, norm_name
from app.db.models import Contact, Lead, LeadEvent, LeadResearch, Proposal
from app.services import countries
from app.services.crawler import norm_phone
from app.services.leads import add_event

ORDER = {"won": 0, "meeting": 1, "replied": 2, "contacted": 3, "approval": 4, "qualified": 5, "needs_check": 6,
         "nurture": 7, "new": 8, "cold": 9, "lost": 10}
FILL = ("email", "phone", "whatsapp", "website", "fb_page_url", "city", "country", "top_contact_name",
        "top_contact_role", "top_contact_priority", "institution_type")


def tidy(lead: Lead) -> list[str]:
    """Fixes the lead's own fields in place; returns what changed."""
    changed = []
    name = re.sub(r"\s+", " ", lead.institution_name or "").strip()
    if name and name != lead.institution_name:
        lead.institution_name = name
        changed.append("name")
    for f in ("phone", "whatsapp"):
        raw = getattr(lead, f)
        if raw:
            fixed = (norm_phone(raw) if countries.region(lead.country) == "bd"
                     else countries.intl_phone(raw, lead.country) or norm_phone(raw))
            if fixed and fixed != raw:
                setattr(lead, f, fixed)
                changed.append(f)
    if lead.email and lead.email != lead.email.strip().lower():
        lead.email = lead.email.strip().lower()
        changed.append("email")
    if lead.website and lead.website != lead.website.strip():
        lead.website = lead.website.strip()
        changed.append("website")
    return changed


def duplicate_groups(leads: list[Lead]) -> list[list[Lead]]:
    """Groups of the same organisation: same website domain, same phone, or same name in the same city."""
    parent = {lead.id: lead.id for lead in leads}

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def join(a, b):
        parent[find(a)] = find(b)

    seen: dict[str, int] = {}
    for lead in leads:
        dom = domain_of(lead.website)
        keys = []
        if dom and not SOCIAL.search(dom):
            keys.append("d:" + dom)
        if lead.phone and len(lead.phone) >= 8:
            keys.append("p:" + lead.phone)
        n = norm_name(lead.institution_name)
        if n and len(n) > 3:
            keys.append(f"n:{n}|{(lead.city or '').strip().lower()}")
        for k in keys:
            if k in seen:
                join(lead.id, seen[k])
            else:
                seen[k] = lead.id
    groups: dict[int, list[Lead]] = defaultdict(list)
    for lead in leads:
        groups[find(lead.id)].append(lead)
    return [g for g in groups.values() if len(g) > 1]


def keeper(group: list[Lead]) -> Lead:
    """The record that stays: the furthest along, then the oldest."""
    return min(group, key=lambda lead: (ORDER.get(lead.stage, 9), lead.id))


async def merge(db: AsyncSession, org_id: int, keep_id: int, ids: list[int], user=None) -> str:
    """Merges the copies into the kept lead. Returns what was done."""
    keep = await db.get(Lead, keep_id)
    if keep is None or keep.org_id != org_id:
        raise ValueError("the lead to keep is gone")
    done = []
    for lid in ids:
        dup = await db.get(Lead, lid)
        if dup is None or dup.org_id != org_id or dup.id == keep.id or dup.stage == "lost" and \
                (dup.gate_fail_reason or "").startswith("duplicate of"):
            continue
        for f in FILL:
            if not getattr(keep, f) and getattr(dup, f):
                setattr(keep, f, getattr(dup, f))
        await db.execute(update(Contact).where(Contact.lead_id == dup.id).values(lead_id=keep.id, lead_ref=keep.ref))
        await db.execute(update(LeadEvent).where(LeadEvent.lead_id == dup.id).values(lead_id=keep.id))
        dup.stage = "lost"
        dup.gate_fail_reason = f"duplicate of {keep.ref}"
        dup.dedupe_key = f"{dup.dedupe_key or ''}|dup{dup.id}"[:1000]
        actor = {"actor": "user", "user": user} if user else {"actor": "agent", "agent": "sumon"}
        add_event(db, dup, "merged", **actor, data={"into": keep.ref})
        done.append(dup.ref)
    if done:
        add_event(db, keep, "merged", **({"actor": "user", "user": user} if user else {"actor": "agent", "agent": "sumon"}),
                  data={"from": done})
    return f"merged {len(done)} into {keep.ref}" if done else "nothing left to merge"


async def queue_size(db, org_id: int) -> int:
    return await db.scalar(select(func.count()).select_from(Proposal).where(
        Proposal.org_id == org_id, Proposal.agent == "sumon", Proposal.status == "open")) or 0


async def run(ctx: RunContext) -> None:
    db = ctx.db
    leads = list(await db.scalars(select(Lead).where(Lead.org_id == ctx.org_id, Lead.stage != "lost")))
    ctx.count(items_in=len(leads))
    open_props = list(await db.scalars(select(Proposal).where(
        Proposal.org_id == ctx.org_id, Proposal.kind == "merge_leads", Proposal.status.in_(("open", "dismissed")))))
    already = {frozenset(p.payload.get("ids") or []) for p in open_props}
    groups = [g for g in duplicate_groups(leads) if frozenset(lead.id for lead in g) not in already]
    bounced = sum(1 for lead in leads if lead.email_status == "invalid"
                  or "bounce" in (lead.delivery_status or "").lower() or "fail" in (lead.delivery_status or "").lower())
    dead = await db.scalar(select(func.count()).select_from(LeadResearch).join(Lead, Lead.id == LeadResearch.lead_id)
                           .where(Lead.org_id == ctx.org_id, Lead.stage != "lost", Lead.website.is_not(None),
                                  LeadResearch.error.is_not(None))) or 0
    fixes = {lead.id: c for lead in leads if (c := tidy(lead))} if not ctx.dry else {}
    if ctx.dry:
        would = sum(1 for lead in leads if tidy(_copy(lead)))
        ctx.plan(duplicates=[[lead.institution_name for lead in g] for g in groups[:30]], tidy=would,
                 bounced=bounced, dead_websites=dead)
        ctx.summary(f"Dry run: would tidy {would} leads and propose {len(groups)} merges of duplicates; "
                    f"{bounced} bounced emails and {dead} unreadable websites to look at. Free.")
        return
    limit = ctx.rules.int("merge_proposals_per_run", 10)
    for g in groups[:limit]:
        k = keeper(g)
        others = [lead for lead in g if lead.id != k.id]
        db.add(Proposal(org_id=ctx.org_id, agent="sumon", kind="merge_leads",
                        title=f"Merge {len(g)} copies of {k.institution_name}",
                        detail="; ".join(f"{lead.ref} {lead.institution_name} ({lead.stage}, {lead.city or '-'})" for lead in g)
                        + f". {k.ref} stays (furthest along).",
                        payload={"keep": k.id, "merge": [lead.id for lead in others], "ids": [lead.id for lead in g]}))
    ctx.plan(tidied=len(fixes), merges=min(len(groups), limit), bounced=bounced, dead_websites=dead)
    ctx.count(items_out=len(fixes) + min(len(groups), limit))
    await ctx.commit()
    ctx.summary(f"Tidied {len(fixes)} leads; proposed {min(len(groups), limit)} merges (Penthouse page). "
                f"{bounced} bounced emails and {dead} unreadable websites to look at.")


def _copy(lead: Lead) -> Lead:
    """A detached copy, so a dry run can see what tidying would change without changing anything."""
    c = Lead()
    for f in ("institution_name", "phone", "whatsapp", "email", "website", "country"):
        setattr(c, f, getattr(lead, f))
    return c
