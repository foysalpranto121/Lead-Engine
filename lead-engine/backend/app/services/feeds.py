"""Scraping tools the company already uses, read as lead feeds: Octoparse tasks and Web Scraper (webscraper.io)
sitemaps. The company builds the task or sitemap in that tool; the scouts collect its new rows every turn.

Octoparse OpenAPI (https://openapi.octoparse.com, header x-api-key: op_sk_...): GET /taskGroup (test),
GET /data/notexported?taskId=&size= (rows in data.data), POST /data/markexported {taskId}, and on Professional
plans POST /cloudextraction/start {taskId}.
Web Scraper Cloud (https://api.webscraper.io/api/v1, Authorization: Bearer <token>): GET /sitemaps (test),
GET /scraping-jobs?sitemap_id=&status=finished, GET /scraping-job/{id}/json (one JSON object a line),
POST /scraping-job {sitemap_id, request_interval, page_load_delay, proxy, start_urls}.

Instant Data Scraper has no API: its CSV goes through Import / Export.
"""

from __future__ import annotations

import json
import re

import httpx

from app.agents.scout_logic import SOCIAL, domain_of
from app.services.profile import Profile

OCTO = "https://openapi.octoparse.com"
WS = "https://api.webscraper.io/api/v1"
MAX_ROWS = 500


class FeedError(Exception):
    def __init__(self, code: str, message: str = ""):
        super().__init__(message or code)
        self.code = code  # denied | plan | http | bad_answer


def _check(r: httpx.Response, what: str) -> dict:
    if r.status_code in (401, 403):
        raise FeedError("denied", f"{what}: HTTP {r.status_code} (key refused or plan without API)")
    if r.status_code == 429:
        raise FeedError("http", f"{what}: too many requests")
    if r.status_code >= 400:
        raise FeedError("http", f"{what}: HTTP {r.status_code} {r.text[:160]}")
    try:
        return r.json()
    except ValueError as exc:
        raise FeedError("bad_answer", f"{what}: not JSON") from exc


# ---------- Octoparse ----------

async def octo_test(client: httpx.AsyncClient, key: str) -> str:
    data = _check(await client.get(f"{OCTO}/taskGroup", headers={"x-api-key": key}), "Octoparse")
    groups = data.get("data") or []
    return f"{len(groups)} task group(s)"


async def octo_new_rows(client: httpx.AsyncClient, key: str, task_id: str, size: int = MAX_ROWS) -> list[dict]:
    """Rows never exported before (mark them with octo_mark_exported once they are stored)."""
    data = _check(await client.get(f"{OCTO}/data/notexported", params={"taskId": task_id, "size": size},
                                   headers={"x-api-key": key}), "Octoparse data")
    rows = (data.get("data") or {}).get("data") or []
    return [r for r in rows if isinstance(r, dict)]


async def octo_mark_exported(client: httpx.AsyncClient, key: str, task_id: str) -> None:
    _check(await client.post(f"{OCTO}/data/markexported", json={"taskId": task_id}, headers={"x-api-key": key}),
           "Octoparse mark exported")


async def octo_start(client: httpx.AsyncClient, key: str, task_id: str) -> str:
    """Starts a cloud run so the next turn has fresh rows (Professional and Enterprise plans)."""
    data = _check(await client.post(f"{OCTO}/cloudextraction/start", json={"taskId": task_id},
                                    headers={"x-api-key": key}), "Octoparse cloud start")
    return str((data.get("data") or {}).get("status") or "started")


# ---------- Web Scraper Cloud ----------

def _ws_headers(token: str) -> dict:
    return {"Authorization": f"Bearer {token}", "Accept": "application/json"}


async def ws_test(client: httpx.AsyncClient, token: str) -> str:
    data = _check(await client.get(f"{WS}/sitemaps", params={"page": 1}, headers=_ws_headers(token)), "Web Scraper")
    return f"{data.get('total', len(data.get('data') or []))} sitemap(s)"


async def ws_latest_finished(client: httpx.AsyncClient, token: str, sitemap_id: str) -> dict | None:
    data = _check(await client.get(f"{WS}/scraping-jobs", params={"sitemap_id": sitemap_id, "status": "finished"},
                                   headers=_ws_headers(token)), "Web Scraper jobs")
    jobs = [j for j in data.get("data") or [] if isinstance(j, dict)]
    return max(jobs, key=lambda j: int(j.get("id") or 0)) if jobs else None


async def ws_rows(client: httpx.AsyncClient, token: str, job_id: int) -> list[dict]:
    r = await client.get(f"{WS}/scraping-job/{job_id}/json", headers=_ws_headers(token))
    if r.status_code >= 400:
        _check(r, "Web Scraper data")
    out = []
    for line in r.text.splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            row = json.loads(line)
        except ValueError:
            continue
        if isinstance(row, dict):
            out.append(row)
        if len(out) >= MAX_ROWS:
            break
    return out


async def ws_start(client: httpx.AsyncClient, token: str, sitemap_id: str, start_urls: list[str] | None = None,
                   proxy: str = "datacenter-us") -> int:
    body: dict = {"sitemap_id": int(sitemap_id), "request_interval": 2000, "page_load_delay": 2000, "proxy": proxy}
    if start_urls:
        body["start_urls"] = start_urls[:200]
    data = _check(await client.post(f"{WS}/scraping-job", json=body, headers=_ws_headers(token)), "Web Scraper start")
    return int((data.get("data") or {}).get("id") or 0)


# ---------- rows to leads ----------

_KEYS = {
    "name": ("name", "title", "company", "company name", "business", "business name", "organisation", "organization",
             "institution", "school", "place", "listing"),
    "phone": ("phone", "phone number", "telephone", "tel", "mobile", "contact number", "contact", "whatsapp"),
    "email": ("email", "e-mail", "mail", "email address"),
    "website": ("website", "web", "site", "homepage", "url", "link", "domain"),
    "address": ("address", "full address", "location", "street"),
    "city": ("city", "town", "district", "area", "locality"),
    "country": ("country", "country code"),
    "category": ("category", "categories", "type", "industry", "sector"),
    "facebook": ("facebook", "facebook page", "fb"),
}


def _norm_key(k: str) -> str:
    return re.sub(r"[_\-\s]+", " ", str(k).lower()).strip()


def _pick(row: dict, field: str) -> str:
    keys = {_norm_key(k): v for k, v in row.items()}
    for want in _KEYS[field]:
        if want in keys and str(keys[want] or "").strip():
            return str(keys[want]).strip()
    # columns like "Company Name 2" or "phone_1"
    for k, v in keys.items():
        if any(k.startswith(w) for w in _KEYS[field]) and str(v or "").strip():
            return str(v).strip()
    return ""


def rows_to_leads(rows: list[dict], *, source: str, source_url: str, country: str | None, prof: Profile) -> list[dict]:
    """Feed rows to new-lead candidates. Columns are matched by their usual names (Name, Phone, Website ...)."""
    out = []
    for row in rows:
        name = _pick(row, "name")
        if not name or len(name) > 200:
            continue
        category = _pick(row, "category")
        if prof.skipped(name) or (category and not prof.matches(f"{category} {name}")):
            continue
        website = _pick(row, "website")
        fb = _pick(row, "facebook")
        dom = domain_of(website)
        if dom and SOCIAL.search(dom):
            if re.search(r"facebook|fb\.", dom):
                fb = fb or website
            website, dom = "", ""
        city = _pick(row, "city")
        address = _pick(row, "address")
        extra = "; ".join(f"{k}: {str(v)[:120]}" for k, v in row.items() if str(v or "").strip())[:1200]
        out.append({
            "source": source, "source_url": source_url, "signal_type": "listing",
            "post_text": f"Row from {source.replace('_', ' ')}: {extra}",
            "institution_name": name, "city": city or "", "country": (_pick(row, "country") or country or "")[:2].upper(),
            "website": website, "phone": _pick(row, "phone"), "email": _pick(row, "email").lower(),
            "fb_page_url": fb, "address": address, "category": category,
            "dedupe_key": dom or f"{name}|{city or address}".lower(),
        })
    return out
