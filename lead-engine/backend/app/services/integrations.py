"""Known external services: what each needs, and a cheap read-only call to test the key."""

from dataclasses import dataclass, field

import httpx

TIMEOUT = httpx.Timeout(12.0)


@dataclass(frozen=True)
class ConfigField:
    key: str
    kind: str = "text"  # text | email


@dataclass(frozen=True)
class IntegrationKind:
    kind: str
    group: str  # ai | leads | email | alerts
    phase: int  # the phase that starts using it
    secret_label: str | None
    config_fields: tuple[ConfigField, ...] = field(default_factory=tuple)
    available: bool = True
    docs_url: str | None = None


KINDS: dict[str, IntegrationKind] = {
    k.kind: k
    for k in (
        IntegrationKind("openrouter", "ai", 2, "API key", docs_url="https://openrouter.ai/settings/keys"),
        IntegrationKind("apify", "leads", 2, "API token", docs_url="https://console.apify.com/settings/integrations"),
        IntegrationKind("hunter", "leads", 2, "API key", docs_url="https://hunter.io/api-keys"),
        # Google's own business search, any country (Rafi and Zara try it before Apify)
        IntegrationKind("google_places", "leads", 7, "API key",
                        docs_url="https://console.cloud.google.com/apis/library/places.googleapis.com"),
        # tasks built in Octoparse and sitemaps built in Web Scraper, read as lead feeds
        IntegrationKind("octoparse", "leads", 7, "API key (op_sk_...)",
                        docs_url="https://www.octoparse.com/docs/en/api-reference"),
        IntegrationKind("webscraper", "leads", 7, "API token",
                        docs_url="https://cloud.webscraper.io/api"),
        # Sending from the company's own mailbox (Gmail / Google Workspace: an app password). The mailbox's
        # domain already proves the mail is ours, so no DNS work is needed; replies come back to it.
        IntegrationKind(
            "smtp",
            "email",
            3,
            "App password",
            (ConfigField("username", "email"), ConfigField("sender_name"), ConfigField("reply_to", "email"),
             ConfigField("smtp_host"), ConfigField("smtp_port")),
            docs_url="https://myaccount.google.com/apppasswords",
        ),
        IntegrationKind(
            "brevo",
            "email",
            3,
            "API key",
            (ConfigField("sender_email", "email"), ConfigField("sender_name"), ConfigField("reply_to", "email")),
            docs_url="https://app.brevo.com/settings/keys/api",
        ),
        IntegrationKind("telegram", "alerts", 2, "Bot token", (ConfigField("chat_id"),)),
        # The website's forms post to /api/v1/webhooks/form/<company> with this token (X-Form-Token header).
        IntegrationKind("website_form", "leads", 2, "Form token"),
        # The company mailbox, read-only, for Nusrat to find the leads' replies (Gmail: an app password, IMAP on).
        IntegrationKind(
            "imap",
            "email",
            3,
            "App password",
            (ConfigField("username", "email"), ConfigField("host"), ConfigField("port")),
            docs_url="https://myaccount.google.com/apppasswords",
        ),
    )
}


@dataclass
class TestResult:
    ok: bool
    message: str


async def run_test(kind: str, secret: str, config: dict) -> TestResult:
    try:
        async with httpx.AsyncClient(timeout=TIMEOUT) as client:
            return await _TESTERS[kind](client, secret, config)
    except httpx.HTTPError as exc:
        return TestResult(False, f"connection failed: {type(exc).__name__}")


async def _openrouter(client: httpx.AsyncClient, secret: str, _config: dict) -> TestResult:
    r = await client.get("https://openrouter.ai/api/v1/credits", headers={"Authorization": f"Bearer {secret}"})
    if r.status_code != 200:
        return TestResult(False, f"HTTP {r.status_code}")
    data = r.json().get("data", {})
    left = float(data.get("total_credits", 0)) - float(data.get("total_usage", 0))
    return TestResult(True, f"credit left ${left:.2f}")


async def _apify(client: httpx.AsyncClient, secret: str, _config: dict) -> TestResult:
    r = await client.get("https://api.apify.com/v2/users/me", headers={"Authorization": f"Bearer {secret}"})
    if r.status_code != 200:
        return TestResult(False, f"HTTP {r.status_code}")
    data = r.json().get("data", {})
    plan = (data.get("plan") or {}).get("id", "?")
    return TestResult(True, f"user {data.get('username', '?')}, plan {plan}")


async def _google_places(client: httpx.AsyncClient, secret: str, _config: dict) -> TestResult:
    from app.services import places

    try:
        return TestResult(True, await places.test(client, secret))
    except places.PlacesError as exc:
        return TestResult(False, str(exc))


async def _octoparse(client: httpx.AsyncClient, secret: str, _config: dict) -> TestResult:
    from app.services import feeds

    try:
        return TestResult(True, await feeds.octo_test(client, secret))
    except feeds.FeedError as exc:
        return TestResult(False, str(exc))


async def _webscraper(client: httpx.AsyncClient, secret: str, _config: dict) -> TestResult:
    from app.services import feeds

    try:
        return TestResult(True, await feeds.ws_test(client, secret))
    except feeds.FeedError as exc:
        return TestResult(False, str(exc))


async def _hunter(client: httpx.AsyncClient, secret: str, _config: dict) -> TestResult:
    r = await client.get("https://api.hunter.io/v2/account", params={"api_key": secret})
    if r.status_code != 200:
        return TestResult(False, f"HTTP {r.status_code}")
    searches = r.json().get("data", {}).get("requests", {}).get("searches", {})
    return TestResult(True, f"searches used {searches.get('used', '?')}/{searches.get('available', '?')}")


async def _brevo(client: httpx.AsyncClient, secret: str, _config: dict) -> TestResult:
    r = await client.get("https://api.brevo.com/v3/account", headers={"api-key": secret, "accept": "application/json"})
    if r.status_code != 200:
        return TestResult(False, f"HTTP {r.status_code}")
    return TestResult(True, f"account {r.json().get('email', '?')}")


async def _telegram(client: httpx.AsyncClient, secret: str, _config: dict) -> TestResult:
    r = await client.get(f"https://api.telegram.org/bot{secret}/getMe")
    if r.status_code != 200 or not r.json().get("ok"):
        return TestResult(False, f"HTTP {r.status_code}")
    return TestResult(True, f"bot @{r.json()['result'].get('username', '?')}")


async def _website_form(_client: httpx.AsyncClient, secret: str, _config: dict) -> TestResult:
    if len(secret) < 24:
        return TestResult(False, "token too short: use at least 24 random characters")
    return TestResult(True, "ready: the form posts with the X-Form-Token header")


async def _imap(_client: httpx.AsyncClient, secret: str, config: dict) -> TestResult:
    from app.services import mailbox

    cfg = mailbox.config_of(secret, config)
    if cfg is None:
        return TestResult(False, "the mailbox address (username) is missing")
    try:
        return TestResult(True, await mailbox.check(cfg))
    except Exception as exc:  # IMAP refuses, wrong host, SSL, timeout: the message names the kind of failure only
        text = str(exc).replace(secret, "•••")[:120] if str(exc) else ""
        return TestResult(False, f"{type(exc).__name__}{': ' + text if text else ''}")


async def _smtp(_client: httpx.AsyncClient, secret: str, config: dict) -> TestResult:
    from app.services import smtp_send

    cfg = smtp_send.config_of(secret, config)
    if cfg is None:
        return TestResult(False, "the mailbox address is missing")
    try:
        return TestResult(True, await smtp_send.check(cfg))
    except Exception as exc:  # wrong password, app passwords off, wrong host, timeout
        text = str(exc).replace(secret, "•••").replace(cfg.password, "•••")[:160] if str(exc) else ""
        return TestResult(False, f"{type(exc).__name__}{': ' + text if text else ''}")


_TESTERS = {
    "openrouter": _openrouter, "apify": _apify, "hunter": _hunter, "brevo": _brevo, "telegram": _telegram,
    "google_places": _google_places, "octoparse": _octoparse, "webscraper": _webscraper,
    "website_form": _website_form, "imap": _imap, "smtp": _smtp,
}
