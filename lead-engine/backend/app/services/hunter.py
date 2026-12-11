"""Hunter.io: emails of the people at a domain (one search each), and the account's monthly searches."""

import httpx

API = "https://api.hunter.io/v2"


class HunterError(Exception):
    pass


async def domain_search(client: httpx.AsyncClient, key: str, domain: str, limit: int = 10) -> list[dict]:
    r = await client.get(f"{API}/domain-search", params={"domain": domain, "limit": limit},
                         headers={"X-API-KEY": key}, timeout=httpx.Timeout(30.0))
    if r.status_code != 200:
        raise HunterError(f"HTTP {r.status_code}")
    return (r.json().get("data") or {}).get("emails") or []


async def account(client: httpx.AsyncClient, key: str) -> dict:
    r = await client.get(f"{API}/account", headers={"X-API-KEY": key}, timeout=httpx.Timeout(20.0))
    if r.status_code != 200:
        raise HunterError(f"HTTP {r.status_code}")
    return r.json().get("data") or {}


# Hunter's answer about one address, in our words: valid (deliverable), invalid (bounces), risky (accept-all
# servers, webmail, disposable), unknown (the server would not say; try later).
VERDICT = {"valid": "valid", "invalid": "invalid", "accept_all": "risky", "webmail": "valid", "disposable": "invalid",
           "unknown": "unknown"}


async def verify(client: httpx.AsyncClient, key: str, email: str) -> str:
    """Checks one address with Hunter's Email Verifier (uses a verification credit). 202 = still checking."""
    r = await client.get(f"{API}/email-verifier", params={"email": email}, headers={"X-API-KEY": key},
                         timeout=httpx.Timeout(40.0))
    if r.status_code == 202:
        return "unknown"
    if r.status_code != 200:
        raise HunterError(f"HTTP {r.status_code}")
    data = r.json().get("data") or {}
    verdict = VERDICT.get(str(data.get("status") or "").lower())
    if verdict is None:
        result = str(data.get("result") or "").lower()
        verdict = {"deliverable": "valid", "undeliverable": "invalid", "risky": "risky"}.get(result, "unknown")
    return verdict
