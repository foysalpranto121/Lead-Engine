"""Sadia's writing: the n8n "02 Lead Processor" message prompt (with the company profile's words), the context block about the lead,
and the rule check that sends a draft back to be fixed (at most twice) before a person sees it."""

import re

from pydantic import BaseModel, field_validator

from app.db.models import Lead
from app.services.outreach import observations
from app.services.profile import GENERAL, Profile

PROMPT = """You write for {PRODUCT} ({SITE}){FROM}: {ONE_LINER}
Write the opening of a cold message to {CUSTOMER}.
Rules for "personal_line": 1-2 short sentences about THEM: ONE concrete fact from "What we noticed" (or from their situation) and the
everyday problem it causes{EXAMPLES}.
Do NOT name or describe {PRODUCT} in personal_line: the next paragraph of the email introduces it.
Polite and plain. No flattery, no hype, no price, no facts you were not given. Never say that we "analysed", "scored" or "researched" them,
and never mention Google Maps, listings, reviews, job sites or where the information came from.
Do not start with "I hope" or "I came across". Do not mention dates or seasons: a timing line is added separately.
"subject": plain, max 7 words, no clickbait, may include their name.
"whatsapp_text": a complete WhatsApp message, max 450 characters: polite greeting, one line on who we are ({PRODUCT}{FROM}),
the same concrete fact, and a soft ask for a 15-minute online demo.{LINK_RULE} Sign as {SENDER}.
"call_line": ONE short, friendly question in {CALL_LANG} the caller can ask about their everyday work, linked to the same
fact. No greeting, no product name, no mention of websites, Google Maps or how we know.
Language for subject, personal_line and whatsapp_text: {LANG}.
Return ONLY JSON: {"subject": string, "personal_line": string, "whatsapp_text": string, "call_line": string}"""

WA_MAX = 450


class WriteAnswer(BaseModel):
    subject: str = ""
    personal_line: str = ""
    whatsapp_text: str = ""
    call_line: str = ""

    @field_validator("subject", "personal_line", "whatsapp_text", "call_line", mode="before")
    @classmethod
    def _text(cls, v):
        return "" if v is None else str(v).strip()


def system_prompt(product: dict, lead: Lead, lang: str, sender_name: str, link: str, prof: Profile = GENERAL) -> str:
    """The n8n prompt with its blanks filled from the product and the company profile."""
    kind = lead.institution_type
    sender = ", ".join(x for x in (sender_name, product["name"]) if x)
    out = PROMPT.replace("{PRODUCT}", product["name"])
    out = out.replace("{SITE}", product.get("website") or "", 1).replace("{FROM}", prof.based)
    problems = str(product.get("problems_solved") or "").strip()
    out = out.replace("{EXAMPLES}", f" (for example: {problems})" if problems else "", 1)
    out = out.replace("{ONE_LINER}", product.get("one_liner_en") or product.get("problems_solved") or "", 1)
    out = out.replace("{CUSTOMER}", f"a {kind.replace('_', ' ')}" if kind and kind != "unknown" else prof.customer_a, 1)
    out = out.replace("{LINK_RULE}", f" End with this booking link: {link}" if link else "", 1)
    out = out.replace("{LANG}", "Bengali" if lang == "bn" else "English", 1)
    out = out.replace("{CALL_LANG}", "Bengali" if prof.local_bd or lang == "bn" else "English", 1)
    return out.replace("{SENDER}", sender, 1)


def context_block(lead: Lead, prof: Profile = GENERAL) -> str:
    """What the writer knows about the lead (n8n "ctx")."""
    noticed = observations(lead.notes)
    who = (f"{lead.top_contact_name}, {lead.top_contact_role or ''}".rstrip(", ") if lead.top_contact_name
           else f"the {prof.top_role} (no name known)")
    is_listing = lead.signal_type in ("listing", "hiring")
    lines = [
        f"Organisation: {lead.institution_name} ({(lead.institution_type or prof.customer).replace('_', ' ')}), "
        f"{lead.city or ''} {lead.country or ''}".rstrip(),
        f"Recipient: {who}",
        f"Why this product fits: {lead.product_reason or '-'}",
        f"What we noticed: {'; '.join(noticed) if noticed else (lead.pain_summary or '-')}",
        f"Their situation: {lead.pain_summary or '-'}",
    ]
    if lead.signal_type == "hiring":
        lines.append(f"Their job post: {str(lead.post_text or '')[:500]}")
    elif not is_listing:
        lines.append(f"Their post: {str(lead.post_text or '')[:800]}")
    return "\n".join(lines)


def with_feedback(context: str, feedback: str | None, previous: dict | None = None) -> str:
    """A person asked for a new version: their words go with the lead's facts."""
    if not feedback:
        return context
    out = context + f"\n\nFeedback from our team on the last draft (follow it): {feedback.strip()[:600]}"
    if previous:
        out += "\nThe last draft was:\n" + "\n".join(f"{k}: {v}" for k, v in previous.items() if v)
    return out


# ---------- the rule check ----------

_BN = re.compile(r"[ঀ-৿]")
_LATIN = re.compile(r"[A-Za-z]")
_SOURCE = re.compile(r"google\s*maps?|\blisting|\breviews?\b|job\s*(site|portal|post)|bdjobs|"
                     r"\banaly[sz]ed\b|\bscored\b|\bresearched\b|গুগল ম্যাপ", re.I)
_PRICE = re.compile(r"৳|\btk\.?\s?\d|\btaka\b|\bbdt\b|\$\s?\d|\bprice[sd]?\b|\bdiscount|দাম|টাকা|ছাড়", re.I)
_PLACEHOLDER = re.compile(r"\{\{|\}\}|\[(name|institution|your name|link|sender)[^\]]*\]|<name>|XXX", re.I)
_OPENERS = re.compile(r"^\s*(i hope|i came across|hope you)", re.I)
_MONTHS = re.compile(r"\b(january|february|march|april|june|july|august|september|october|november|december)\b|"
                     r"জানুয়ারি|ফেব্রুয়ারি|মার্চ|এপ্রিল|জুলাই|আগস্ট|সেপ্টেম্বর|অক্টোবর|নভেম্বর|ডিসেম্বর", re.I)


def _share(pattern: re.Pattern, text: str) -> float:
    letters = len(_BN.findall(text)) + len(_LATIN.findall(text))
    return len(pattern.findall(text)) / letters if letters else 0.0


def check(ans: dict, *, lang: str, product_name: str, link: str, needs_whatsapp: bool, call_bengali: bool = True) -> list[str]:
    """The writing rules a draft must keep. Each problem is a short English line the model can act on."""
    problems: list[str] = []
    subject, line = ans.get("subject", ""), ans.get("personal_line", "")
    wa, call = ans.get("whatsapp_text", ""), ans.get("call_line", "")
    if not line:
        problems.append('"personal_line" is empty')
    if not subject:
        problems.append('"subject" is empty')
    elif len(subject.split()) > 8:
        problems.append(f'"subject" has {len(subject.split())} words; use at most 7')
    if line:
        if product_name and product_name.lower() in line.lower():
            problems.append(f'"personal_line" names {product_name}; it must be only about them')
        if _OPENERS.search(line):
            problems.append('"personal_line" starts with "I hope" or "I came across"')
        if len(line) > 420 or len(re.findall(r"[.!?।]\s", line + " ")) > 3:
            problems.append('"personal_line" is too long; use 1-2 short sentences')
        if _MONTHS.search(line):
            problems.append('"personal_line" mentions a month or date; leave timing out')
    for key, text in (("subject", subject), ("personal_line", line), ("whatsapp_text", wa), ("call_line", call)):
        if not text:
            continue
        if _SOURCE.search(text):
            problems.append(f'"{key}" mentions where the information came from (maps, listings, reviews, job sites)')
        if _PRICE.search(text):
            problems.append(f'"{key}" mentions a price or discount')
        if _PLACEHOLDER.search(text):
            problems.append(f'"{key}" has a placeholder such as [Name]; write the real words or leave it out')
    if needs_whatsapp:
        if not wa:
            problems.append('"whatsapp_text" is empty')
        else:
            limit = WA_MAX + (len(link) + 2 if link else 0)
            if len(wa) > limit:
                problems.append(f'"whatsapp_text" has {len(wa)} characters; keep it under {WA_MAX}')
            if product_name and product_name.lower() not in wa.lower():
                problems.append(f'"whatsapp_text" does not say who we are ({product_name})')
    if not call:
        problems.append('"call_line" is empty')
    else:
        if call_bengali and not _BN.search(call):
            problems.append('"call_line" must be in Bengali')
        if len(call) > 220:
            problems.append('"call_line" is too long; one short question')
        if product_name and product_name.lower() in call.lower():
            problems.append('"call_line" names the product')
    for key, text in (("personal_line", line), ("whatsapp_text", wa)):
        if not text:
            continue
        if lang == "bn" and _share(_BN, text) < 0.5:
            problems.append(f'"{key}" must be in Bengali')
        if lang == "en" and _share(_LATIN, text) < 0.6:
            problems.append(f'"{key}" must be in English')
    return problems


def fix_prompt(context: str, previous: dict, problems: list[str]) -> str:
    return (context + "\n\nYour last answer was:\n"
            + "\n".join(f'"{k}": {v}' for k, v in previous.items())
            + "\n\nIt breaks these rules:\n- " + "\n- ".join(problems)
            + "\n\nWrite it again, keeping everything else, and return ONLY the JSON object.")


def draft_warnings(*, sender_name: str, has_template: bool) -> list[str]:
    """Things a person should know before approving (not the writer's fault)."""
    out = []
    if not sender_name:
        out.append("no_sender_name")
    if not has_template:
        out.append("no_template")
    return out
