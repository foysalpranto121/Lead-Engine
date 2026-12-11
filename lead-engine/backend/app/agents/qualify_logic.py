"""Mithila's rules, ported from the n8n "02 Lead Processor" Code nodes: the scoring prompt, the intent score,
the contacts and the qualified gate. Pure functions: easy to test against what n8n did."""

import re
from datetime import datetime

from pydantic import BaseModel, ConfigDict, field_validator

from app.agents.scout_logic import SOCIAL, domain_of
from app.services.crawler import is_bd_mobile, norm_phone
from app.services.profile import GENERAL, Profile
from app.services.rules import Catalog, RoleMatcher, Rules

# mailbox providers and site builders: Hunter cannot find an institution's staff there
NO_HUNTER = re.compile(
    r"(^|\.)(gmail|yahoo|hotmail|outlook|live|ymail|aol|icloud|proton)\.|(^|\.)(blogspot\.com|wordpress\.com"
    r"|wixsite\.com|weebly\.com|sites\.google\.com|github\.io)$"
)


def system_prompt(prof: Profile, catalog: Catalog) -> str:
    """The scoring prompt, filled in from the company profile (who we are, who we sell to, how to score)."""
    products = "\n".join(
        f'- id "{p["product_id"]}": {p["name"]}. For: {p["for_whom"]}. Solves: {p["problems_solved"]}. '
        f'Buying signals: {p["buying_signals"]}'
        for p in catalog.listed
    )
    who = prof.company + (f" ({prof.industry})" if prof.industry else "") + (f", based in {prof.location}" if prof.location else "")
    about = f"About the company: {prof.description}\n" if prof.description else ""
    systems = f"Systems a {prof.customer} may already use: {', '.join(prof.systems)}.\n" if prof.systems else ""
    kinds = "|".join(f'"{k}"' for k in [*prof.kinds, "unknown"])
    return f"""You are a B2B sales analyst for {who}.
{about}It sells these products:
{products}
Its customers are {prof.customer_plural}.
{systems}
Read the lead below (a social post, a Google Maps listing, a job post, an imported list row or a website form) and the text
of the {prof.customer}'s own website. Text may be English, Bengali or Banglish. First pick the ONE product that fits this lead best,
then score the lead for THAT product, honestly and consistently with the rubric.
Never invent people, emails or phone numbers: only report what is written in the text.

RUBRIC
{prof.guide}
- If the website "COULD NOT BE READ", that is NOT the same as having no website: judge only on the listing and do not add the "no website" points.
Return ONLY JSON with these keys:
{{
 "best_product_id": string,  // one of the product ids above
 "product_reason": string,   // one short English sentence: why this product fits
 "is_target_customer": true|false,        // is this a real {prof.customer} that could buy the chosen product?
 "institution_name": string, // the organisation's name
 "institution_type": {kinds},
 "country": string, "city": string,
 "signal_type": "pain"|"competitor"|"hiring"|"tender"|"trigger"|"inbound"|"listing",
 "need_score": number, "urgency_score": number, "who_score": number,
 "decision_timeline_months": number|null,
 "size_count": number|null,  // number of {prof.size_unit}, only if written
 "website_outdated": true|false|null,
 "has_existing_system": true|false|null,
 "existing_system_name": string,
 "observations": [string],   // 2-3 short, concrete, checkable facts (e.g. "only a Facebook page, no website"). Used to personalise the message.
 "pain_summary": string,     // one sentence, in the language of the post (English for listings)
 "ai_reason": string,        // one short English sentence explaining the scores
 "people": [ {{ "full_name": string, "role": string, "email": string, "phone": string }} ]
   // decision makers named in the text: {prof.people}
   // Give a person an email or phone ONLY if it is written next to that person's name.
}}"""


def website_url_of(lead: dict) -> tuple[str, str]:
    """(website to read, facebook page). A Facebook page in the website column is not a website."""
    s = str(lead.get("website") or "").strip()
    url = s if not s or re.match(r"^https?://", s, re.I) else "https://" + s
    fb = str(lead.get("fb_page_url") or "")
    dom = domain_of(url)
    if dom and SOCIAL.search(dom):
        if re.search(r"facebook|fb\.", dom) and not fb:
            fb = url
        url = ""
    return url, fb


def lead_text(lead: dict, website_url: str, site: dict | None) -> str:
    """The "--- LEAD ---" part of the scoring prompt."""
    site = site or {}
    ok = bool(site.get("ok"))
    if not website_url:
        state = "NO WEBSITE (only a Facebook page)" if lead.get("fb_page_url") else "NO WEBSITE"
    else:
        state = "read OK" if ok else f"COULD NOT BE READ ({site.get('error') or 'error'})"
    author = f"({lead['author_title']})" if lead.get("author_title") else ""
    parts = [
        f"Source: {lead.get('source') or ''} ({lead.get('source_url') or ''})",
        f"Lead type: {lead.get('signal_type') or 'unknown'}",
        f"Posted: {lead.get('post_date') or 'unknown'} by {lead.get('author_name') or 'unknown'} {author}",
        f"Known institution: {lead.get('institution_name') or '-'}, {lead.get('city') or ''} {lead.get('country') or ''}",
        f"Signal text:\n{lead.get('post_text') or ''}",
        f"Website: {website_url or 'none'} -> {state}",
    ]
    if ok:
        pages = ", ".join(p.get("kind", "") for p in site.get("pages") or []) or "home"
        parts.append(
            f"Crawler facts: copyright year {site.get('copyright_year') or 'not shown'}; "
            f"\"powered by\": {' | '.join(site.get('powered_by') or []) or 'not shown'}; "
            f"system words seen: {', '.join(site.get('system_hints') or []) or 'none'}; pages read: {pages}"
        )
        parts.append(f"Website text (most useful pages first):\n{str(site.get('text') or '')[:14000]}")
    return "--- LEAD ---\n" + "\n".join(parts)


class Person(BaseModel):
    model_config = ConfigDict(extra="ignore")
    full_name: str = ""
    role: str = ""
    email: str = ""
    phone: str = ""

    @field_validator("full_name", "role", "email", "phone", mode="before")
    @classmethod
    def _text(cls, v):
        return "" if v is None else str(v)


class ScoreAnswer(BaseModel):
    """What the scoring model must return. Lenient on types (a number as text is fine), strict on shape."""

    model_config = ConfigDict(extra="ignore")
    best_product_id: str = ""
    product_reason: str = ""
    is_target_customer: bool | None = None
    is_education_institution: bool | None = None  # older answers
    institution_name: str = ""
    institution_type: str = ""
    country: str = ""
    city: str = ""
    signal_type: str = ""
    need_score: float
    urgency_score: float
    who_score: float
    decision_timeline_months: float | None = None
    size_count: float | None = None
    student_count: float | None = None  # older answers
    website_outdated: bool | None = None
    has_existing_system: bool | None = None
    existing_system_name: str = ""
    observations: list[str] = []
    pain_summary: str = ""
    ai_reason: str = ""
    people: list[Person] = []

    @field_validator("best_product_id", "product_reason", "institution_name", "institution_type", "country", "city",
                     "signal_type", "existing_system_name", "pain_summary", "ai_reason", mode="before")
    @classmethod
    def _text(cls, v):
        return "" if v is None else str(v)

    @field_validator("decision_timeline_months", "size_count", "student_count", mode="before")
    @classmethod
    def _maybe_num(cls, v):
        if v in (None, ""):
            return None
        try:
            return float(v)
        except (TypeError, ValueError):
            return None

    @field_validator("observations", mode="before")
    @classmethod
    def _obs(cls, v):
        return [str(x) for x in v if x] if isinstance(v, list) else []

    @field_validator("people", mode="before")
    @classmethod
    def _people(cls, v):
        return [p for p in v if isinstance(p, dict)] if isinstance(v, list) else []


def _clamp(v, lo: float, hi: float) -> int:
    try:
        n = float(v)
    except (TypeError, ValueError):
        n = 0.0
    return int(round(max(lo, min(hi, n))))


def score(lead: dict, ai: dict, site: dict | None, rules: Rules, roles: RoleMatcher, catalog: Catalog,
          now: datetime, prof: Profile = GENERAL) -> dict:
    """The "Compute intent score" node. Returns {lead: changes, contacts, domain, timeline, is_listing, has_system,
    observations, cold, needs_hunter}."""
    site = site or {}
    L: dict = {}
    contacts: list[dict] = []
    for p in ai.get("people") or []:
        if not p or not (p.get("full_name") or p.get("email") or p.get("phone")):
            continue
        contacts.append({"full_name": p.get("full_name") or "", "role": p.get("role") or "",
                         "email": str(p.get("email") or "").lower().strip(), "phone": norm_phone(p.get("phone")),
                         "source": "website (AI)" if site.get("ok") else "post (AI)", "is_signal_author": False})
    if lead.get("author_name") and lead.get("author_title"):
        contacts.append({"full_name": lead["author_name"], "role": lead["author_title"],
                         "email": str(lead.get("email") or "").lower(), "phone": lead.get("phone") or "",
                         "source": lead.get("source") or "", "is_signal_author": True})
    # office contact from the listing and the website (emails whose domain has no mail server are dropped)
    emails = site.get("emails") or []
    dead = {e["email"] for e in emails if e.get("mx") is False}
    good = [e["email"] for e in emails if e.get("mx") is not False]
    lead_email = str(lead.get("email") or "").lower().strip()
    office_email = (lead_email if lead_email and lead_email not in dead else "") or (good[0] if good else "")
    mx_ok = any(e["email"] == office_email and e.get("mx") is True for e in emails)
    phones = list(dict.fromkeys(x for x in (norm_phone(v) for v in [lead.get("phone"), *(site.get("phones") or [])]) if x))
    office_phone = next((x for x in phones if is_bd_mobile(x)), phones[0] if phones else "")
    if office_email or office_phone:
        contacts.append({"full_name": "", "role": "Office (general contact)", "email": office_email, "phone": office_phone,
                         "email_status": ("mx_ok" if mx_ok else "unverified") if office_email else "",
                         "source": "website" if site.get("ok") else (lead.get("source") or ""),
                         "is_signal_author": False, "is_office": True})
    for c in contacts:
        c["priority"] = "" if c.get("is_office") else roles.priority(c["role"])

    who_pts = {"P1": rules.num("who_p1", 30), "P2": rules.num("who_p2", 20), "P3": rules.num("who_p3", 10)}
    best_p = sorted(c["priority"] for c in contacts if c["priority"])[:1]
    need = _clamp(ai.get("need_score"), 0, 40)
    urgency = _clamp(ai.get("urgency_score"), 0, 30)
    who = int(max(_clamp(ai.get("who_score"), 0, 30), who_pts.get(best_p[0], 0) if best_p else 0))
    signals = lead.get("signal_count") or 1
    stack = int(min(max(signals - 1, 0) * rules.num("stack_bonus_per_signal", 10), rules.num("stack_bonus_max", 20)))
    posted = lead.get("post_date")
    age_days = (now - posted).total_seconds() / 86400 if isinstance(posted, datetime) else 0
    decay = int(rules.num("decay_penalty", 20)) if age_days > rules.num("decay_days", 30) else 0
    students = ai.get("size_count") or ai.get("student_count") or lead.get("student_count") or 0
    try:
        students = int(float(students))
    except (TypeError, ValueError):
        students = 0
    size = int(rules.num("size_bonus", 10)) if students >= rules.num("size_students", 300) else 0
    intent = _clamp(need + urgency + who + stack + size - decay, 0, 100)
    label = "Hot" if intent >= rules.num("hot_min", 70) else "Warm" if intent >= rules.num("warm_min", 40) else "Cold"
    reason = ai.get("ai_reason") or ""
    # Listing rule: a directory listing (or a job post) has no buying signal, so it is judged on fit.
    src_type = str(lead.get("signal_type") or "").strip()
    is_listing = (src_type in ("listing", "hiring") or (not src_type and ai.get("signal_type") == "listing")) \
        and rules.text("listing_rule", "yes").lower() == "yes"
    has_system = ai.get("has_existing_system") is True
    if is_listing:
        label = "Cold" if has_system else ("Warm" if label == "Cold" else label)
    if has_system:
        name = ai.get("existing_system_name")
        reason = f"Already uses a similar system{' (' + name + ')' if name else ''}. " + reason
    not_customer = ai.get("is_target_customer") is False or (
        ai.get("is_target_customer") is None and ai.get("is_education_institution") is False)
    if not_customer:
        label, reason = "Cold", "Not a target customer. " + reason
    observations = [str(o) for o in (ai.get("observations") or []) if o][:3]
    product = catalog.by_id(ai.get("best_product_id") or lead.get("product"))
    old_notes = re.sub(r"^Noticed: [^|]*\|?\s*", "", str(lead.get("notes") or ""))
    L.update(
        institution_name=lead.get("institution_name") or ai.get("institution_name") or "",
        institution_type=ai.get("institution_type") or lead.get("institution_type") or None,
        country=lead.get("country") or ai.get("country") or None,
        city=lead.get("city") or ai.get("city") or None,
        signal_type=(src_type or "listing") if is_listing else (src_type or ai.get("signal_type") or None),
        student_count=students or None,
        need_score=need, urgency_score=urgency, who_score=who, stack_bonus=stack, decay_penalty=decay,
        size_bonus=size, intent_score=intent, intent_label=label, ai_reason=reason or None,
        pain_summary=ai.get("pain_summary") or None,
        product=product["product_id"], product_reason=str(ai.get("product_reason") or "")[:300] or None,
        email=office_email or None,
        email_status=(("mx_ok" if mx_ok else (lead.get("email_status") or "unverified")) if office_email else None),
        phone=office_phone or None,
        fb_page_url=lead.get("fb_page_url") or ((site.get("facebook") or [None])[0]),
        notes=" | ".join(x for x in ["Noticed: " + "; ".join(observations) if observations else "", old_notes] if x)[:1000] or None,
    )
    domain = domain_of(lead.get("website"))
    hunter_domain = domain if domain and not SOCIAL.search(domain) and not NO_HUNTER.search(domain) else ""
    has_dm = any(c["priority"] in ("P1", "P2") and c["email"] for c in contacts)
    return {
        "lead": L, "contacts": contacts, "domain": hunter_domain, "timeline": ai.get("decision_timeline_months"),
        "is_listing": is_listing, "has_system": has_system, "observations": observations, "cold": label == "Cold",
        "needs_hunter": rules.on("hunter_enabled") and label != "Cold" and bool(hunter_domain) and not has_dm,
    }


def hunter_contacts(emails: list[dict]) -> list[dict]:
    out = []
    for e in emails:
        conf = e.get("confidence") or 0
        out.append({
            "full_name": " ".join(x for x in [e.get("first_name"), e.get("last_name")] if x),
            "role": e.get("position") or "", "email": str(e.get("value") or "").lower(),
            "email_status": (e.get("verification") or {}).get("status") or ("likely" if conf >= 90 else "unverified"),
            "phone": e.get("phone_number") or "", "linkedin_url": e.get("linkedin") or "", "source": "hunter",
            "is_signal_author": False,
        })
    return out


_TITLES = re.compile(r"\b(mr|mrs|ms|miss|dr|md|prof|engr)\b\.?")


def gate(lead: dict, scored: dict, contacts: list[dict], rules: Rules, roles: RoleMatcher, now: datetime,
         prof: Profile = GENERAL) -> dict:
    """The "Qualified Gate" node. `lead` is the lead after scoring. Returns {lead: changes, contacts, status}."""
    # merge duplicate contacts (same name, or same email/phone when there is no name)
    seen: dict[str, dict] = {}
    for c in contacts:
        c = dict(c)
        c["priority"] = "" if c.get("is_office") else (c.get("priority") or roles.priority(c.get("role")))
        c["phone"] = norm_phone(c.get("phone"))
        nm = _TITLES.sub("", str(c.get("full_name") or "").lower())
        nm = re.sub(r"\s+", " ", re.sub(r"[^a-zঀ-৿ ]", "", nm)).strip()
        key = nm or str(c.get("email") or c.get("phone") or "").lower()
        if not key:
            continue
        old = seen.get(key)
        seen[key] = {**c, **{k: v for k, v in old.items() if v}} if old else c
    rank = {"P1": 1, "P2": 2, "P3": 3}
    merged = sorted(seen.values(), key=lambda c: (rank.get(c["priority"], 9), 0 if c.get("email") else 1))

    def reachable(c: dict) -> bool:
        return bool((c.get("email") and c.get("email_status") != "invalid") or c.get("phone"))

    def is_dm(c: dict) -> bool:
        return c["priority"] in ("P1", "P2")

    top = next((c for c in merged if is_dm(c) and reachable(c)), None)
    named_dm = next((c for c in merged if is_dm(c) and c.get("full_name")), None)
    office = next((c for c in merged if c.get("is_office") and reachable(c)), None)
    recipient = top or named_dm
    L: dict = {}
    if recipient:
        L.update(top_contact_name=recipient.get("full_name") or None, top_contact_role=recipient.get("role") or None,
                 top_contact_priority=recipient["priority"] or None)
    else:
        L.update(top_contact_name=None, top_contact_role=f"{prof.top_role} (via office)" if office else None,
                 top_contact_priority=None)
    email, phone, status_ = lead.get("email"), lead.get("phone"), lead.get("email_status")
    if top:
        email = top.get("email") or email
        status_ = (top.get("email_status") or "unverified") if top.get("email") else status_
        phone = top.get("phone") or phone
    elif office:
        email = email or office.get("email")
        phone = phone or office.get("phone")
        status_ = (status_ or office.get("email_status") or "unverified") if email else None
    phone = norm_phone(phone) or None
    L.update(email=email or None, phone=phone, email_status=status_ or None)
    if not lead.get("whatsapp") and is_bd_mobile(phone):
        L["whatsapp"] = phone

    office_ok = rules.on("listing_office_ok")
    fails: list[str] = []
    can_reach = bool(top) or (office_ok and bool(office))
    need = lead.get("need_score") or 0
    if scored["is_listing"]:
        if scored["has_system"]:
            fails.append("already uses a similar system")
        if need < rules.num("listing_need_min", 15):
            fails.append("need too low (listing)")
        if not can_reach:
            fails.append("no P1/P2 decision maker with contact" if office else "no email or phone found")
        status = "qualified" if not fails else ("needs_check" if len(fails) == 1 and not can_reach else "nurture")
    else:
        if not top:
            fails.append("no P1/P2 decision maker with contact")
        if need < rules.num("need_min", 25):
            fails.append("need too low")
        timeline = scored.get("timeline")
        soon = (lead.get("urgency_score") or 0) >= rules.num("urgency_min", 15) or (timeline is not None and float(timeline) <= 3)
        if not soon:
            fails.append("no sign of decision within 3 months")
        if not fails:
            status = "qualified"
        elif len(fails) == 1 and (not soon or (not top and (office or named_dm))):
            status = "needs_check"
        else:
            status = "nurture"
    L.update(
        is_qualified={"qualified": "yes", "needs_check": "needs_check"}.get(status, "no"),
        gate_fail_reason="; ".join(fails) or None,
        qualified_at=now if status == "qualified" else None,
    )
    return {"lead": L, "contacts": merged, "status": status}
