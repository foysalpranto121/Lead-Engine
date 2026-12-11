"""The old Google Sheet's tables: their columns (in order), the model attribute behind each column and
its kind. Import and export share these, so an export in the old layout matches the Sheet column by column."""

import re
from dataclasses import dataclass, field

from app.db.models import (
    Call,
    Contact,
    DmRole,
    Lead,
    Product,
    Setting,
    Source,
    Template,
)

LEAD_COLUMNS = (
    "lead_id", "dedupe_key", "status", "source", "source_url", "signal_type", "signal_count", "post_text",
    "post_date", "author_name", "author_title", "institution_name", "institution_type", "country", "city",
    "website", "email", "email_status", "phone", "whatsapp", "fb_page_url", "student_count", "top_contact_name",
    "top_contact_role", "top_contact_priority", "need_score", "urgency_score", "who_score", "stack_bonus",
    "decay_penalty", "size_bonus", "intent_score", "intent_label", "ai_reason", "pain_summary", "is_qualified",
    "gate_fail_reason", "qualified_at", "approved", "channel", "message_subject", "message_text", "sent_at",
    "delivery_status", "followup_count", "reply_text", "reply_category", "reply_at", "handoff", "handoff_at",
    "notes", "captured_at", "updated_at", "product", "product_reason", "call_line", "call_count", "last_call_at",
    "last_call_outcome", "next_call_at", "digest_sent_at",
)
CONTACT_COLUMNS = (
    "contact_id", "lead_id", "institution_name", "full_name", "role", "priority", "email", "email_status", "phone",
    "whatsapp", "linkedin_url", "fb_profile_url", "source", "is_signal_author", "contacted", "captured_at",
)
PRODUCT_COLUMNS = (
    "product_id", "name", "active", "website", "for_whom", "problems_solved", "buying_signals", "one_liner_en",
    "one_liner_bn", "pitch_en", "pitch_bn", "proof", "demo_link",
)
CALL_COLUMNS = (
    "call_id", "date", "lead_id", "institution", "contact", "role", "phone", "whatsapp_link", "product", "reason",
    "script", "outcome", "callback_date", "notes", "caller", "synced",
)
TEMPLATE_COLUMNS = ("template_id", "channel", "language", "subject", "body", "is_html", "active")

# Tabs of the old Sheet that are not data: instructions for people, and n8n's alert history.
NOT_DATA_TABS = {"how_to_use", "alerts"}


@dataclass(frozen=True)
class Spec:
    table: str
    model: type
    columns: tuple[str, ...]  # header in the old Sheet, in order
    tab_names: tuple[str, ...]  # what the tab was called there
    required: tuple[str, ...]  # a row without these is an error
    kinds: dict[str, str] = field(default_factory=dict)  # column -> int | dt | date | bool | phone | email | ...
    attrs: dict[str, str] = field(default_factory=dict)  # column -> model attribute, when the names differ
    aliases: dict[str, str] = field(default_factory=dict)  # friendly header (any file) -> column
    ignore: frozenset[str] = frozenset()  # headers left out unasked: columns only LEAD ENGINE's export adds

    def attr(self, column: str) -> str:
        return self.attrs.get(column, column)


_LEAD_KINDS = {
    "lead_id": "ref", "status": "stage", "email": "email", "phone": "phone", "whatsapp": "phone",
    **{c: "int" for c in (
        "signal_count", "student_count", "need_score", "urgency_score", "who_score", "stack_bonus", "decay_penalty",
        "size_bonus", "intent_score", "followup_count", "call_count",
    )},
    **{c: "dt" for c in (
        "post_date", "qualified_at", "sent_at", "reply_at", "handoff_at", "captured_at", "updated_at", "last_call_at",
        "next_call_at", "digest_sent_at",
    )},
}

# Headers people use in their own lists, English and Bengali (after normalize_header).
_LEAD_ALIASES = {
    "name": "institution_name", "institution": "institution_name", "school": "institution_name",
    "school_name": "institution_name", "organization": "institution_name", "organisation": "institution_name",
    "নাম": "institution_name", "প্রতিষ্ঠান": "institution_name", "প্রতিষ্ঠানের_নাম": "institution_name",
    "type": "institution_type", "ধরন": "institution_type",
    "district": "city", "town": "city", "location": "city", "জেলা": "city", "শহর": "city",
    "mobile": "phone", "phone_number": "phone", "mobile_number": "phone", "contact_number": "phone",
    "ফোন": "phone", "মোবাইল": "phone",
    "e_mail": "email", "email_address": "email", "ইমেইল": "email",
    "web": "website", "site": "website", "url": "website", "ওয়েবসাইট": "website",
    "facebook": "fb_page_url", "facebook_page": "fb_page_url", "fb": "fb_page_url",
    "note": "notes", "remarks": "notes", "নোট": "notes",
    "id": "lead_id", "stage": "status",
}

SPECS: dict[str, Spec] = {
    "leads": Spec(
        "leads", Lead, LEAD_COLUMNS, ("leads", "import"), ("institution_name",),
        kinds=_LEAD_KINDS, attrs={"lead_id": "ref", "status": "stage"}, aliases=_LEAD_ALIASES,
        ignore=frozenset({"owner"}),
    ),
    "contacts": Spec(
        "contacts", Contact, CONTACT_COLUMNS, ("contacts",), (),
        kinds={
            "contact_id": "ref", "lead_id": "lead_ref", "email": "email", "phone": "phone", "whatsapp": "phone",
            "is_signal_author": "bool", "contacted": "bool", "captured_at": "dt",
        },
        attrs={"contact_id": "ref", "lead_id": "lead_ref"},
        aliases={"name": "full_name", "designation": "role", "title": "role", "mobile": "phone", "e_mail": "email"},
    ),
    "products": Spec(
        "products", Product, PRODUCT_COLUMNS, ("products",), ("product_id", "name"),
        kinds={"product_id": "ref", "active": "bool"}, attrs={"product_id": "ref"},
    ),
    "sources": Spec(
        "sources", Source, ("type", "value", "active", "note", "last_run"), ("sources",), ("type", "value"),
        kinds={"active": "bool", "last_run": "dt"}, attrs={"last_run": "last_run_at"},
    ),
    "templates": Spec(
        "templates", Template, TEMPLATE_COLUMNS, ("templates",), ("template_id",),
        kinds={"template_id": "ref", "is_html": "bool", "active": "bool"}, attrs={"template_id": "ref"},
    ),
    "calls": Spec(
        "calls", Call, CALL_COLUMNS, ("calls",), ("call_id",),
        kinds={"call_id": "ref", "lead_id": "lead_ref", "date": "date", "callback_date": "date", "phone": "phone"},
        attrs={"call_id": "ref", "lead_id": "lead_ref"},
    ),
    "dm_roles": Spec("dm_roles", DmRole, ("role", "priority", "keywords"), ("roles",), ("role",)),
    "settings": Spec(
        "settings", Setting, ("key", "value", "description"), ("settings",), ("key",),
        aliases={"note": "description"},
    ),
}

# Parents first: leads before the contacts and calls that point at them.
TABLE_ORDER = ("products", "dm_roles", "settings", "sources", "templates", "leads", "contacts", "calls")

# Settings that hold a secret: never stored as a setting. Known API keys go to the encrypted key store.
SECRET_SETTING = re.compile(r"(api_key|_token|secret|password)$", re.I)
SECRET_TO_INTEGRATION = {
    "openrouter_api_key": "openrouter", "apify_token": "apify", "hunter_api_key": "hunter",
    "brevo_api_key": "brevo", "telegram_bot_token": "telegram",
}

# Phone columns stay text in Excel, so a number never turns into 8.8E+12.
TEXT_COLUMNS = frozenset({"phone", "whatsapp", "lead_id", "contact_id", "call_id"})


def normalize_header(h: str) -> str:
    return re.sub(r"[\s\-]+", "_", str(h).strip().lower())


def auto_mapping(spec: Spec, header: list[str]) -> dict[str, str | None]:
    """Source header -> column of the table (None: kept as extra for leads, else left out). A header that is
    not in the result is left out too."""
    out: dict[str, str | None] = {}
    taken: set[str] = set()
    for h in header:
        n = normalize_header(h)
        if not n or n in spec.ignore or h in out:  # a header used twice: the first column counts
            continue
        col = n if n in spec.columns else spec.aliases.get(n)
        out[h] = col if col and col not in taken else None
        if col:
            taken.add(col)
    return out


def detect_table(tab_name: str, header: list[str]) -> str | None:
    name = normalize_header(tab_name)
    if name in NOT_DATA_TABS:
        return None
    for spec in SPECS.values():
        if name in spec.tab_names:
            return spec.table
    cols = {normalize_header(h) for h in header if str(h).strip()}
    best, best_score = None, 0.0
    for spec in SPECS.values():
        hits = sum(1 for c in cols if c in spec.columns or c in spec.aliases)
        if not hits:
            continue
        score = hits / max(len(cols), 1)
        required_ok = all(r in cols or r in {spec.aliases.get(c) for c in cols} for r in spec.required)
        if required_ok and score > best_score:
            best, best_score = spec.table, score
    return best if best_score >= 0.5 else None
