"""Outreach rules every part shares: the language of a lead, the timing line, the demo ask, filling a template,
the email's HTML and footer, the sender, the do-not-contact list, the unsubscribe link and sending (the company's
own mailbox over SMTP, or Brevo).

Ported from the n8n workflows 02 (Fill template) and 03 (Outreach sender), so a message reads as it did there.
"""

import base64
import hashlib
import hmac
import html
import re
import smtplib
from dataclasses import dataclass
from email.message import EmailMessage
from email.utils import formataddr, make_msgid
from datetime import datetime
from urllib.parse import quote, unquote, urlsplit
from zoneinfo import ZoneInfo

import httpx
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.timeutil import utcnow
from app.db.models import Integration, KnowledgeDoc, Lead, Message, Organization, Setting, Suppression, Template
from app.services.keys import get_key
from app.services import smtp_send
from app.services.leads import add_event, domain_of
from app.services.phone import normalize_phone
from app.services.profile import GENERAL, Profile
from app.services.rules import Rules

DHAKA = ZoneInfo("Asia/Dhaka")
BREVO_SEND = "https://api.brevo.com/v3/smtp/email"
# A phone call that already settled things stops the follow-ups (n8n 03).
STOP_OUTCOMES = {"interested", "demo_booked", "not_interested", "wrong_number"}
# Stages a lead may be written to or sent to. Replied, meeting, won, lost: a person takes it from here.
SENDABLE_STAGES = {"qualified", "approval", "contacted"}

# WhatsApp is not for a cold first contact (PLAN §7): only for leads that showed interest, asked for it on a call,
# or gave their number themselves. Cold WhatsApp drafts are kept "held" until then.
WA_CALL_OUTCOMES = {"send_whatsapp", "interested", "demo_booked", "call_back"}
INBOUND_SOURCES = {"website_form", "form", "inbound", "referral"}
INTEREST = {"Interested", "Question"}


def whatsapp_reason(lead: Lead) -> str | None:
    """Why this lead may get a WhatsApp message now; None while it is still a cold lead."""
    if lead.reply_category in INTEREST or lead.stage in ("replied", "meeting", "won"):
        return "replied"
    if (lead.last_call_outcome or "").strip().lower() in WA_CALL_OUTCOMES:
        return "call"
    if (lead.source or "").strip().lower() in INBOUND_SOURCES:
        return "inbound"
    return None


def whatsapp_text(lead: Lead, product: dict, rules: Rules, sender_name: str, lang: str) -> str:
    """A short WhatsApp message for a lead that asked for one (after a call, a reply or a form), with no AI."""
    name = (lead.top_contact_name or "").strip()
    site = f" ({product['website']})" if product.get("website") else ""
    if lang == "bn":
        one = product.get("one_liner_bn") or product.get("one_liner_en") or ""
        intro = (f"আমি {sender_name}, {product['name']} থেকে লিখছি।" if sender_name
                 else f"আমরা {product['name']}{site}, ঢাকার একটি সফটওয়্যার প্রতিষ্ঠান।")
        return (f"আসসালামু আলাইকুম{' ' + name if name else ''}। {intro} "
                f"কথামতো বিস্তারিত পাঠাচ্ছি: {one} {demo_ask(rules, product, 'bn')}").strip()
    one = product.get("one_liner_en") or ""
    intro = (f"This is {sender_name} from {product['name']}{site}." if sender_name
             else f"We are {product['name']}{site}, software from Dhaka.")
    return (f"Assalamu alaikum{' ' + name if name else ''}. {intro} "
            f"As promised, here are the details: {one} {demo_ask(rules, product, 'en')}").strip()


def company_whatsapp(number: str | None) -> str | None:
    """wa.me link to the company's own WhatsApp (Company page), for "write to us on WhatsApp"."""
    n = wa_number(number)
    return f"https://wa.me/{n}" if n else None


# ---------- language, timing line and demo ask (n8n "Fill template") ----------

def lead_language(country: str | None, rules: Rules) -> str:
    """Bangladesh: the setting language_bd (en unless set); anywhere else English."""
    if re.search(r"bangladesh|^bd$", str(country or "").strip(), re.I):
        return "bn" if rules.text("language_bd", "en").lower() == "bn" else "en"
    return "en"


_SEASON = {
    "en": {
        1: "Early in the new session is the easiest time to bring all records into one system.",
        3: "Setting it up before the half-yearly exams means the result cards come out of the system this time.",
        6: "The second term is a good point to stop the manual work before the annual exams.",
        9: "Setting it up before the annual exams and next year's admissions saves the busiest weeks of the year.",
        11: "With admissions running and the new session starting in January, now is a good time to set it up.",
    },
    "bn": {
        1: "নতুন সেশনের শুরুতেই সব তথ্য এক জায়গায় আনা সবচেয়ে সহজ।",
        3: "অর্ধবার্ষিক পরীক্ষার আগে চালু করলে এবারের রেজাল্ট কার্ড সফটওয়্যার থেকেই বের হবে।",
        6: "বার্ষিক পরীক্ষার আগে হাতের কাজ কমানোর এটাই ভালো সময়।",
        9: "বার্ষিক পরীক্ষা আর আগামী বছরের ভর্তির আগে চালু করলে সবচেয়ে ব্যস্ত সময়টা সহজ হবে।",
        11: "ভর্তি চলছে আর জানুয়ারিতে নতুন সেশন শুরু, তাই এখনই চালু করার ভালো সময়।",
    },
}
_SEASON_START = (11, 9, 6, 3, 1)  # Jan-Feb, Mar-May, Jun-Aug, Sep-Oct, Nov-Dec


def season_line(rules: Rules, lang: str, now: datetime | None = None, prof: Profile = GENERAL) -> str:
    """A short timing line: the setting campaign_note, or for a company selling to schools (profile season
    bd_school_year) one about the Bangladeshi school year (the session starts in January). campaign_note = off removes it."""
    note = rules.text("campaign_note")
    if note.lower() == "off":
        return ""
    if note:
        return note
    if prof.season != "bd_school_year":
        return ""
    month = (now or utcnow()).astimezone(DHAKA).month
    start = next(s for s in _SEASON_START if month >= s)
    return _SEASON.get(lang, _SEASON["en"])[start]


def demo_link(rules: Rules, product: dict) -> str:
    return str(product.get("demo_link") or rules.text("booking_link") or "").strip()


def demo_ask(rules: Rules, product: dict, lang: str) -> str:
    link = demo_link(rules, product)
    if lang == "bn":
        return (f"২০ মিনিটের একটা অনলাইন ডেমো দেখতে চাইলে এখানে নিজের সুবিধামতো সময় বেছে নিন: {link}" if link
                else "আগামী সপ্তাহে ২০ মিনিটের একটা অনলাইন ডেমো দেখাতে পারি?")
    return (f"If a 20-minute online demo would be useful, you can pick a time that suits you here: {link}" if link
            else "Would a 20-minute online demo next week be useful? I can show it with your own data.")


_VAR = re.compile(r"\{\{\s*(\w+)\s*\}\}")


def fill(text: str | None, values: dict[str, str]) -> str:
    """{{name}} → value (unknown → empty), then the n8n clean-up: no trailing spaces, at most one blank line."""
    out = _VAR.sub(lambda m: str(values.get(m.group(1)) or ""), str(text or ""))
    out = re.sub(r"[ \t]+\n", "\n", out)
    return re.sub(r"\n{3,}", "\n\n", out).strip()


def salutation(rules: Rules, lang: str, prof: Profile = GENERAL) -> str:
    """No name known: the usual decision maker of the profile ("Principal"), or the setting default_salutation."""
    return prof.salutation_bn if lang == "bn" else rules.text("default_salutation", prof.salutation_en)


def first_vars(lead: Lead, product: dict, rules: Rules, sender: "Sender", lang: str, personal_line: str,
               now: datetime | None = None, company_wa: str | None = None, prof: Profile = GENERAL) -> dict[str, str]:
    """The values of the first email's template (n8n "Fill template")."""
    hello = salutation(rules, lang, prof)
    name = (lead.top_contact_name or "").strip()
    first = name.split()[-1] if name else ""
    season = season_line(rules, lang, now, prof)
    return {
        "name": name or hello, "first_name": first or hello, "role": lead.top_contact_role or "",
        "institution": lead.institution_name or "your organisation", "personal_line": personal_line or "",
        "sender_name": sender.name, "sender_title": sender.title, "city": lead.city or "",
        "product_name": product["name"], "product_site": product.get("website") or "",
        "product_pitch": (product.get("pitch_bn") or product.get("pitch_en") or "") if lang == "bn"
        else (product.get("pitch_en") or ""),
        "one_liner": (product.get("one_liner_bn") or product.get("one_liner_en") or "") if lang == "bn"
        else (product.get("one_liner_en") or ""),
        "season_line": f"{season} " if season else "", "demo_ask": demo_ask(rules, product, lang),
        "demo_link": demo_link(rules, product), "proof_line": product.get("proof") or "",
        "whatsapp_link": company_wa or "",
    }


def followup_vars(lead: Lead, product: dict, rules: Rules, sender: "Sender", lang: str,
                  company_wa: str | None = None, prof: Profile = GENERAL) -> dict[str, str]:
    """The values of a follow-up template (n8n 03)."""
    one = (product.get("one_liner_bn") if lang == "bn" else product.get("one_liner_en")) or ""
    return {
        "name": lead.top_contact_name or salutation(rules, lang, prof),
        "institution": lead.institution_name or "your organisation", "sender_name": sender.name,
        "sender_title": sender.title, "product_name": product["name"], "product_site": product.get("website") or "",
        "proof_line": product.get("proof") or one, "one_liner": one, "demo_ask": demo_ask(rules, product, lang),
        "demo_link": demo_link(rules, product), "whatsapp_link": company_wa or "",
    }


def is_followup_ref(ref: str | None) -> bool:
    return bool(re.match(r"^followup", str(ref or ""), re.I))


async def active_templates(db: AsyncSession, org_id: int) -> list[Template]:
    return list(await db.scalars(select(Template).where(Template.org_id == org_id, Template.active.is_(True))
                                 .order_by(Template.id)))


def first_template(templates: list[Template], lang: str) -> Template | None:
    """An email template that is not a follow-up, in the lead's language if there is one."""
    emails = [t for t in templates if str(t.channel or "").lower() == "email" and not is_followup_ref(t.ref)]
    return next((t for t in emails if t.language == lang), None) or (emails[0] if emails else None)


def followup_template(templates: list[Template], step: int) -> Template | None:
    """followup_<step>, else any email follow-up template."""
    return next((t for t in templates if t.ref == f"followup_{step}"), None) or next(
        (t for t in templates if is_followup_ref(t.ref) and str(t.channel or "").lower() == "email"), None)


def followup_steps(rules: Rules) -> list[int]:
    """followup_days = "5,10": follow-up 1 five days after the first email, follow-up 2 on day ten."""
    days = []
    for part in rules.text("followup_days", "5,10").split(","):
        try:
            n = float(part.strip())
        except ValueError:
            continue
        if n > 0:
            days.append(int(n))
    days = sorted(set(days))
    return days[: max(0, min(rules.int("max_followups", len(days)), len(days)))]


# ---------- WhatsApp ----------

def wa_number(raw: str | None) -> str | None:
    """A number WhatsApp can open: a Bangladeshi mobile (8801…), or a foreign number. Land lines (8802…) can't."""
    n = normalize_phone(raw)
    if not n or len(n) < 10 or len(n) > 15:
        return None
    if n.startswith("880"):
        return n if re.fullmatch(r"8801[3-9]\d{8}", n) else None
    return n


def wa_link(number: str | None, text: str) -> str | None:
    n = wa_number(number)
    return f"https://wa.me/{n}?text={quote(text, safe='')}" if n else None


_WA_NOTE = re.compile(r"WhatsApp 1-click: (https://wa\.me/(\d+)\?text=(\S+))")


def wa_from_notes(notes: str | None) -> tuple[str, str] | None:
    """The message n8n left in the notes as a 1-click link: (number, text)."""
    m = _WA_NOTE.search(notes or "")
    if not m:
        return None
    return m.group(2), unquote(m.group(3))


def strip_wa_note(notes: str | None) -> str | None:
    out = re.sub(r"WhatsApp 1-click: \S+\s*\|?\s*", "", notes or "").strip(" |")
    return out or None


_NOTICED = re.compile(r"Noticed: ([^|]*)")


def observations(notes: str | None) -> list[str]:
    """What Mithila noticed (the "Noticed: a; b" part of the notes)."""
    m = _NOTICED.search(notes or "")
    return [o.strip() for o in m.group(1).split(";") if o.strip()] if m else []


# ---------- the sender ----------

@dataclass(frozen=True)
class Sender:
    email: str
    name: str
    title: str
    reply_to: str
    source: str  # smtp (the company's own mailbox) | brevo | settings | "" (none)
    brevo_ready: bool  # the key that sends (app password or Brevo key) is set and its last test passed

    @property
    def ok(self) -> bool:
        return bool(self.email)


async def sender_of(db: AsyncSession, org_id: int, rules: Rules) -> Sender:
    """The company's own mailbox (SMTP) when one is set up, else the Brevo integration's sender, else the
    settings' (as n8n read it). No sender email: nothing is sent."""
    own = await db.scalar(select(Integration).where(Integration.org_id == org_id, Integration.kind == "smtp"))
    own_cfg = (own.config if own else None) or {}
    own_email = str(own_cfg.get("username") or "").strip().lower()
    if own is not None and own.secret_enc and own_email:
        return Sender(
            email=own_email,
            name=str(own_cfg.get("sender_name") or "").strip() or rules.text("sender_name"),
            title=rules.text("sender_title"),
            reply_to=str(own_cfg.get("reply_to") or "").strip() or rules.text("reply_to_email") or own_email,
            source="smtp",
            brevo_ready=own.status == "ok",
        )
    row = await db.scalar(select(Integration).where(Integration.org_id == org_id, Integration.kind == "brevo"))
    cfg = (row.config if row else None) or {}
    email = str(cfg.get("sender_email") or "").strip().lower()
    source = "brevo" if email else ""
    if not email:
        email = rules.text("sender_email").lower()
        source = "settings" if email else ""
    return Sender(
        email=email,
        name=str(cfg.get("sender_name") or "").strip() or rules.text("sender_name"),
        title=rules.text("sender_title"),
        reply_to=str(cfg.get("reply_to") or "").strip() or rules.text("reply_to_email") or email,
        source=source,
        brevo_ready=bool(row and row.secret_enc and row.status == "ok"),
    )


# ---------- do not contact ----------

def norm_email(raw: str | None) -> str | None:
    e = str(raw or "").strip().lower()
    return e if re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", e) else None


async def suppressed(db: AsyncSession, org_id: int, *, email: str | None = None, phone: str | None = None) -> str | None:
    """The reason when the address is on the do-not-contact list (the email, its domain or the phone)."""
    checks = []
    e = norm_email(email)
    if e:
        checks.append(("email", e))
        domain = e.split("@", 1)[1]
        checks.append(("domain", domain))
    p = normalize_phone(phone)
    if p:
        checks.append(("phone", p))
    for kind, value in checks:
        row = await db.scalar(select(Suppression.reason).where(Suppression.org_id == org_id, Suppression.kind == kind,
                                                               Suppression.value == value))
        if row:
            return row
    return None


def suppression_value(kind: str, raw: str) -> str | None:
    if kind == "email":
        return norm_email(raw)
    if kind == "phone":
        n = normalize_phone(raw)
        return n if n and len(n) >= 8 else None
    if kind == "domain":
        d = str(raw or "").strip().lower().removeprefix("@")
        d = domain_of(d) or ""
        return d or None
    return None


async def suppress(db: AsyncSession, org_id: int, kind: str, raw: str, *, reason: str, lead_id: int | None = None,
                   user_id: int | None = None, note: str | None = None) -> Suppression | None:
    """Adds an address to the list (once). Returns the row, None when the value is not usable."""
    value = suppression_value(kind, raw)
    if not value:
        return None
    row = await db.scalar(select(Suppression).where(Suppression.org_id == org_id, Suppression.kind == kind,
                                                     Suppression.value == value))
    if row is None:
        row = Suppression(org_id=org_id, kind=kind, value=value, reason=reason, lead_id=lead_id,
                          created_by_id=user_id, note=note)
        db.add(row)
        await db.flush()
    return row


async def cancel_pending(db: AsyncSession, lead_id: int, *, kinds: tuple[str, ...] = ("first", "followup"),
                         why: str = "") -> int:
    """Drafts and approved messages that were not sent are cancelled (a reply came, the lead left the list)."""
    rows = list(await db.scalars(select(Message).where(Message.lead_id == lead_id, Message.kind.in_(kinds),
                                                        Message.status.in_(("draft", "approved", "held")))))
    for m in rows:
        m.status = "cancelled"
        m.meta = {**(m.meta or {}), "cancelled": why or "cancelled"}
    return len(rows)


# ---------- unsubscribe link ----------

def _sig(payload: str) -> str:
    key = get_settings().secret_key.encode()
    return base64.urlsafe_b64encode(hmac.new(key, f"unsub|{payload}".encode(), hashlib.sha256).digest()[:16]).decode().rstrip("=")


def unsubscribe_token(org_id: int, email: str) -> str:
    payload = base64.urlsafe_b64encode(f"{org_id}:{email.lower()}".encode()).decode().rstrip("=")
    return f"{payload}.{_sig(payload)}"


def read_unsubscribe_token(token: str) -> tuple[int, str] | None:
    try:
        payload, sig = token.split(".", 1)
        if not hmac.compare_digest(sig, _sig(payload)):
            return None
        raw = base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)).decode()
        org, email = raw.split(":", 1)
        return int(org), email
    except (ValueError, UnicodeDecodeError):
        return None


def public_base() -> str | None:
    """The app's public address; None while it only runs on this PC (a link to localhost helps nobody)."""
    base = get_settings().public_base_url.rstrip("/")
    host = (urlsplit(base).hostname or "").lower()
    if not host or host in ("localhost", "127.0.0.1", "::1") or host.endswith(".local"):
        return None
    return base


def unsubscribe_url(org_id: int, email: str) -> str | None:
    base = public_base()
    return f"{base}/api/v1/u/{unsubscribe_token(org_id, email)}" if base else None


_FOOTER = {
    "en": "If you would rather not hear from us, reply \"unsubscribe\" and we will not write again.",
    "bn": "আর কোনো মেইল না চাইলে \"unsubscribe\" লিখে উত্তর দিন, আমরা আর লিখব না।",
}
_WA_LINE = {"en": "Prefer WhatsApp? Write to us:", "bn": "WhatsApp-এ কথা বলতে চাইলে:"}


def footer_text(lang: str, url: str | None, wa: str | None = None, sender_line: str | None = None) -> str:
    line = _FOOTER.get(lang, _FOOTER["en"])
    if sender_line:
        line = f"{sender_line}\n{line}"  # who sends it and from where: CAN-SPAM, GDPR and others ask for it
    out = f"{line}\n{url}" if url else line
    return f"{_WA_LINE.get(lang, _WA_LINE['en'])} {wa}\n{out}" if wa else out


def to_html(body: str, is_html: bool = False) -> str:
    """Plain text: escaped, one <br> per line (n8n toHtml). Only an HTML template goes as written: text from the
    AI or a person is always escaped."""
    if is_html:
        return body
    return "<br>".join(html.escape(line, quote=False) for line in str(body or "").split("\n"))


def email_html(body: str, lang: str, unsub: str | None, is_html: bool = False, wa: str | None = None,
               sender_line: str | None = None) -> str:
    foot = html.escape(_FOOTER.get(lang, _FOOTER["en"]), quote=False)
    if sender_line:
        foot = html.escape(sender_line, quote=False) + "<br>" + foot
    if unsub:
        foot += f' <a href="{html.escape(unsub)}">Unsubscribe</a>'
    if wa:
        foot = (f'{html.escape(_WA_LINE.get(lang, _WA_LINE["en"]), quote=False)} '
                f'<a href="{html.escape(wa)}">WhatsApp</a><br>{foot}')
    return (f'<div style="font-family:Arial,sans-serif;font-size:14px;line-height:1.5;color:#111">{to_html(body, is_html)}'
            f'<p style="margin-top:24px;font-size:12px;color:#6b7280">{foot}</p></div>')


_LINK = re.compile(r"https?://[^\s<>\"']+[^\s<>\"'.,;:!?)\]]")


async def designed_html(db: AsyncSession, org_id: int, msg: Message, *, unsub: str | None, wa: str | None,
                        lang: str, design: dict | None = None) -> str:
    """The designed (HTML) version of an email: Tania's design if she made one, else the plain text in the layout.
    The button goes to the first link in the plain email (the booking link)."""
    from app.services import email_design, knowledge
    from app.services.images import upload_url

    org = await db.get(Organization, org_id)
    guide = await knowledge.style_guide(db, org_id)
    data = (guide.data if guide else None) or {}
    raw = design if design is not None else (msg.meta or {}).get("design")
    d = email_design.Design.model_validate(raw) if raw else email_design.from_plain(msg.body)
    link = _LINK.search(msg.body or "")
    logo_url = None
    base = public_base()
    if data.get("logo_id") and base:
        logo = await db.get(KnowledgeDoc, int(data["logo_id"]))
        if logo is not None and logo.org_id == org_id and logo.image_path:
            logo_url = base + (upload_url(logo.image_path) or "")
    name = org.name if org else ""
    place = ", ".join(x for x in (name, (org.address or "").replace("\n", ", ") if org else "") if x)
    return email_design.render(
        d, brand=data.get("brand_color"), company=name, logo_url=logo_url, button_url=link.group(0) if link else None,
        footer_lines=[_FOOTER.get(lang, _FOOTER["en"]), place], unsubscribe_url=unsub, whatsapp_url=wa, lang=lang,
    )


# ---------- sending ----------

def day_start(now: datetime | None = None) -> datetime:
    local = (now or utcnow()).astimezone(DHAKA)
    return local.replace(hour=0, minute=0, second=0, microsecond=0).astimezone(ZoneInfo("UTC"))


async def sending_days(db: AsyncSession, org_id: int) -> int:
    """On how many days (Dhaka) this company has sent email: the warm-up grows with it."""
    rows = await db.scalars(select(Message.sent_at).where(
        Message.org_id == org_id, Message.channel == "email", Message.status == "sent", Message.sent_at.is_not(None)))
    return len({r.astimezone(DHAKA).date() for r in rows if r})


async def sent_today(db: AsyncSession, org_id: int) -> int:
    return await db.scalar(select(func.count()).select_from(Message).where(
        Message.org_id == org_id, Message.channel == "email", Message.status == "sent",
        Message.sent_at >= day_start())) or 0


_DAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")


def send_window(rules: Rules) -> tuple[int, int, set[str]]:
    """(first hour, last hour, days) in Dhaka. Default 9-18, every day but Friday."""
    m = re.fullmatch(r"\s*(\d{1,2})\s*-\s*(\d{1,2})\s*", rules.text("send_hours", "9-18"))
    start, end = (int(m.group(1)), int(m.group(2))) if m else (9, 18)
    start, end = max(0, min(23, start)), max(1, min(24, end))
    days = {d.strip()[:3].lower() for d in rules.text("send_days", "sat,sun,mon,tue,wed,thu").split(",")} & set(_DAYS)
    return start, end, days or set(_DAYS)


def in_send_window(rules: Rules, now: datetime | None = None, country: str | None = None) -> bool:
    """Working hours in the lead's own country (Dhaka for Bangladesh and for leads without a country)."""
    from app.services import countries

    zone = DHAKA if countries.region(country) == "bd" else countries.tz(country)
    local = (now or utcnow()).astimezone(zone)
    start, end, days = send_window(rules)
    return _DAYS[local.weekday()] in days and start <= local.hour < end


class SendError(Exception):
    def __init__(self, code: str, message: str = "", fatal: bool = False):
        super().__init__(message or code)
        self.code = code
        self.fatal = fatal  # the whole run should stop (key, credit, rate limit), not just this message


@dataclass
class Outbox:
    """What is needed to send emails for one company: the key and the sender, checked once."""

    key: str
    sender: Sender
    via: str = "brevo"  # brevo | smtp
    smtp: smtp_send.SmtpConfig | None = None


async def outbox(db: AsyncSession, org_id: int, rules: Rules) -> Outbox:
    sender = await sender_of(db, org_id, rules)
    if not sender.ok:
        raise SendError("no_sender", "no sender email: set up API keys → Your mailbox (or Brevo)", True)
    if sender.source == "smtp":
        secret, cfg = await get_key(db, org_id, "smtp")
        own = smtp_send.config_of(secret, cfg)
        if own is None:
            raise SendError("no_key", "the mailbox's app password is not set", True)
        return Outbox("", sender, "smtp", own)
    key, _cfg = await get_key(db, org_id, "brevo")
    if not key:
        raise SendError("no_key", "no Brevo key is set", True)
    return Outbox(key, sender)


async def send_email(db: AsyncSession, client: httpx.AsyncClient, box: Outbox, org_id: int, msg: Message,
                     lead: Lead) -> str:
    """Sends one email message from the company's mailbox (SMTP) or through Brevo. Returns the message id;
    raises SendError."""
    to = norm_email(msg.to_addr)
    if not to:
        raise SendError("bad_address", "no usable email address")
    reason = await suppressed(db, org_id, email=to)
    if reason:
        raise SendError("suppressed", f"on the do-not-contact list ({reason})")
    lang = msg.language or "en"
    unsub = unsubscribe_url(org_id, to)
    org = await db.get(Organization, org_id)
    rules_wa = (await db.scalar(select(Setting.value).where(Setting.org_id == org_id, Setting.key == "whatsapp_in_email")))
    wa = company_whatsapp(org.whatsapp_number if org else None) if (rules_wa or "yes").strip().lower() != "no" else None
    if wa and wa in (msg.body or ""):
        wa = None  # the template already has it
    from app.services import countries

    # outside Bangladesh the footer names the sender and its postal address (CAN-SPAM, GDPR, CASL ...)
    sender_line = None
    if countries.region(lead.country) != "bd" and org is not None:
        sender_line = ", ".join(x for x in (org.name, (org.address or "").replace("\n", ", ")) if x)
    reply_to = box.sender.reply_to or box.sender.email
    headers = {"List-Unsubscribe": f"<mailto:{reply_to}?subject=unsubscribe>" + (f", <{unsub}>" if unsub else "")}
    if unsub:
        headers["List-Unsubscribe-Post"] = "List-Unsubscribe=One-Click"
    in_reply_to = (msg.meta or {}).get("in_reply_to")
    if in_reply_to:  # an answer stays in the lead's thread
        headers["In-Reply-To"] = headers["References"] = str(in_reply_to)
    html_body = (await designed_html(db, org_id, msg, unsub=unsub, wa=wa, lang=lang)
                 if (msg.meta or {}).get("format") == "html"
                 else email_html(msg.body, lang, unsub, bool((msg.meta or {}).get("is_html")), wa, sender_line))
    text_body = f"{msg.body}\n\n--\n{footer_text(lang, unsub, wa, sender_line)}"
    if box.via == "smtp" and box.smtp is not None:
        return await _send_smtp(box, to, msg.to_name or lead.institution_name or "", msg.subject or "", text_body,
                                html_body, headers, reply_to)
    body = {
        "sender": {"name": box.sender.name or box.sender.email, "email": box.sender.email},
        "to": [{"email": to, "name": msg.to_name or lead.institution_name or ""}],
        "replyTo": {"email": reply_to},
        "subject": msg.subject or "",
        "htmlContent": html_body,
        "textContent": text_body,
        "headers": headers,
        "tags": ["lead-engine", msg.kind],
    }
    try:
        r = await client.post(BREVO_SEND, json=body, headers={"api-key": box.key, "accept": "application/json"},
                              timeout=httpx.Timeout(30.0))
    except httpx.HTTPError as exc:
        raise SendError("connection", f"Brevo could not be reached ({type(exc).__name__})", True) from exc
    data = r.json() if r.headers.get("content-type", "").startswith("application/json") else {}
    if r.status_code in (200, 201, 202) and data.get("messageId"):
        return str(data["messageId"])[:200]
    text = str(data.get("message") or data.get("code") or r.text or "")[:200]
    fatal = r.status_code in (401, 402, 403, 429) or r.status_code >= 500
    raise SendError(f"http_{r.status_code}", f"Brevo HTTP {r.status_code}: {text}", fatal)


async def _send_smtp(box: Outbox, to: str, to_name: str, subject: str, text: str, html_body: str,
                     headers: dict[str, str], reply_to: str) -> str:
    cfg = box.smtp
    assert cfg is not None
    m = EmailMessage()
    msg_id = make_msgid(domain=box.sender.email.rsplit("@", 1)[-1])
    m["Message-ID"] = msg_id
    m["From"] = formataddr((box.sender.name or "", box.sender.email))
    m["To"] = formataddr((to_name, to))
    m["Subject"] = subject
    if reply_to and reply_to != box.sender.email:
        m["Reply-To"] = reply_to
    for k, v in headers.items():
        m[k] = v
    m.set_content(text)
    m.add_alternative(html_body, subtype="html")
    try:
        await smtp_send.send(cfg, m)
    except smtplib.SMTPAuthenticationError as exc:
        raise SendError("smtp_auth", "the mailbox refused the app password: make a new one and save it in API keys",
                        True) from exc
    except smtplib.SMTPRecipientsRefused as exc:
        raise SendError("bad_address", "the mail server refused this address") from exc
    except smtplib.SMTPResponseException as exc:
        why = (exc.smtp_error.decode(errors="replace") if isinstance(exc.smtp_error, bytes) else str(exc.smtp_error))
        # a daily sending limit or a temporary refusal stops the run; anything else fails this one message
        fatal = exc.smtp_code < 500 or bool(re.search(r"limit|quota|rate", why, re.I))
        raise SendError(f"smtp_{exc.smtp_code}", f"mail server {exc.smtp_code}: {why[:160]}", fatal) from exc
    except (smtplib.SMTPException, OSError) as exc:
        raise SendError("connection", f"the mail server could not be reached ({type(exc).__name__})", True) from exc
    return msg_id


def mark_sent(db: AsyncSession, msg: Message, lead: Lead, *, provider_id: str | None, by: str = "imran",
              user=None, now: datetime | None = None) -> None:
    """The message went out: the lead moves to contacted and its Sheet columns follow (n8n "Email result")."""
    now = now or utcnow()
    msg.status, msg.sent_at, msg.provider_id, msg.error = "sent", now, provider_id, None
    lead.sent_at = now
    how = "by hand" if msg.channel == "whatsapp" else ("first" if msg.kind == "first" else f"{msg.kind} {msg.step}".strip())
    lead.delivery_status = f"{msg.channel} sent ({how})"[:40]
    if msg.kind == "followup":
        lead.followup_count = max(lead.followup_count or 0, msg.step)
    elif lead.followup_count is None:
        lead.followup_count = 0
    if lead.stage in ("qualified", "approval"):
        add_event(db, lead, "stage_changed", actor="user" if user else "agent", user=user,
                  agent=None if user else by, data={"from": lead.stage, "to": "contacted"})
        lead.stage = "contacted"
    add_event(db, lead, "sent", actor="user" if user else "agent", user=user, agent=None if user else by,
              data={"channel": msg.channel, "kind": msg.kind, "step": msg.step, "subject": msg.subject})


def mark_failed(db: AsyncSession, msg: Message, lead: Lead, error: str, *, by: str = "imran") -> None:
    msg.status, msg.error = "failed", error[:500]
    lead.delivery_status = f"{msg.channel} failed"[:40]
    add_event(db, lead, "send_failed", actor="agent", agent=by,
              data={"channel": msg.channel, "kind": msg.kind, "step": msg.step, "error": error[:200]})
