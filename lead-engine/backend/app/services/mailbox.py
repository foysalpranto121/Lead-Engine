"""Reads replies from the company mailbox over IMAP (Gmail: an app password). Read-only: the folder is opened
read-only and mails are fetched with BODY.PEEK, so nothing is marked as read, moved or deleted.

Only mails from an address we wrote to (a lead's or a contact's email) are read in full and kept; every other mail
is left alone after a look at its From header.
"""

import asyncio
import email
import imaplib
import re
from dataclasses import dataclass
from datetime import UTC, date, datetime
from email.header import decode_header, make_header
from email.message import Message as EmailMessage
from email.utils import parseaddr, parsedate_to_datetime
from html import unescape

IMAP_CLASS = imaplib.IMAP4_SSL  # tests put a fake here
TIMEOUT = 30
MAX_SCAN = 400  # newest mails looked at per check
MAX_TEXT = 4000

# Their reply only: cut where the quoted message starts (n8n "Normalize email").
_QUOTE = re.compile(r"\r?\nOn .{5,200}wrote:|\r?\n-{2,} ?Original Message|\r?\n>|\r?\n\S.{0,80} লিখেছেন:", re.S)
_TAGS = re.compile(r"<(script|style)[^>]*>.*?</\1>|<[^>]+>", re.S | re.I)


@dataclass
class Mail:
    message_id: str
    from_addr: str
    from_name: str
    subject: str
    received_at: datetime
    text: str
    in_reply_to: str


@dataclass(frozen=True)
class MailboxConfig:
    host: str
    port: int
    username: str
    password: str


def config_of(secret: str | None, cfg: dict) -> MailboxConfig | None:
    user = str(cfg.get("username") or "").strip()
    if not secret or not user:
        return None
    try:
        port = int(cfg.get("port") or 993)
    except (TypeError, ValueError):
        port = 993
    return MailboxConfig(str(cfg.get("host") or "imap.gmail.com").strip(), port, user, secret)


def _header(raw: str | None) -> str:
    if not raw:
        return ""
    try:
        return str(make_header(decode_header(raw)))
    except (ValueError, LookupError):
        return str(raw)


def _text_of(msg: EmailMessage) -> str:
    plain, html_part = "", ""
    for part in msg.walk() if msg.is_multipart() else [msg]:
        if part.get_content_maintype() == "multipart" or part.get("Content-Disposition", "").startswith("attachment"):
            continue
        try:
            payload = part.get_payload(decode=True) or b""
            text = payload.decode(part.get_content_charset() or "utf-8", errors="replace")
        except (LookupError, ValueError):
            continue
        if part.get_content_type() == "text/plain" and not plain:
            plain = text
        elif part.get_content_type() == "text/html" and not html_part:
            html_part = text
    if not plain and html_part:
        plain = unescape(_TAGS.sub(" ", re.sub(r"<br\s*/?>|</p>", "\n", html_part, flags=re.I)))
    return plain


def reply_only(text: str) -> str:
    """The new part of a reply, without the quoted message under it."""
    text = re.sub(r"[ \t]+\n", "\n", text.replace("\r\n", "\n"))
    return _QUOTE.split(text, maxsplit=1)[0].strip()[:MAX_TEXT]


def _parse(raw: bytes) -> Mail | None:
    msg = email.message_from_bytes(raw)
    name, addr = parseaddr(_header(msg.get("From")))
    mid = str(msg.get("Message-ID") or "").strip()
    if not addr or not mid:
        return None
    try:
        when = parsedate_to_datetime(msg.get("Date")) if msg.get("Date") else None
    except (TypeError, ValueError):
        when = None
    if when is None:
        when = datetime.now(UTC)
    elif when.tzinfo is None:
        when = when.replace(tzinfo=UTC)
    return Mail(message_id=mid[:300], from_addr=addr.strip().lower(), from_name=name.strip()[:200],
                subject=_header(msg.get("Subject"))[:500], received_at=when.astimezone(UTC),
                text=reply_only(_text_of(msg)), in_reply_to=str(msg.get("In-Reply-To") or "").strip()[:300])


def _fetch(cfg: MailboxConfig, since: date, wanted: set[str], seen: set[str], limit: int) -> list[Mail]:
    box = IMAP_CLASS(cfg.host, cfg.port, timeout=TIMEOUT)
    try:
        box.login(cfg.username, cfg.password)
        box.select("INBOX", readonly=True)
        typ, data = box.uid("search", None, f"(SINCE {since.strftime('%d-%b-%Y')})")
        if typ != "OK" or not data or not data[0]:
            return []
        uids = data[0].split()[-MAX_SCAN:]
        picked: list[bytes] = []
        for i in range(0, len(uids), 100):
            chunk = b",".join(uids[i:i + 100])
            typ, resp = box.uid("fetch", chunk, "(UID BODY.PEEK[HEADER.FIELDS (FROM MESSAGE-ID)])")
            if typ != "OK":
                continue
            for item in resp or []:
                if not isinstance(item, tuple):
                    continue
                m = re.search(rb"UID (\d+)", item[0])
                head = email.message_from_bytes(item[1])
                addr = parseaddr(_header(head.get("From")))[1].strip().lower()
                mid = str(head.get("Message-ID") or "").strip()
                if m and addr in wanted and mid and mid not in seen:
                    picked.append(m.group(1))
        out = []
        for uid in picked[-limit:]:
            typ, resp = box.uid("fetch", uid, "(BODY.PEEK[])")
            raw = next((x[1] for x in resp or [] if isinstance(x, tuple)), None) if typ == "OK" else None
            mail = _parse(raw) if raw else None
            if mail and mail.text:
                out.append(mail)
        return out
    finally:
        try:
            box.logout()
        except (imaplib.IMAP4.error, OSError):
            pass


async def fetch(cfg: MailboxConfig, since: date, wanted: set[str], seen: set[str], limit: int = 30) -> list[Mail]:
    """New mails from the wanted addresses since the date (oldest first), at most `limit`."""
    mails = await asyncio.to_thread(_fetch, cfg, since, wanted, seen, limit)
    return sorted(mails, key=lambda m: m.received_at)


def _check(cfg: MailboxConfig) -> str:
    box = IMAP_CLASS(cfg.host, cfg.port, timeout=TIMEOUT)
    try:
        box.login(cfg.username, cfg.password)
        typ, data = box.select("INBOX", readonly=True)
        if typ != "OK":
            raise imaplib.IMAP4.error("the inbox could not be opened")
        return f"inbox opened read-only ({int(data[0] or 0)} mails)"
    finally:
        try:
            box.logout()
        except (imaplib.IMAP4.error, OSError):
            pass


async def check(cfg: MailboxConfig) -> str:
    return await asyncio.to_thread(_check, cfg)
