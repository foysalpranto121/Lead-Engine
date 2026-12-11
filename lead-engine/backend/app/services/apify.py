"""Apify: the monthly usage (free to read) and actor runs (paid; every run carries a hard cost cap)."""

import httpx

API = "https://api.apify.com/v2"

MAPS = "compass~crawler-google-places"
FB_PAGES = "apify~facebook-pages-scraper"
FB_SEARCH = "apify~facebook-search-scraper"

# Price per result on the Apify free plan, a little rounded up (from the n8n collector).
PRICE = {"start": 0.002, "place": 0.005, "fb_result": 0.006, "fb_page": 0.012}


class ApifyError(Exception):
    pass


async def limits(client: httpx.AsyncClient, token: str) -> dict:
    r = await client.get(f"{API}/users/me/limits", headers={"Authorization": f"Bearer {token}"},
                         timeout=httpx.Timeout(20.0))
    if r.status_code != 200:
        raise ApifyError(f"HTTP {r.status_code}")
    return r.json().get("data") or {}


async def run_actor(client: httpx.AsyncClient, token: str, actor: str, body: dict, cap_usd: float,
                    timeout: float = 300.0) -> list[dict]:
    """Runs an actor and returns its results. Apify stops the run at `cap_usd` (maxTotalChargeUsd).
    No retry: a second try would pay twice."""
    r = await client.post(
        f"{API}/acts/{actor}/run-sync-get-dataset-items",
        params={"maxTotalChargeUsd": f"{cap_usd:.3f}"},
        headers={"Authorization": f"Bearer {token}"},
        json=body,
        timeout=httpx.Timeout(timeout),
    )
    if r.status_code not in (200, 201):
        raise ApifyError(f"{actor}: HTTP {r.status_code}")
    data = r.json()
    return [d for d in data if isinstance(d, dict)] if isinstance(data, list) else []
