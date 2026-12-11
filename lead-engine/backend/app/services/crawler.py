"""Reads an institution's website: homepage plus contact / leadership / people / about pages.

A port of the old n8n fetcher (/site), with plain HTTP only. Pages behind bot protection are left alone
(never worked around). Addresses inside a private network are refused, because a website on a lead can be
typed by anyone (an import, the website form).
"""

import asyncio
import html as htmlmod
import ipaddress
import re
import socket
from urllib.parse import unquote, urljoin, urlsplit

import dns.asyncresolver
import dns.exception
import dns.resolver
import httpx

from app.services.profile import GENERAL

UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"
PAGE_TIMEOUT = 20.0
MAX_BYTES = 2_000_000
MAX_REDIRECTS = 5

# Bot-protection pages (Cloudflare "Just a moment...") are not the site's content.
BLOCKED = re.compile(
    r"<title>\s*(just a moment|attention required|access denied|checking your browser|ddos-guard)"
    r"|performing security verification|cf-browser-verification",
    re.I,
)


class Refused(Exception):
    pass


async def _public_host(host: str) -> None:
    """Refuses hosts that resolve to a private, loopback or otherwise internal address."""
    try:
        ip = ipaddress.ip_address(host.strip("[]"))
        addrs = [ip]
    except ValueError:
        loop = asyncio.get_running_loop()
        try:
            infos = await loop.getaddrinfo(host, None, type=socket.SOCK_STREAM)
        except socket.gaierror as exc:
            raise Refused(f"host not found: {host}") from exc
        addrs = [ipaddress.ip_address(i[4][0].split("%")[0]) for i in infos]
    for a in addrs:
        if a.is_private or a.is_loopback or a.is_link_local or a.is_multicast or a.is_reserved or a.is_unspecified:
            raise Refused("address inside a private network")


async def fetch(client: httpx.AsyncClient, url: str) -> tuple[str, str]:
    """GET with manual redirects (each hop checked). Returns (html, final_url)."""
    for _ in range(MAX_REDIRECTS + 1):
        parts = urlsplit(url)
        if parts.scheme not in ("http", "https") or not parts.hostname:
            raise Refused("bad url")
        await _public_host(parts.hostname)
        async with client.stream(
            "GET", url, headers={"user-agent": UA, "accept-language": "en,bn;q=0.8"},
            timeout=httpx.Timeout(PAGE_TIMEOUT), follow_redirects=False,
        ) as r:
            if r.status_code in (301, 302, 303, 307, 308) and r.headers.get("location"):
                url = urljoin(url, r.headers["location"])
                continue
            if r.status_code >= 400:
                raise Refused(f"HTTP {r.status_code}")
            ctype = r.headers.get("content-type", "")
            if ctype and "html" not in ctype and "text" not in ctype:
                raise Refused(f"not a web page ({ctype.split(';')[0]})")
            buf = bytearray()
            async for chunk in r.aiter_bytes():
                buf.extend(chunk)
                if len(buf) >= MAX_BYTES:
                    break
            return bytes(buf).decode(r.encoding or "utf-8", errors="replace"), str(r.url)
    raise Refused("too many redirects")


async def get_page(client: httpx.AsyncClient, url: str) -> dict:
    try:
        text, final = await fetch(client, url)
    except Refused as exc:
        return {"html": "", "final_url": url, "via": "failed", "error": str(exc)[:200]}
    except (httpx.HTTPError, UnicodeError) as exc:
        return {"html": "", "final_url": url, "via": "failed", "error": f"{type(exc).__name__}"}
    if BLOCKED.search(text[:20000]):
        return {"html": "", "final_url": final, "via": "failed", "error": "blocked by bot protection"}
    if len(text) <= 300:
        return {"html": "", "final_url": final, "via": "failed", "error": "empty page"}
    return {"html": text, "final_url": final, "via": "plain", "error": ""}


# ---------- text and contact extraction ----------

_DROP = re.compile(r"<(script|style|noscript|svg|iframe|template)\b[\s\S]*?</\1\s*>", re.I)
_BREAK = re.compile(r"<(br|/p|/div|/li|/h\d|/tr|/section|/footer|/header)\b[^>]*>", re.I)


def html_to_text(html: str) -> str:
    s = _DROP.sub(" ", str(html))
    s = re.sub(r"<!--[\s\S]*?-->", " ", s)
    s = _BREAK.sub("\n", s)
    s = re.sub(r"<[^>]+>", " ", s)
    s = htmlmod.unescape(s).replace("\xa0", " ")
    s = re.sub(r"[ \t\r\f\v]+", " ", s)
    s = re.sub(r"\s*\n\s*", "\n", s)
    return re.sub(r"\n{2,}", "\n", s).strip()


JUNK_EMAIL = re.compile(
    r"(example\.|domain\.com|email\.com|yourdomain|sentry|wixpress|godaddy|\.png|\.jpe?g|\.gif|\.webp|\.svg|@2x|@3x"
    r"|noreply|no-reply|webmaster@|privacy@|u00|placeholder|test@)",
    re.I,
)
_EMAIL = re.compile(r"[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}", re.I)


def extract_emails(html: str, text: str) -> list[str]:
    raw = [m[7:] for m in re.findall(r"mailto:[^\"'?\s>]+", html, re.I)]
    raw += _EMAIL.findall(text) + _EMAIL.findall(html)
    out: list[str] = []
    for e in raw:
        try:
            e = unquote(e)
        except ValueError:
            pass
        e = re.sub(r"^[^a-z0-9]+|[^a-z]+$", "", e.lower())
        if re.fullmatch(r"[^@\s]+@[^@\s]+\.[a-z]{2,}", e) and not JUNK_EMAIL.search(e) and e not in out:
            out.append(e)
    return out[:15]


def norm_phone(p: str) -> str:
    """Bangladesh numbers to 880…; mobiles that lost the leading 0 are mended too. "" when unusable."""
    if re.search(r"#(error|n/a|value|ref|name)", str(p or ""), re.I):  # a broken spreadsheet cell
        return ""
    d = re.sub(r"[^\d+]", "", str(p or ""))
    if not d:
        return ""
    if d.startswith("+"):
        d = d[1:]
    if d.startswith("00"):
        d = d[2:]
    if re.fullmatch(r"1[3-9]\d{8}", d):
        d = "880" + d
    if re.fullmatch(r"0\d{8,10}", d):
        d = "88" + d
    return d if re.fullmatch(r"\d{9,15}", d) else ""


def is_bd_mobile(d: str | None) -> bool:
    return bool(re.fullmatch(r"8801[3-9]\d{8}", str(d or "")))


def extract_phones(html: str, text: str) -> list[str]:
    raw = [m[4:] for m in re.findall(r"tel:[^\"'\s>]+", html, re.I)]
    raw += re.findall(r"(?:\+?880[\s-]?|0)1[3-9]\d{2}[\s-]?\d{3}[\s-]?\d{3}", text)  # mobiles
    raw += re.findall(r"(?:\+?880[\s-]?|0)(?:2|[3-9]\d{1,2})[\s-]?\d{6,8}", text)  # land lines
    seen: list[str] = []
    for p in raw:
        n = norm_phone(p)
        if n and n not in seen:
            seen.append(n)
    return ([p for p in seen if is_bd_mobile(p)] + [p for p in seen if not is_bd_mobile(p)])[:8]


_FB_SKIP = re.compile(r"facebook\.com/(sharer|share|plugins|tr|dialog|login|policy|privacy|help|watch|groups/?$)", re.I)


def extract_social(html: str) -> dict:
    fb: list[str] = []
    for u in re.findall(r"https?://(?:www\.|m\.|web\.)?facebook\.com/[^\"'\s<>)]+", html, re.I):
        u = re.sub(r"/+$", "", re.sub(r"[?#].*$", "", u))
        if not _FB_SKIP.search(u) and u not in fb:
            fb.append(u)
    li: list[str] = []
    for u in re.findall(r"https?://(?:[a-z]{2,3}\.)?linkedin\.com/(?:company|school|in)/[^\"'\s<>)]+", html, re.I):
        u = re.sub(r"[?#].*$", "", u)
        if u not in li:
            li.append(u)
    return {"facebook": fb[:3], "linkedin": li[:3]}


# Signs of a system the organisation already runs (the company profile lists them), and how old the site is.


def extract_hints(html: str, text: str, systems_rx: re.Pattern | None = None) -> dict:
    systems_rx = systems_rx or GENERAL.system_pattern()
    powered: list[str] = []
    for s in re.findall(r"(?:powered|developed|designed|maintained|technical support)\s+by\s*:?\s*[^\n|©]{2,50}", text, re.I):
        s = s.strip()
        if s not in powered:
            powered.append(s)
    systems: list[str] = []
    for s in systems_rx.findall(text + " " + html[:200000]):
        s = s.lower()
        if s not in systems:
            systems.append(s)
    years = []
    for m in re.finditer(r"(?:©|copyright)\s*(?:\d{4}\s*[-–]\s*)?((?:19|20)\d{2})", text, re.I):
        years.append(int(m.group(1)))
    return {"powered_by": powered[:4], "system_hints": systems[:10], "copyright_year": max(years) if years else None}


# Which internal links are worth reading.
LINK_RULES = [
    (re.compile(r"contact|যোগাযোগ", re.I), "contact", 1),
    (re.compile(r"principal|head ?master|head ?teacher|headmistress|chairman|founder|director|message|বাণী|অধ্যক্ষ"
                r"|প্রধান শিক্ষক|চেয়ারম্যান", re.I), "leadership", 2),
    (re.compile(r"administration|management|governing|committee|board|leadership|our team|staff|faculty|teachers"
                r"|শিক্ষক|পরিচালনা", re.I), "people", 3),
    (re.compile(r"about|history|introduction|at a glance|overview|পরিচিতি|আমাদের", re.I), "about", 4),
]
_A = re.compile(r"<a\b[^>]*href\s*=\s*[\"']([^\"'#]+)[\"'][^>]*>([\s\S]*?)</a>", re.I)


def pick_links(html: str, base_url: str, max_links: int) -> list[dict]:
    base = urlsplit(base_url)
    if not base.hostname:
        return []
    host = base.hostname.removeprefix("www.")
    found: dict[str, dict] = {}
    for href, label_html in _A.findall(html):
        try:
            u = urlsplit(urljoin(base_url, htmlmod.unescape(href)))
        except ValueError:
            continue
        if u.scheme not in ("http", "https") or (u.hostname or "").removeprefix("www.") != host:
            continue
        if re.search(r"\.(pdf|jpe?g|png|gif|docx?|xlsx?|zip|rar|mp4)$", u.path, re.I):
            continue
        url = u._replace(fragment="").geturl()
        if url.rstrip("/") == base_url.rstrip("/"):
            continue
        try:
            path = unquote(u.path)
        except ValueError:
            path = u.path
        label = html_to_text(label_html)[:80] + " " + path
        for rx, kind, rank in LINK_RULES:
            if rx.search(label):
                old = found.get(url)
                if not old or rank < old["rank"]:
                    found[url] = {"url": url, "kind": kind, "rank": rank}
                break
    ordered = sorted(found.values(), key=lambda link: link["rank"])
    out: list[dict] = []
    kinds: set[str] = set()
    for link in ordered:  # one link per kind first, then fill up by rank
        if link["kind"] not in kinds and len(out) < max_links:
            out.append(link)
            kinds.add(link["kind"])
    for link in ordered:
        if link not in out and len(out) < max_links:
            out.append(link)
    return out


_mx_cache: dict[str, bool | None] = {}


async def has_mx(domain: str) -> bool | None:
    """Does the domain accept mail? True / False / None (could not tell). Free; catches dead domains."""
    domain = domain.lower().strip(".")
    if domain in _mx_cache:
        return _mx_cache[domain]
    resolver = dns.asyncresolver.Resolver()
    resolver.lifetime = 5.0
    try:
        answer = await resolver.resolve(domain, "MX")
        result: bool | None = len(answer) > 0
    except (dns.resolver.NXDOMAIN, dns.resolver.NoAnswer):
        result = False
    except (dns.exception.DNSException, OSError):
        result = None
    _mx_cache[domain] = result
    return result


async def read_site(client: httpx.AsyncClient, target: str, max_pages: int = 4,
                    systems_rx: re.Pattern | None = None) -> dict:
    result = {
        "ok": False, "url": target, "final_url": target, "via": "failed", "error": "", "title": "", "pages": [],
        "text": "", "emails": [], "phones": [], "facebook": [], "linkedin": [], "powered_by": [], "system_hints": [],
        "copyright_year": None,
    }
    if not re.match(r"^https?://", target or "", re.I):
        result["error"] = "bad url" if target else "no website"
        return result
    home = await get_page(client, target)
    result.update(final_url=home["final_url"], via=home["via"], error=home["error"])
    if not home["html"]:
        return result
    result["ok"] = True
    m = re.search(r"<title[^>]*>([\s\S]*?)</title>", home["html"], re.I)
    result["title"] = htmlmod.unescape(m.group(1).strip())[:200] if m else ""

    pages = [{"url": home["final_url"], "kind": "home", "html": home["html"], "via": home["via"]}]
    links = pick_links(home["html"], home["final_url"], min(max_pages, 8))
    subs = await asyncio.gather(*(get_page(client, link["url"]) for link in links))
    for link, sub in zip(links, subs, strict=True):
        if sub["html"]:
            pages.append({"url": link["url"], "kind": link["kind"], "html": sub["html"], "via": sub["via"]})

    # Text order matters: the AI reads the most useful pages first.
    order = {"contact": 1, "leadership": 2, "people": 3, "about": 4, "home": 5}
    pages.sort(key=lambda p: order[p["kind"]])
    all_html, all_text, budget, text = "", "", 16000, ""
    for p in pages:
        t = html_to_text(p["html"])
        all_html += p["html"]
        all_text += "\n" + t
        # the homepage keeps its start (name, tagline) and its end (footer: address, phone, "powered by")
        piece = t[:3000] + "\n...\n" + t[-2000:] if p["kind"] == "home" and len(t) > 5000 else t[:4000]
        take = piece[: max(0, budget)]
        if take:
            text += f"\n### [{p['kind']}] {p['url']}\n{take}"
            budget -= len(take)
        result["pages"].append({"url": p["url"], "kind": p["kind"], "via": p["via"], "chars": len(t)})
    result["text"] = text.strip()
    emails = extract_emails(all_html, all_text)
    mx = await asyncio.gather(*(has_mx(e.split("@")[1]) for e in emails))
    result["emails"] = [{"email": e, "mx": ok} for e, ok in zip(emails, mx, strict=True)]
    result["phones"] = extract_phones(all_html, all_text)
    result.update(extract_social(all_html), **extract_hints(all_html, all_text, systems_rx))
    return result
