"""Google Places API (New) Text Search: Google's own business search, any country.

POST https://places.googleapis.com/v1/places:searchText with X-Goog-Api-Key and X-Goog-FieldMask. At most 20
places a page and 60 a query. The fields asked for decide the price: phone, website, rating and review count are
the "Text Search Enterprise" SKU (about $35 per 1,000 requests after 1,000 free a month); the key test asks only
for ids ("Essentials IDs Only", free).

Results are turned into the same shape as Apify's Google Maps places, so the rest of the pipeline treats both
the same way.
"""

from __future__ import annotations

import httpx

URL = "https://places.googleapis.com/v1/places:searchText"
FIELDS = ",".join(
    f"places.{f}" for f in (
        "id", "displayName", "formattedAddress", "addressComponents", "internationalPhoneNumber",
        "nationalPhoneNumber", "websiteUri", "types", "primaryType", "rating", "userRatingCount", "businessStatus",
        "googleMapsUri",
    )
) + ",nextPageToken"
PRICE_PER_REQUEST = 0.035  # Text Search Enterprise, first paid tier


class PlacesError(Exception):
    def __init__(self, code: str, message: str = ""):
        super().__init__(message or code)
        self.code = code  # no_key | denied | http


def _error(r: httpx.Response) -> PlacesError:
    try:
        e = r.json().get("error") or {}
    except ValueError:
        e = {}
    status = str(e.get("status") or "")
    msg = f"HTTP {r.status_code} {status} {str(e.get('message') or '')[:160]}".strip()
    return PlacesError("denied" if r.status_code in (401, 403) or status == "PERMISSION_DENIED" else "http", msg)


async def test(client: httpx.AsyncClient, key: str) -> str:
    """A free call (ids only): proves the key works and the Places API (New) is enabled."""
    r = await client.post(URL, json={"textQuery": "school in Dhaka", "pageSize": 1},
                          headers={"X-Goog-Api-Key": key, "X-Goog-FieldMask": "places.id"})
    if r.status_code != 200:
        raise _error(r)
    return "Places API (New) answers"


def _component(p: dict, kind: str, short: bool = False) -> str:
    for c in p.get("addressComponents") or []:
        if kind in (c.get("types") or []):
            return str(c.get("shortText" if short else "longText") or "")
    return ""


def to_maps_place(p: dict, query: str) -> dict:
    """A Places result in the shape of an Apify Google Maps place (title, categoryName, website, phone ...)."""
    types = [t.replace("_", " ") for t in (p.get("types") or [])]
    status = p.get("businessStatus") or ""
    city = (_component(p, "locality") or _component(p, "administrative_area_level_2")
            or _component(p, "administrative_area_level_1"))
    return {
        "title": (p.get("displayName") or {}).get("text") or "",
        "categoryName": (p.get("primaryType") or (p.get("types") or [""])[0] or "").replace("_", " "),
        "categories": types,
        "address": p.get("formattedAddress") or "",
        "city": city,
        "countryCode": _component(p, "country", short=True),
        "website": p.get("websiteUri") or "",
        "phone": p.get("internationalPhoneNumber") or p.get("nationalPhoneNumber") or "",
        "phoneUnformatted": p.get("internationalPhoneNumber") or "",
        "totalScore": p.get("rating"),
        "reviewsCount": p.get("userRatingCount") or 0,
        "url": p.get("googleMapsUri") or "",
        "permanentlyClosed": status == "CLOSED_PERMANENTLY",
        "temporarilyClosed": status == "CLOSED_TEMPORARILY",
        "searchString": query,
        "via": "google_places",
    }


async def search(client: httpx.AsyncClient, key: str, query: str, *, region: str | None = None,
                 max_results: int = 20) -> tuple[list[dict], int]:
    """Up to max_results places (max 60) for one text query. Returns (places, requests made)."""
    out: list[dict] = []
    token = None
    requests = 0
    while len(out) < min(60, max_results):
        body: dict = {"textQuery": query, "pageSize": min(20, max_results - len(out))}
        if region:
            body["regionCode"] = region.upper()
        if token:
            body["pageToken"] = token
        r = await client.post(URL, json=body, headers={"X-Goog-Api-Key": key, "X-Goog-FieldMask": FIELDS})
        requests += 1
        if r.status_code != 200:
            raise _error(r)
        data = r.json()
        out += [to_maps_place(p, query) for p in data.get("places") or []]
        token = data.get("nextPageToken")
        if not token:
            break
    return out[:max_results], requests
