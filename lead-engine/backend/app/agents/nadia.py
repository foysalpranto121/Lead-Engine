"""Nadia, Search Strategist (floor 2): suggests where Rafi should search next: a kind of institution that already
brings qualified leads, in a district that has not been searched yet, biggest districts first. She also says what one
more Google Maps search costs. Free: no AI and no paid service. She only writes proposals; a source is added when a
person approves one on the Penthouse page.

A dry run shows the ideas without saving them.
"""

import re
from collections import Counter

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.base import RunContext
from app.db.models import Lead, Proposal, Source
from app.services.profile import GENERAL, Profile, agent_name, profile_of
from app.services.apify import PRICE
from app.services.rules import Rules

# Bangladesh's districts, roughly by population, so the bigger markets come first.
DISTRICTS = (
    "Dhaka", "Chattogram", "Cumilla", "Mymensingh", "Gazipur", "Narayanganj", "Sylhet", "Rajshahi", "Khulna",
    "Rangpur", "Bogura", "Barishal", "Noakhali", "Tangail", "Jashore", "Cox's Bazar", "Brahmanbaria", "Dinajpur",
    "Faridpur", "Kishoreganj", "Naogaon", "Sirajganj", "Pabna", "Narsingdi", "Feni", "Chandpur", "Lakshmipur",
    "Jamalpur", "Netrokona", "Habiganj", "Moulvibazar", "Sunamganj", "Kushtia", "Satkhira", "Bagerhat", "Patuakhali",
    "Bhola", "Gaibandha", "Kurigram", "Nilphamari", "Thakurgaon", "Panchagarh", "Lalmonirhat", "Joypurhat",
    "Natore", "Chapai Nawabganj", "Munshiganj", "Manikganj", "Gopalganj", "Madaripur", "Shariatpur", "Rajbari",
    "Magura", "Jhenaidah", "Narail", "Chuadanga", "Meherpur", "Pirojpur", "Jhalokati", "Barguna", "Sherpur",
    "Rangamati", "Khagrachhari", "Bandarban",
)


def split_query(value: str) -> tuple[str, str] | None:
    """"school in Dhaka" / "school Sylhet" -> ("school", "dhaka")."""
    v = value.strip()
    m = re.match(r"^(.*?)\s+in\s+(.+)$", v, re.I)
    if m:
        return m.group(1).strip().lower(), m.group(2).strip().lower()
    for d in DISTRICTS:
        if v.lower().endswith(" " + d.lower()):
            return v[: -len(d)].strip().lower(), d.lower()
    return None


def maps_cost(rules_max: int) -> float:
    return round(PRICE["start"] + rules_max * PRICE["place"], 3)


async def ideas(db: AsyncSession, org_id: int, rules: Rules, limit: int, prof: Profile = GENERAL) -> tuple[list[dict], float]:
    sources = list(await db.scalars(select(Source).where(Source.org_id == org_id)))
    max_per = next((int(s.value) for s in sources if s.type == "maps_max_per_query" and s.value.isdigit()), 20)
    searched, kinds = set(), Counter()
    for s in sources:
        if s.type in ("maps_query", "fb_search"):
            parts = split_query(s.value)
            if parts:
                searched.add(parts)
                if s.type == "maps_query":
                    kinds[parts[0]] += 1
    # leads per district, so places we know well come later
    seen_places = Counter()
    for city in await db.scalars(select(Lead.city).where(Lead.org_id == org_id, Lead.city.is_not(None))):
        low = city.lower()
        for d in DISTRICTS:
            if d.lower() in low:
                seen_places[d.lower()] += 1
                break
    proposed = {(p.payload or {}).get("value", "").lower() for p in await db.scalars(
        select(Proposal).where(Proposal.org_id == org_id, Proposal.kind == "source_add"))}
    kind_list = [k for k, _ in kinds.most_common(3)] or [k.replace("_", " ") for k in prof.kinds[:3]] or [prof.customer]
    out = []
    for district in DISTRICTS:
        for kind in kind_list:
            key = (kind, district.lower())
            value = f"{kind} in {district}"
            if key in searched or value.lower() in proposed:
                continue
            out.append({"value": value, "kind": kind, "district": district, "known": seen_places[district.lower()]})
    out.sort(key=lambda i: (i["known"] > 0, DISTRICTS.index(i["district"])))
    return out[:limit], maps_cost(max_per)


async def run(ctx: RunContext) -> None:
    db, rules = ctx.db, ctx.rules
    open_now = len(list(await db.scalars(select(Proposal.id).where(
        Proposal.org_id == ctx.org_id, Proposal.agent == "nadia", Proposal.status == "open"))))
    room = max(0, int(ctx.cfg("batch_size", rules.int("nadia_per_run", 5))) - open_now)
    found, cost = await ideas(db, ctx.org_id, rules, room or 5, profile_of(ctx.org, rules))
    ctx.count(items_in=len(found))
    ctx.plan(cost_per_search=cost, open_proposals=open_now,
             ideas=[{"name": i["value"], "why": f"{i['kind']} works; {i['district']} not searched yet"} for i in found])
    if not found:
        ctx.summary("No new search ideas: every district is searched or already proposed.")
        return
    if room <= 0:
        ctx.summary(f"{open_now} of my search ideas still wait for a decision on the Penthouse page; no new ones.")
        return
    if ctx.dry:
        ctx.summary(f"Dry run: would suggest {len(found)} new Google Maps searches (about ${cost:.2f} each when "
                    f"{agent_name(ctx.org, 'rafi')} runs them). Free.")
        return
    for i in found:
        ctx.db.add(Proposal(
            org_id=ctx.org_id, agent="nadia", kind="source_add",
            title=f"Search Google Maps: {i['value']}",
            detail=(f"“{i['kind']}” searches already bring leads; {i['district']} has not been searched"
                    + (f" (we know {i['known']} leads there)" if i["known"] else "") + f". About ${cost:.2f} per run."),
            payload={"type": "maps_query", "value": i["value"], "cost": cost}))
        ctx.count(items_out=1)
    await ctx.commit()
    ctx.summary(f"Suggested {len(found)} new searches. They wait on the Penthouse page; nothing changes until "
                "someone approves one.")
