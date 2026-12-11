"""Rafi's rules, ported line by line from the n8n "01 Lead Collector" Code nodes. Pure functions: easy to test."""

import math
import re
from datetime import datetime
from urllib.parse import quote, unquote

from app.services.apify import PRICE
from app.services.crawler import is_bd_mobile, norm_phone
from app.services.leads import dedupe_key_for
from app.services.profile import GENERAL, Profile
from app.services.rules import Rules

DAY = 86400.0

SOCIAL = re.compile(
    r"(^|\.)(facebook\.com|fb\.com|fb\.me|instagram\.com|youtube\.com|youtu\.be|linkedin\.com|wa\.me|whatsapp\.com"
    r"|twitter\.com|x\.com|google\.com|goo\.gl|g\.page|linktr\.ee|tiktok\.com)$"
)
def domain_of(u: str | None) -> str:
    m = re.match(r"^(?:[a-z]+://)?(?:www\.|m\.|web\.)?([^/?#:\s]+)", str(u or "").strip().lower())
    return m.group(1) if m else ""


def key_url(u: str | None) -> str:
    s = re.sub(r"^https?://(www\.|m\.|web\.)?", "", str(u or "").lower())
    return re.sub(r"/+$", "", re.sub(r"[?#].*$", "", s))


def _ts(value) -> float:
    if isinstance(value, datetime):
        return value.timestamp()
    return 0.0


# ---------- Plan sources: rotation and the Apify budget ----------

def plan_sources(sources: list[dict], rules: Rules, usage: dict | None, now: datetime) -> dict:
    """`sources`: [{id, type, value, active, last_run_at}]. `usage`: Apify /users/me/limits data, or None."""
    active = [s for s in sources if s.get("active", True)]

    def rows_of(t: str) -> list[dict]:
        return [s for s in active if str(s.get("type") or "").strip() == t and str(s.get("value") or "").strip()]

    def vals(t: str) -> list[str]:
        return [str(s["value"]).strip() for s in rows_of(t)]

    now_ts = now.timestamp()
    repeat = rules.num("search_repeat_days", 30) * DAY

    def due(rows: list[dict]) -> list[dict]:
        ok = [r for r in rows if now_ts - _ts(r.get("last_run_at")) >= repeat]
        return sorted(ok, key=lambda r: _ts(r.get("last_run_at")))

    # Spend at the pace of the monthly limit: allowed so far = monthly x (part of the cycle gone + 1 day) - used.
    usage = usage or {}
    lim = usage.get("limits") or {}
    cur = usage.get("current") or {}
    cycle = usage.get("monthlyUsageCycle") or {}
    plan_limit = _float(lim.get("maxMonthlyUsageUsd"))
    used = _float(cur.get("monthlyUsageUsd"))
    c_start, c_end = _iso_ts(cycle.get("startAt")), _iso_ts(cycle.get("endAt"))
    monthly = rules.num("apify_monthly_budget", plan_limit if plan_limit and plan_limit > 0 else 5)
    if plan_limit and plan_limit > 0:
        monthly = min(monthly, plan_limit)
    run_cap = rules.num("apify_run_budget", 0.6)
    allowance = run_cap
    if used is not None and c_start and c_end and c_end > c_start:
        part = min(1.0, (now_ts - c_start + DAY) / (c_end - c_start))
        allowance = max(0.0, min(run_cap, monthly * part - used))
        pace = f"Apify: ${used:.2f} of ${monthly:.2f} used this month, ${allowance:.2f} allowed for this run"
    else:
        pace = f"Apify usage could not be read: up to ${run_cap:.2f} for this run"

    maps_max = int(_num_or(vals("maps_max_per_query")[:1], 20))
    fbs_max = max(1, rules.int("fb_search_max", 10))
    fb_enrich = rules.on("fb_enrich")
    pages_reserve = 5 * PRICE["fb_page"] if fb_enrich else 0.0  # about 5 Facebook pages per Maps search
    cost = {
        "maps": PRICE["start"] + maps_max * PRICE["place"] + pages_reserve,
        "fbs": 2 * PRICE["start"] + fbs_max * (PRICE["fb_result"] + PRICE["fb_page"]),
    }
    left = allowance
    reserved = 0.0
    waiting: list[str] = []

    def pick(rows: list[dict], max_n: int, kind: str, label: str) -> list[dict]:
        nonlocal left, reserved
        out: list[dict] = []
        for r in rows:
            if len(out) >= max_n:
                break
            if cost[kind] > left + 1e-9:
                waiting.append(f'{label} "{str(r["value"]).strip()}" (budget)')
                continue
            out.append(r)
            left -= cost[kind]
            if kind == "maps":
                reserved += pages_reserve
        return out

    maps_due = due(rows_of("maps_query"))
    fbs_due = due(rows_of("fb_search"))
    maps = pick(maps_due, max(0, rules.int("maps_queries_per_run", 2)), "maps", "Maps")
    fbs = pick(fbs_due, max(0, rules.int("fb_search_per_run", 1)), "fbs", "Facebook search")
    # Maps look-ups of hiring institutions (bdjobs): up to jobs_maps_max, from half of what is left.
    jobs_on = bool(vals("bdjobs_query")) and rules.on("jobs_maps_lookup")
    jobs_max = 0
    if jobs_on:
        jobs_max = max(0, min(rules.int("jobs_maps_max", 15), math.floor(max(0.0, left - PRICE["start"]) * 0.5 / PRICE["place"])))
    left -= PRICE["start"] + jobs_max * PRICE["place"] if jobs_max else 0
    pages_budget = max(0.0, left + reserved)

    def cap_of(est: float, minimum: float) -> float:  # Apify stops a run at maxTotalChargeUsd
        return round(max(minimum, est * 1.3 + 0.01), 3)

    caps = {"maps": cap_of(len(maps) * maps_max * PRICE["place"], 0.5),
            "fbs": cap_of(len(fbs) * fbs_max * PRICE["fb_result"], 0.024)}
    maps_country = (vals("maps_country")[:1] or [""])[0].strip().lower()
    maps_contacts = (vals("maps_scrape_contacts")[:1] or ["no"])[0].strip().lower() == "yes"
    job_queries = vals("bdjobs_query")
    note = " | ".join(x for x in [
        pace,
        f"Maps: {len(maps)} of {len(maps_due)} due ({len(rows_of('maps_query'))} active)",
        f"Facebook search: {len(fbs)} of {len(fbs_due)} due",
        f"job look-ups: up to {jobs_max}",
        ("waiting for budget: " + ", ".join(waiting[:6]) + (" ..." if len(waiting) > 6 else "")) if waiting else "",
    ] if x)
    maps_body = {"searchStringsArray": [str(r["value"]).strip() for r in maps], "maxCrawledPlacesPerSearch": maps_max,
                 "language": "en", "skipClosedPlaces": True}
    if maps_country:
        maps_body["countryCode"] = maps_country
    if maps_contacts:
        maps_body["scrapeContacts"] = True
    fbs_body = {"categories": [str(r["value"]).strip() for r in fbs], "locations": [], "searchType": "pages",
                "resultsLimit": fbs_max * max(1, len(fbs))}
    estimate = (cost["maps"] * len(maps) + cost["fbs"] * len(fbs)
                + ((PRICE["start"] + jobs_max * PRICE["place"]) if jobs_max else 0.0))
    return {
        "note": note, "allowance": round(allowance, 3), "monthly": round(monthly, 2),
        "used": round(used, 3) if used is not None else None,
        "maps": [r.get("id") for r in maps], "maps_queries": maps_body["searchStringsArray"],
        "fbs": [r.get("id") for r in fbs], "fb_queries": fbs_body["categories"],
        "maps_body": maps_body, "fbs_body": fbs_body, "maps_country": maps_country,
        "job_queries": job_queries, "jobs_max": jobs_max, "pages_budget": round(pages_budget, 3), "caps": caps,
        "estimate_usd": round(estimate, 3), "waiting": waiting,
    }


def _float(v) -> float | None:
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return f if math.isfinite(f) else None


def _num_or(values: list[str], default: float) -> float:
    if not values:
        return default
    f = _float(values[0])
    return f if f is not None and str(values[0]).strip() else default


def _iso_ts(v) -> float | None:
    if not v:
        return None
    try:
        return datetime.fromisoformat(str(v).replace("Z", "+00:00")).timestamp()
    except ValueError:
        return None


# ---------- Google Maps places -> leads ----------

def normalize_maps(places: list[dict], prof: Profile = GENERAL) -> list[dict]:
    """Places that may be customers: their category or name holds one of the company's words."""
    out = []
    for p in places:
        if not p.get("title") or p.get("permanentlyClosed") or p.get("temporarilyClosed"):
            continue
        cats = [c for c in [p.get("categoryName"), *(p.get("categories") or [])] if c]
        cat_text = ", ".join(dict.fromkeys(str(c) for c in cats))
        if cat_text and not prof.matches(cat_text + " " + str(p["title"])):
            continue
        if prof.skipped(p["title"]):
            continue
        website = str(p.get("website") or "").strip()
        fb = ""
        d0 = domain_of(website)
        if d0 and SOCIAL.search(d0):
            if re.search(r"facebook|fb\.", d0):
                fb = website
            website = ""
        fb = fb or ((p.get("facebooks") or [""])[0] if isinstance(p.get("facebooks"), list) else "") or ""
        dom = domain_of(website)
        emails = [str(e).lower() for e in (p.get("emails") or [])]
        phones = [x for x in (norm_phone(v) for v in [p.get("phoneUnformatted"), p.get("phone"), *(p.get("phones") or [])]) if x]
        city = p.get("city") or ""
        out.append({
            "source": "google_maps", "source_url": p.get("url") or "", "signal_type": "listing",
            "post_text": f"Google Maps listing: {p['title']}. Category: {cat_text}. Address: {p.get('address') or ''}. "
                         f"Rating {p.get('totalScore') if p.get('totalScore') is not None else '-'} "
                         f"({p.get('reviewsCount') or 0} reviews). "
                         f"Website: {website or ('none, only a Facebook page' if fb else 'none')}.",
            "institution_name": p["title"], "city": city, "country": p.get("countryCode") or "",
            "website": website, "phone": next((x for x in phones if is_bd_mobile(x)), phones[0] if phones else ""),
            "email": emails[0] if emails else "", "fb_page_url": fb,
            # own domain if there is one; otherwise name + city (a Facebook link is not a unique key)
            "dedupe_key": dom or f"{p['title']}|{city}".lower(),
        })
    return out


def fb_pages_to_read(leads: list[dict], known: "Known", rules: Rules, pages_budget: float) -> tuple[list[str], float]:
    """Facebook pages of new Maps places, within fb_max_pages and the budget left ($0.012 a page)."""
    if not rules.on("fb_enrich"):
        return [], 0.0
    cap = min(rules.int("fb_max_pages", 30) if rules.num("fb_max_pages", 30) > 0 else 30,
              math.floor(pages_budget / PRICE["fb_page"]))
    urls: list[str] = []
    for lead in leads:
        if known.has_lead(lead):
            continue
        u = str(lead.get("fb_page_url") or "").strip()
        if re.search(r"facebook\.com/", u, re.I) and u not in urls:
            urls.append(u)
    urls = urls[: max(0, cap)]
    return urls, round(max(0.02, len(urls) * PRICE["fb_page"] * 1.3 + 0.01), 3)


def _pages_by_url(pages: list[dict]) -> dict[str, dict]:
    by: dict[str, dict] = {}
    for p in pages:
        if not p or p.get("error") or not (p.get("facebookUrl") or p.get("pageUrl")):
            continue
        for u in (p.get("facebookUrl"), p.get("pageUrl"), p.get("inputUrl"), p.get("url")):
            if u:
                by[key_url(u)] = p
    return by


def _about(p: dict) -> str:
    raw = p.get("intro") or (" ".join(p["info"]) if isinstance(p.get("info"), list) else "") or ""
    return re.sub(r"\s+", " ", str(raw))[:400]


def add_fb_info(leads: list[dict], pages: list[dict]) -> list[dict]:
    by = _pages_by_url(pages)
    out = []
    for lead in leads:
        lead = dict(lead)
        p = by.get(key_url(lead["fb_page_url"])) if lead.get("fb_page_url") else None
        if p:
            lead["phone"] = lead.get("phone") or norm_phone(p.get("phone"))
            wa = norm_phone(p.get("whatsapp_number") or p.get("wa_number"))
            if wa and not lead.get("whatsapp"):
                lead["whatsapp"] = wa
            lead["email"] = lead.get("email") or str(p.get("email") or "").lower().strip()
            site = str(p.get("website") or ((p.get("websites") or [""])[0] if isinstance(p.get("websites"), list) else "") or "").strip()
            if not lead.get("website") and site and not SOCIAL.search(domain_of(site)):
                lead["website"] = site  # the dedupe key stays the same on purpose
            cats = p.get("categories") if isinstance(p.get("categories"), list) else []
            about = _about(p)
            lead["post_text"] = (
                f"{lead['post_text']} Facebook page \"{p.get('title') or ''}\": "
                f"{p.get('likes') if p.get('likes') is not None else '-'} likes, "
                f"{p.get('followers') if p.get('followers') is not None else '-'} followers"
                f"{', ' + ', '.join(map(str, cats)) if cats else ''}{', ' + p['address'] if p.get('address') else ''}."
                f"{' About: ' + about if about else ''}"
            )
        out.append(lead)
    return out


# ---------- bdjobs job posts -> leads ----------

ROLE_HINT = re.compile(
    r"\b(it|ict|computer|software|system|network|mis|accounts?|accountant|admin|administration|administrative|office"
    r"|registrar|coordinator|operator|data entry|front desk|reception|principal|head|manager|director|campus)\b",
    re.I,
)
def parse_bdjobs(lines: list[str], query: str, known: "Known", prof: Profile = GENERAL) -> list[dict]:
    """bdjobs list text, one card per job: title / employer / (description) / location / "Deadline 31 Dec 2026"."""
    out: list[dict] = []
    seen: set[str] = set()
    in_title = prof.org_in_title()
    start = next((i for i, s in enumerate(lines) if re.match(r"^10 20 30", s)), -1) + 1
    for k in range(start, len(lines)):
        if re.match(r"^Deadline:\s", lines[k]):
            start = k + 1
            continue
        m = re.match(r"^Deadline\s+(\d{1,2}\s+\w+\s+\d{4})", lines[k])
        if not m or k - start < 3 or k - start > 5:
            continue
        title, employer, loc = lines[start], lines[start + 1], lines[k - 1]
        org = employer
        if not prof.matches(org):
            # a group or agency hiring for a customer, named in the title
            t = next((mm.group(1) for rx in in_title if (mm := rx.search(title))), None)
            if not t:
                continue
            org = re.sub(r"\s+I\s+.*$", "", t).strip()
        if not org or len(org) > 100 or prof.job_skipped(org):
            continue
        key = f"{org}|{loc}".lower()
        if key in seen:
            continue
        seen.add(key)
        strong = bool(ROLE_HINT.search(title))
        out.append({
            "source": "bdjobs", "source_url": f"https://www.bdjobs.com/h/jobs?txtsearch={quote(org)}",
            "signal_type": "hiring",
            "post_text": f'Job post on bdjobs.com (search "{query}"): "{title}" at {org}'
                         f"{' (posted by ' + employer + ')' if org != employer else ''} ({loc}), deadline {m.group(1)}."
                         + (" The role is in IT, admin, accounts or management: a sign they are investing in how the "
                            "organisation is run." if strong else ""),
            "institution_name": org, "city": loc, "country": "BD", "dedupe_key": key,
            "maps_query": f"{org}, {loc}", "is_new": not known.has_key(key),
        })
    return out


def add_maps_info_to_jobs(jobs: list[dict], places: list[dict], looked: set[str] | None) -> list[dict]:
    """Adds Maps facts to job leads. New institutions not looked up this run (budget) wait for a later run."""
    by_search = {str(p["searchString"]).lower(): p for p in places if p and p.get("title") and p.get("searchString")}
    out = []
    for j in jobs:
        if looked is not None and j.get("is_new") and str(j["maps_query"]).lower() not in looked:
            continue
        j = dict(j)
        p = by_search.get(str(j.pop("maps_query")).lower())
        j.pop("is_new", None)
        if p:
            website = str(p.get("website") or "").strip()
            d = domain_of(website)
            if d and SOCIAL.search(d):
                if re.search(r"facebook|fb\.", d):
                    j["fb_page_url"] = website
                website = ""
            j["website"] = website
            j["phone"] = norm_phone(p.get("phoneUnformatted") or p.get("phone"))
            j["post_text"] += (f" Google Maps: {p['title']}, {p.get('categoryName') or ''}, {p.get('address') or ''}, "
                               f"rating {p.get('totalScore') if p.get('totalScore') is not None else '-'} "
                               f"({p.get('reviewsCount') or 0} reviews).")
        out.append(j)
    return out


# ---------- Facebook page search -> leads ----------

CITIES = [
    (re.compile(r"savar|ashulia", re.I), "Savar"), (re.compile(r"gazipur|tongi", re.I), "Gazipur"),
    (re.compile(r"narayanganj|narayangonj", re.I), "Narayanganj"),
    (re.compile(r"chattogram|chittagong", re.I), "Chattogram"), (re.compile(r"sylhet", re.I), "Sylhet"),
    (re.compile(r"rajshahi", re.I), "Rajshahi"), (re.compile(r"khulna", re.I), "Khulna"),
    (re.compile(r"barishal|barisal", re.I), "Barishal"), (re.compile(r"rangpur", re.I), "Rangpur"),
    (re.compile(r"mymensingh", re.I), "Mymensingh"), (re.compile(r"cumilla|comilla", re.I), "Cumilla"),
    (re.compile(r"bogura|bogra", re.I), "Bogura"), (re.compile(r"jashore|jessore", re.I), "Jashore"),
    (re.compile(r"cox.?s bazar", re.I), "Cox's Bazar"),
    (re.compile(r"dhaka|mirpur|uttara|dhanmondi|gulshan|banani|mohammadpur|jatrabari|badda|motijheel|lalbagh"
                r"|keraniganj|wari|rampura|khilgaon|pallabi|cantonment|bashundhara|ঢাকা", re.I), "Dhaka"),
]


def city_of(s: str) -> str:
    return next((name for rx, name in CITIES if rx.search(s)), "")


def page_id(u: str | None) -> str:
    m = re.search(r"(?:/|id=)(\d{8,})(?:/|$|&)", str(u or ""))
    return m.group(1) if m else ""


def norm_name(s: str | None) -> str:
    first = re.split(r"[,({\[|–]| - ", str(s or ""))[0]
    return re.sub(r"[^a-z0-9ঀ-৿]+", " ", first.lower()).strip()


def new_fb_pages(results: list[dict], known: "Known", prof: Profile = GENERAL) -> list[dict]:
    found: list[dict] = []
    seen: set[str] = set()
    for p in results:
        if not p or p.get("error"):
            continue
        url = str(p.get("url") or p.get("pageUrl") or "").strip()
        name = str(p.get("name") or p.get("title") or "").strip()
        if not url or not name or not re.search(r"facebook\.com/", url, re.I):
            continue
        # pages about a customer that are not the customer itself (alumni, fans, news ...) are skipped
        if not prof.matches(name) or prof.skipped(name) or prof.skipped(url.replace("-", " ")):
            continue
        pid = str(p.get("id") or page_id(url) or "")
        k, n = key_url(url), norm_name(name)
        if k in seen or known.has_fb(k, pid, n):
            continue
        seen.add(k)
        q = (re.search(r"[?&]q=([^&#]+)", str(p.get("facebookUrl") or "")) or [None, ""])[1]
        try:
            query = unquote(q.replace("+", " "))
        except ValueError:
            query = q
        found.append({"url": url, "name": name, "id": pid, "query": query})
    return found


def normalize_fb_search(found: list[dict], pages: list[dict], prof: Profile = GENERAL) -> list[dict]:
    by = _pages_by_url(pages)
    out = []
    for f in found:
        p = by.get(key_url(f["url"]))
        if not p:
            continue
        cats = [str(c) for c in (p.get("categories") if isinstance(p.get("categories"), list) else [p.get("category")]) if c]
        if cats and not prof.matches(" ".join(cats)):  # e.g. a shop or a person with a matching word in the name
            continue
        phones = [x for x in (norm_phone(v) for v in [p.get("phone"), *(p.get("phones") or [])]) if x]
        wa = norm_phone(p.get("whatsapp_number") or p.get("wa_number"))
        email = str(p.get("email") or "").lower().strip()
        website = str(p.get("website") or ((p.get("websites") or [""])[0] if isinstance(p.get("websites"), list) else "") or "").strip()
        if website and SOCIAL.search(domain_of(website)):
            website = ""
        phone = next((x for x in phones if is_bd_mobile(x)), phones[0] if phones else "") or wa
        if not phone and not email and not website:
            continue  # nothing to reach them with
        title = str(p.get("title") or f["name"]).strip()
        about = _about(p)
        dom = domain_of(website)
        fb_url = str(p.get("facebookUrl") or p.get("pageUrl") or f["url"])
        out.append({
            "source": "facebook_search", "source_url": fb_url, "signal_type": "listing",
            "post_text": f"Facebook page: {title}. Category: {', '.join(cats) or '-'}. Address: {p.get('address') or '-'}. "
                         f"{p.get('likes') if p.get('likes') is not None else '-'} likes, "
                         f"{p.get('followers') if p.get('followers') is not None else '-'} followers. "
                         f"Website: {website or 'none, only a Facebook page'}."
                         f"{' About: ' + about if about else ''} Found by Facebook search \"{f['query']}\".",
            "institution_name": title, "city": city_of(f"{p.get('address') or ''} {title} {f['query']}"), "country": "BD",
            "website": website, "phone": phone, "whatsapp": wa, "email": email, "fb_page_url": fb_url,
            # own domain if there is one (same key as a Maps lead with that website); otherwise the page id
            "dedupe_key": dom or f"fb:{f['id'] or key_url(fb_url)}",
        })
    return out


# ---------- what is already known, and the dedupe step ----------

class Known:
    """Keys of the leads already in the database, in every form the old and new code wrote them."""

    def __init__(self, leads: list[dict]):
        self.keys: set[str] = set()
        self.fb: set[str] = set()
        for lead in leads:
            k = str(lead.get("dedupe_key") or "").lower()
            if k:
                self.keys.add(k)
                self.fb.add(k)
                if "|" in k:  # n8n wrote name|city; the import page writes it as plain words
                    name, city = k.split("|", 1)
                    alt = dedupe_key_for(None, name, city)
                    if alt:
                        self.keys.add(alt)
            if lead.get("fb_page_url"):
                self.fb.add(key_url(lead["fb_page_url"]))
                pid = page_id(lead["fb_page_url"])
                if pid:
                    self.fb.add("id:" + pid)
            n = norm_name(lead.get("institution_name"))
            if len(n) >= 8:
                self.fb.add("nm:" + n)

    def has_key(self, key: str) -> bool:
        k = str(key or "").lower()
        if not k:
            return False
        if k in self.keys:
            return True
        if "|" in k:
            name, city = k.split("|", 1)
            alt = dedupe_key_for(None, name, city)
            return bool(alt and alt in self.keys)
        return False

    def has_lead(self, lead: dict) -> bool:
        return self.has_key(lead.get("dedupe_key") or "")

    def has_fb(self, url_key: str, pid: str, name: str) -> bool:
        return (url_key in self.fb or (bool(pid) and ("id:" + pid in self.fb or "fb:" + pid in self.fb))
                or (len(name) >= 8 and "nm:" + name in self.fb))


def dedupe(candidates: list[dict], known: Known) -> list[dict]:
    """New institutions only; the same one twice in one run is one lead with a stacked signal."""
    seen: dict[str, dict] = {}
    for lead in candidates:
        key = str(lead.get("dedupe_key") or "").lower()
        if not key or known.has_key(key):
            continue
        if key in seen:
            s = seen[key]
            s["signal_count"] += 1
            s["post_text"] = (s["post_text"] + "\n---\n" + lead["post_text"])[:4000]
            continue
        seen[key] = {**lead, "dedupe_key": key, "signal_count": 1}
    return list(seen.values())
