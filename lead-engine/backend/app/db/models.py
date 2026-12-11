import datetime as dt
from datetime import datetime

from sqlalchemy import (
    JSON,
    Boolean,
    Date,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    false,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from app.core.timeutil import UTCDateTime, utcnow


class Base(DeclarativeBase):
    pass


class Organization(Base):
    """A company using LEAD ENGINE (tenant). Every business row carries org_id."""

    __tablename__ = "organizations"

    id: Mapped[int] = mapped_column(primary_key=True)
    slug: Mapped[str] = mapped_column(String(64), unique=True)
    name: Mapped[str] = mapped_column(String(200))
    status: Mapped[str] = mapped_column(String(20), default="active")  # active | pending | suspended
    plan: Mapped[str] = mapped_column(String(30), default="internal")
    website: Mapped[str | None] = mapped_column(String(300))
    email: Mapped[str | None] = mapped_column(String(254))
    phone: Mapped[str | None] = mapped_column(String(40))
    whatsapp_number: Mapped[str | None] = mapped_column(String(40))
    address: Mapped[str | None] = mapped_column(Text)
    logo_path: Mapped[str | None] = mapped_column(String(200))
    default_language: Mapped[str] = mapped_column(String(5), default="bn")
    timezone: Mapped[str] = mapped_column(String(64), default="Asia/Dhaka")
    # The company profile (services/profile.py): what the agents know about the company and who it sells to.
    description: Mapped[str | None] = mapped_column(Text)
    industry: Mapped[str | None] = mapped_column(String(200))
    profile: Mapped[dict] = mapped_column(JSON, default=dict)
    # {"sadia": {"name": "Priya", "role": "Copywriter"}}: names this company gave its agents
    agent_names: Mapped[dict] = mapped_column(JSON, default=dict)
    # Kill switch: while set, no agent of this company runs, whatever its own mode says.
    agents_halted: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())
    agents_halted_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, onupdate=utcnow)


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    org_id: Mapped[int] = mapped_column(ForeignKey("organizations.id"), index=True)
    email: Mapped[str] = mapped_column(String(254), unique=True)  # stored lower-case
    password_hash: Mapped[str] = mapped_column(String(200))

    full_name: Mapped[str] = mapped_column(String(120))
    title: Mapped[str | None] = mapped_column(String(120))
    department: Mapped[str | None] = mapped_column(String(120))
    phone: Mapped[str | None] = mapped_column(String(40))
    whatsapp: Mapped[str | None] = mapped_column(String(40))
    avatar_path: Mapped[str | None] = mapped_column(String(200))

    role: Mapped[str] = mapped_column(String(20), default="user")  # admin | supervisor | user
    status: Mapped[str] = mapped_column(String(20), default="pending", index=True)
    is_org_owner: Mapped[bool] = mapped_column(Boolean, default=False)
    is_platform_owner: Mapped[bool] = mapped_column(Boolean, default=False)
    supervisor_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))

    language: Mapped[str | None] = mapped_column(String(5))  # None = company default
    theme: Mapped[str] = mapped_column(String(10), default="system")  # light | dark | system
    timezone: Mapped[str | None] = mapped_column(String(64))
    email_signature: Mapped[str | None] = mapped_column(Text)
    notify_prefs: Mapped[dict] = mapped_column(JSON, default=dict)

    request_note: Mapped[str | None] = mapped_column(Text)
    approved_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    approved_at: Mapped[datetime | None] = mapped_column(UTCDateTime)

    must_change_password: Mapped[bool] = mapped_column(Boolean, default=False)
    totp_secret_enc: Mapped[str | None] = mapped_column(String(300))
    totp_enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    failed_logins: Mapped[int] = mapped_column(Integer, default=0)
    locked_until: Mapped[datetime | None] = mapped_column(UTCDateTime)
    last_login_at: Mapped[datetime | None] = mapped_column(UTCDateTime)

    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, onupdate=utcnow)


class Session(Base):
    """A logged-in device. The refresh cookie holds a random token; only its hash is stored."""

    __tablename__ = "sessions"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    user_agent: Mapped[str | None] = mapped_column(String(300))
    ip: Mapped[str | None] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    last_used_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    expires_at: Mapped[datetime] = mapped_column(UTCDateTime)
    revoked_at: Mapped[datetime | None] = mapped_column(UTCDateTime)


class PasswordReset(Base):
    __tablename__ = "password_resets"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    created_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    expires_at: Mapped[datetime] = mapped_column(UTCDateTime)
    used_at: Mapped[datetime | None] = mapped_column(UTCDateTime)


class AuditLog(Base):
    __tablename__ = "audit_logs"
    __table_args__ = (Index("ix_audit_org_created", "org_id", "created_at"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    org_id: Mapped[int | None] = mapped_column(ForeignKey("organizations.id"))
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), index=True)
    action: Mapped[str] = mapped_column(String(60), index=True)
    entity: Mapped[str | None] = mapped_column(String(40))
    entity_id: Mapped[str | None] = mapped_column(String(40))
    before: Mapped[dict | None] = mapped_column(JSON)
    after: Mapped[dict | None] = mapped_column(JSON)
    ip: Mapped[str | None] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class Notification(Base):
    """In-app notification. Text is rendered by the frontend from kind + data, in the reader's language."""

    __tablename__ = "notifications"

    id: Mapped[int] = mapped_column(primary_key=True)
    org_id: Mapped[int] = mapped_column(ForeignKey("organizations.id"))
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(40))
    data: Mapped[dict] = mapped_column(JSON, default=dict)
    link: Mapped[str | None] = mapped_column(String(300))
    read_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class Integration(Base):
    """An external service key for one company. The secret is Fernet-encrypted; only a hint is ever shown."""

    __tablename__ = "integrations"
    __table_args__ = (UniqueConstraint("org_id", "kind"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    org_id: Mapped[int] = mapped_column(ForeignKey("organizations.id"), index=True)
    kind: Mapped[str] = mapped_column(String(30))
    config: Mapped[dict] = mapped_column(JSON, default=dict)
    secret_enc: Mapped[str | None] = mapped_column(Text)
    secret_hint: Mapped[str | None] = mapped_column(String(20))
    status: Mapped[str] = mapped_column(String(20), default="untested")  # untested | ok | error
    last_test_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    last_test_message: Mapped[str | None] = mapped_column(String(300))
    updated_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, onupdate=utcnow)


# ---------- Phase 1: sales data ----------
# Column names follow the old Google Sheet, so an export in the old layout gives every column back.


class Lead(Base):
    """One institution that may buy. `stage` takes the place of the Sheet's status column."""

    __tablename__ = "leads"
    __table_args__ = (
        UniqueConstraint("org_id", "ref"),
        Index("ix_leads_org_stage", "org_id", "stage"),
        Index("ix_leads_org_dedupe", "org_id", "dedupe_key"),
        Index("ix_leads_org_captured", "org_id", "captured_at"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    org_id: Mapped[int] = mapped_column(ForeignKey("organizations.id"), index=True)
    ref: Mapped[str] = mapped_column(String(40))  # the Sheet's lead_id
    dedupe_key: Mapped[str | None] = mapped_column(Text)
    stage: Mapped[str] = mapped_column(String(20), default="new")
    owner_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), index=True)

    # Where it came from
    source: Mapped[str | None] = mapped_column(String(40))
    source_url: Mapped[str | None] = mapped_column(Text)
    signal_type: Mapped[str | None] = mapped_column(String(40))
    signal_count: Mapped[int | None] = mapped_column(Integer)
    post_text: Mapped[str | None] = mapped_column(Text)
    post_date: Mapped[datetime | None] = mapped_column(UTCDateTime)
    author_name: Mapped[str | None] = mapped_column(Text)
    author_title: Mapped[str | None] = mapped_column(Text)

    # The institution
    institution_name: Mapped[str] = mapped_column(Text)
    institution_type: Mapped[str | None] = mapped_column(String(40))
    country: Mapped[str | None] = mapped_column(String(10))
    city: Mapped[str | None] = mapped_column(Text)
    website: Mapped[str | None] = mapped_column(Text)
    email: Mapped[str | None] = mapped_column(String(254))
    email_status: Mapped[str | None] = mapped_column(String(20))
    phone: Mapped[str | None] = mapped_column(String(40))
    whatsapp: Mapped[str | None] = mapped_column(String(40))
    fb_page_url: Mapped[str | None] = mapped_column(Text)
    student_count: Mapped[int | None] = mapped_column(Integer)
    top_contact_name: Mapped[str | None] = mapped_column(Text)
    top_contact_role: Mapped[str | None] = mapped_column(Text)
    top_contact_priority: Mapped[str | None] = mapped_column(String(10))

    # Score (the Qualifier's work)
    need_score: Mapped[int | None] = mapped_column(Integer)
    urgency_score: Mapped[int | None] = mapped_column(Integer)
    who_score: Mapped[int | None] = mapped_column(Integer)
    stack_bonus: Mapped[int | None] = mapped_column(Integer)
    decay_penalty: Mapped[int | None] = mapped_column(Integer)
    size_bonus: Mapped[int | None] = mapped_column(Integer)
    intent_score: Mapped[int | None] = mapped_column(Integer)
    intent_label: Mapped[str | None] = mapped_column(String(10))
    ai_reason: Mapped[str | None] = mapped_column(Text)
    pain_summary: Mapped[str | None] = mapped_column(Text)
    is_qualified: Mapped[str | None] = mapped_column(String(20))
    gate_fail_reason: Mapped[str | None] = mapped_column(Text)
    qualified_at: Mapped[datetime | None] = mapped_column(UTCDateTime)

    # Outreach
    approved: Mapped[str | None] = mapped_column(String(20))
    channel: Mapped[str | None] = mapped_column(String(60))
    message_subject: Mapped[str | None] = mapped_column(Text)
    message_text: Mapped[str | None] = mapped_column(Text)
    sent_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    delivery_status: Mapped[str | None] = mapped_column(String(40))
    followup_count: Mapped[int | None] = mapped_column(Integer)
    reply_text: Mapped[str | None] = mapped_column(Text)
    reply_category: Mapped[str | None] = mapped_column(String(60))
    reply_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    handoff: Mapped[str | None] = mapped_column(String(60))
    handoff_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    notes: Mapped[str | None] = mapped_column(Text)

    captured_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, onupdate=utcnow)

    product: Mapped[str | None] = mapped_column(String(60))
    product_reason: Mapped[str | None] = mapped_column(Text)
    call_line: Mapped[str | None] = mapped_column(Text)
    call_count: Mapped[int | None] = mapped_column(Integer)
    last_call_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    last_call_outcome: Mapped[str | None] = mapped_column(String(60))
    next_call_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    digest_sent_at: Mapped[datetime | None] = mapped_column(UTCDateTime)

    # Columns of an imported file that have no place above, kept so nothing is lost.
    extra: Mapped[dict] = mapped_column(JSON, default=dict)


class Contact(Base):
    """A person at a lead's institution (decision maker or office)."""

    __tablename__ = "contacts"
    __table_args__ = (UniqueConstraint("org_id", "ref"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    org_id: Mapped[int] = mapped_column(ForeignKey("organizations.id"), index=True)
    ref: Mapped[str] = mapped_column(String(60))  # the Sheet's contact_id
    lead_id: Mapped[int | None] = mapped_column(ForeignKey("leads.id", ondelete="CASCADE"), index=True)
    lead_ref: Mapped[str | None] = mapped_column(String(40))  # as written in the file, also when no lead matched
    institution_name: Mapped[str | None] = mapped_column(Text)
    full_name: Mapped[str | None] = mapped_column(Text)
    role: Mapped[str | None] = mapped_column(Text)
    priority: Mapped[str | None] = mapped_column(String(10))
    email: Mapped[str | None] = mapped_column(String(254))
    email_status: Mapped[str | None] = mapped_column(String(20))
    phone: Mapped[str | None] = mapped_column(String(40))
    whatsapp: Mapped[str | None] = mapped_column(String(40))
    linkedin_url: Mapped[str | None] = mapped_column(Text)
    fb_profile_url: Mapped[str | None] = mapped_column(Text)
    source: Mapped[str | None] = mapped_column(String(60))
    is_signal_author: Mapped[bool] = mapped_column(Boolean, default=False)
    contacted: Mapped[bool] = mapped_column(Boolean, default=False)
    captured_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, onupdate=utcnow)


class LeadEvent(Base):
    """One line of a lead's timeline: who did what (a person, an agent, an import) and when."""

    __tablename__ = "lead_events"
    __table_args__ = (
        Index("ix_lead_events_lead", "lead_id", "created_at"),
        Index("ix_lead_events_org_created", "org_id", "created_at"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    org_id: Mapped[int] = mapped_column(ForeignKey("organizations.id"))
    lead_id: Mapped[int] = mapped_column(ForeignKey("leads.id", ondelete="CASCADE"))
    kind: Mapped[str] = mapped_column(String(40))
    actor: Mapped[str] = mapped_column(String(20), default="user")  # user | agent | system | import | n8n
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    agent: Mapped[str | None] = mapped_column(String(30))
    data: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class Product(Base):
    __tablename__ = "products"
    __table_args__ = (UniqueConstraint("org_id", "ref"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    org_id: Mapped[int] = mapped_column(ForeignKey("organizations.id"), index=True)
    ref: Mapped[str] = mapped_column(String(60))  # the Sheet's product_id
    name: Mapped[str] = mapped_column(Text)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    website: Mapped[str | None] = mapped_column(Text)
    for_whom: Mapped[str | None] = mapped_column(Text)
    problems_solved: Mapped[str | None] = mapped_column(Text)
    buying_signals: Mapped[str | None] = mapped_column(Text)
    one_liner_en: Mapped[str | None] = mapped_column(Text)
    one_liner_bn: Mapped[str | None] = mapped_column(Text)
    pitch_en: Mapped[str | None] = mapped_column(Text)
    pitch_bn: Mapped[str | None] = mapped_column(Text)
    proof: Mapped[str | None] = mapped_column(Text)
    demo_link: Mapped[str | None] = mapped_column(Text)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, onupdate=utcnow)


class Source(Base):
    """Where the Scout looks for leads (a Maps query, a bdjobs search, …) and its limits."""

    __tablename__ = "sources"
    __table_args__ = (UniqueConstraint("org_id", "type", "value"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    org_id: Mapped[int] = mapped_column(ForeignKey("organizations.id"), index=True)
    type: Mapped[str] = mapped_column(String(40))
    value: Mapped[str] = mapped_column(Text)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    note: Mapped[str | None] = mapped_column(Text)
    # the country the search is for (ISO 3166 two letters): Bangladesh sources are Rafi's, the others Zara's
    country: Mapped[str | None] = mapped_column(String(2))
    # what a feed needs beyond its value, e.g. Web Scraper start URLs
    options: Mapped[dict] = mapped_column(JSON, default=dict)
    last_run_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    # the last run's outcome: which tool answered, or why none did
    last_result: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class Template(Base):
    __tablename__ = "templates"
    __table_args__ = (UniqueConstraint("org_id", "ref"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    org_id: Mapped[int] = mapped_column(ForeignKey("organizations.id"), index=True)
    ref: Mapped[str] = mapped_column(String(60))  # the Sheet's template_id
    channel: Mapped[str | None] = mapped_column(String(20))
    language: Mapped[str | None] = mapped_column(String(5))
    subject: Mapped[str | None] = mapped_column(Text)
    body: Mapped[str] = mapped_column(Text, default="")
    is_html: Mapped[bool] = mapped_column(Boolean, default=False)
    # what a draft from this template is sent as unless a person picks the other: plain | html (Tania's design)
    format: Mapped[str] = mapped_column(String(10), default="plain", server_default="plain")
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    version: Mapped[int] = mapped_column(Integer, default=1)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, onupdate=utcnow)


class Call(Base):
    """A line of a daily call list and what came of it."""

    __tablename__ = "calls"
    __table_args__ = (UniqueConstraint("org_id", "ref"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    org_id: Mapped[int] = mapped_column(ForeignKey("organizations.id"), index=True)
    ref: Mapped[str] = mapped_column(String(80))  # the Sheet's call_id
    date: Mapped[dt.date | None] = mapped_column(Date)  # dt.date: this column's name hides `date` below
    lead_id: Mapped[int | None] = mapped_column(ForeignKey("leads.id", ondelete="SET NULL"), index=True)
    lead_ref: Mapped[str | None] = mapped_column(String(40))
    institution: Mapped[str | None] = mapped_column(Text)
    contact: Mapped[str | None] = mapped_column(Text)
    role: Mapped[str | None] = mapped_column(Text)
    phone: Mapped[str | None] = mapped_column(String(40))
    whatsapp_link: Mapped[str | None] = mapped_column(Text)
    product: Mapped[str | None] = mapped_column(Text)
    reason: Mapped[str | None] = mapped_column(Text)
    script: Mapped[str | None] = mapped_column(Text)
    outcome: Mapped[str | None] = mapped_column(String(60))
    callback_date: Mapped[dt.date | None] = mapped_column(Date)
    notes: Mapped[str | None] = mapped_column(Text)
    caller: Mapped[str | None] = mapped_column(Text)
    synced: Mapped[str | None] = mapped_column(String(20))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class DmRole(Base):
    """Decision-maker roles the Investigator looks for, with their priority (P1 highest)."""

    __tablename__ = "dm_roles"
    __table_args__ = (UniqueConstraint("org_id", "role"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    org_id: Mapped[int] = mapped_column(ForeignKey("organizations.id"), index=True)
    role: Mapped[str] = mapped_column(String(200))
    priority: Mapped[str | None] = mapped_column(String(10))
    keywords: Mapped[str | None] = mapped_column(Text)


class Setting(Base):
    """Pipeline rules from the old Sheet's settings tab (score limits, gates, budgets). Never secrets."""

    __tablename__ = "settings"
    __table_args__ = (UniqueConstraint("org_id", "key"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    org_id: Mapped[int] = mapped_column(ForeignKey("organizations.id"), index=True)
    key: Mapped[str] = mapped_column(String(80))
    value: Mapped[str | None] = mapped_column(Text)
    description: Mapped[str | None] = mapped_column(Text)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, onupdate=utcnow)


class ImportJob(Base):
    """One import: the file is read, previewed, then run. The parsed rows wait in data/import/jobs/."""

    __tablename__ = "import_jobs"
    __table_args__ = (Index("ix_import_jobs_org_created", "org_id", "created_at"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    org_id: Mapped[int] = mapped_column(ForeignKey("organizations.id"))
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    kind: Mapped[str] = mapped_column(String(20))  # sheet | xlsx | csv
    filename: Mapped[str] = mapped_column(String(200))
    status: Mapped[str] = mapped_column(String(20), default="preview")  # preview | done | failed
    options: Mapped[dict] = mapped_column(JSON, default=dict)
    summary: Mapped[dict] = mapped_column(JSON, default=dict)
    error: Mapped[str | None] = mapped_column(String(300))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    finished_at: Mapped[datetime | None] = mapped_column(UTCDateTime)


# ---------- Phase 2: agents ----------


class Agent(Base):
    """One AI worker of a company and how it runs. Every agent starts off: a person switches it on."""

    __tablename__ = "agents"
    __table_args__ = (UniqueConstraint("org_id", "code"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    org_id: Mapped[int] = mapped_column(ForeignKey("organizations.id"), index=True)
    code: Mapped[str] = mapped_column(String(30))
    mode: Mapped[str] = mapped_column(String(10), default="off")  # off | dry_run | live
    interval_minutes: Mapped[int] = mapped_column(Integer, default=60)
    config: Mapped[dict] = mapped_column(JSON, default=dict)  # this agent's own limits, over the settings
    next_run_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    last_run_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    last_status: Mapped[str | None] = mapped_column(String(20))  # ok | error | skipped | running
    last_summary: Mapped[str | None] = mapped_column(Text)
    updated_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, onupdate=utcnow)


class AgentRun(Base):
    """One cycle of an agent: what it planned, what it did, what it cost."""

    __tablename__ = "agent_runs"
    __table_args__ = (Index("ix_agent_runs_org_agent", "org_id", "agent", "started_at"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    org_id: Mapped[int] = mapped_column(ForeignKey("organizations.id"))
    agent: Mapped[str] = mapped_column(String(30))
    trigger: Mapped[str] = mapped_column(String(20))  # schedule | manual
    mode: Mapped[str] = mapped_column(String(10))  # dry_run | live
    status: Mapped[str] = mapped_column(String(20), default="running")  # running | ok | error | skipped
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    started_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    finished_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    items_in: Mapped[int] = mapped_column(Integer, default=0)
    items_out: Mapped[int] = mapped_column(Integer, default=0)
    cost_usd: Mapped[float] = mapped_column(Float, default=0.0)
    summary: Mapped[str | None] = mapped_column(Text)
    plan: Mapped[dict] = mapped_column(JSON, default=dict)
    log: Mapped[list] = mapped_column(JSON, default=list)
    error: Mapped[str | None] = mapped_column(Text)


class AiCall(Base):
    """One request to an AI model: tokens, cost and time, for the Models page and the budget."""

    __tablename__ = "ai_calls"
    __table_args__ = (Index("ix_ai_calls_org_created", "org_id", "created_at"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    org_id: Mapped[int] = mapped_column(ForeignKey("organizations.id"))
    agent: Mapped[str | None] = mapped_column(String(30))
    task: Mapped[str] = mapped_column(String(40))
    profile: Mapped[str | None] = mapped_column(String(20))
    model: Mapped[str] = mapped_column(String(120))  # asked for
    model_used: Mapped[str | None] = mapped_column(String(120))  # answered (a fallback, when the first was down)
    run_id: Mapped[int | None] = mapped_column(ForeignKey("agent_runs.id", ondelete="SET NULL"), index=True)
    lead_id: Mapped[int | None] = mapped_column(ForeignKey("leads.id", ondelete="SET NULL"))
    attempt: Mapped[int] = mapped_column(Integer, default=1)
    prompt_tokens: Mapped[int] = mapped_column(Integer, default=0)
    completion_tokens: Mapped[int] = mapped_column(Integer, default=0)
    cost_usd: Mapped[float] = mapped_column(Float, default=0.0)
    latency_ms: Mapped[int] = mapped_column(Integer, default=0)
    ok: Mapped[bool] = mapped_column(Boolean, default=True)
    error: Mapped[str | None] = mapped_column(String(300))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class Alert(Base):
    """A problem Sentinel found. It stays open until a later check no longer sees it."""

    __tablename__ = "alerts"
    __table_args__ = (Index("ix_alerts_org_status", "org_id", "status"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    org_id: Mapped[int] = mapped_column(ForeignKey("organizations.id"))
    key: Mapped[str] = mapped_column(String(60))
    level: Mapped[str] = mapped_column(String(10))  # warning | critical
    title: Mapped[str] = mapped_column(Text)
    detail: Mapped[str | None] = mapped_column(Text)
    data: Mapped[dict] = mapped_column(JSON, default=dict)  # numbers for the reader's language
    status: Mapped[str] = mapped_column(String(10), default="open")  # open | resolved
    count: Mapped[int] = mapped_column(Integer, default=1)
    first_seen_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    last_seen_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    last_sent_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    resolved_at: Mapped[datetime | None] = mapped_column(UTCDateTime)


class LeadResearch(Base):
    """What Tanvir read about a lead (its website), and how the scoring of it went."""

    __tablename__ = "lead_research"

    id: Mapped[int] = mapped_column(primary_key=True)
    org_id: Mapped[int] = mapped_column(ForeignKey("organizations.id"), index=True)
    lead_id: Mapped[int] = mapped_column(ForeignKey("leads.id", ondelete="CASCADE"), unique=True)
    website: Mapped[str | None] = mapped_column(Text)
    ok: Mapped[bool] = mapped_column(Boolean, default=False)
    error: Mapped[str | None] = mapped_column(String(300))
    via: Mapped[str | None] = mapped_column(String(20))
    title: Mapped[str | None] = mapped_column(Text)
    pages: Mapped[list] = mapped_column(JSON, default=list)  # [{url, kind, chars}]
    text: Mapped[str | None] = mapped_column(Text)
    emails: Mapped[list] = mapped_column(JSON, default=list)  # [{email, mx}]
    phones: Mapped[list] = mapped_column(JSON, default=list)
    facebook: Mapped[list] = mapped_column(JSON, default=list)
    linkedin: Mapped[list] = mapped_column(JSON, default=list)
    powered_by: Mapped[list] = mapped_column(JSON, default=list)
    system_hints: Mapped[list] = mapped_column(JSON, default=list)
    copyright_year: Mapped[int | None] = mapped_column(Integer)
    fetched_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    score_attempts: Mapped[int] = mapped_column(Integer, default=0)
    last_error: Mapped[str | None] = mapped_column(Text)
    scored_at: Mapped[datetime | None] = mapped_column(UTCDateTime)


# ---------- Phase 3: outreach ----------


class Message(Base):
    """A message to a lead: Sadia's drafts, approved and sent emails, follow-ups, WhatsApp texts, answers to replies.
    Nothing leaves without a person's approval unless the company switched that on (auto_send, followup_auto)."""

    __tablename__ = "messages"
    __table_args__ = (
        Index("ix_messages_org_status", "org_id", "status"),
        Index("ix_messages_lead", "lead_id", "created_at"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    org_id: Mapped[int] = mapped_column(ForeignKey("organizations.id"))
    lead_id: Mapped[int] = mapped_column(ForeignKey("leads.id", ondelete="CASCADE"))
    channel: Mapped[str] = mapped_column(String(20))  # email | whatsapp
    kind: Mapped[str] = mapped_column(String(20), default="first")  # first | followup | answer
    step: Mapped[int] = mapped_column(Integer, default=0)  # 0 = first message, 1.. = follow-up number
    # draft | held (a cold lead's WhatsApp text, for later) | approved | sent | failed | skipped | cancelled
    status: Mapped[str] = mapped_column(String(20), default="draft")
    to_addr: Mapped[str | None] = mapped_column(String(254))
    to_name: Mapped[str | None] = mapped_column(Text)
    subject: Mapped[str | None] = mapped_column(Text)
    body: Mapped[str] = mapped_column(Text, default="")
    language: Mapped[str | None] = mapped_column(String(5))
    template_ref: Mapped[str | None] = mapped_column(String(60))
    meta: Mapped[dict] = mapped_column(JSON, default=dict)  # personal line, call line, checks, model, feedback
    agent: Mapped[str | None] = mapped_column(String(30))  # who wrote it; None = a person
    created_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    approved_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    approved_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    due_at: Mapped[datetime | None] = mapped_column(UTCDateTime)  # a follow-up is not sent before this
    sent_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    provider_id: Mapped[str | None] = mapped_column(String(200))  # Brevo's message id
    error: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, onupdate=utcnow)


class Reply(Base):
    """A message from a lead: pasted by a person (WhatsApp, a call) or read from the company mailbox.
    Nusrat reads it: what kind of reply, a short summary and a suggested answer."""

    __tablename__ = "replies"
    __table_args__ = (
        Index("ix_replies_org_status", "org_id", "status"),
        UniqueConstraint("org_id", "external_id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    org_id: Mapped[int] = mapped_column(ForeignKey("organizations.id"))
    lead_id: Mapped[int | None] = mapped_column(ForeignKey("leads.id", ondelete="CASCADE"), index=True)
    channel: Mapped[str] = mapped_column(String(20))  # email | whatsapp | call | other
    source: Mapped[str] = mapped_column(String(20), default="paste")  # paste | mailbox
    from_addr: Mapped[str | None] = mapped_column(String(254))
    from_name: Mapped[str | None] = mapped_column(Text)
    subject: Mapped[str | None] = mapped_column(Text)
    text: Mapped[str] = mapped_column(Text)
    received_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    external_id: Mapped[str | None] = mapped_column(String(300))  # the mail's Message-ID: never read twice
    status: Mapped[str] = mapped_column(String(20), default="new")  # new | read | handled | ignored
    category: Mapped[str | None] = mapped_column(String(30))  # Interested | Question | Not now | Not interested | Unsubscribe
    summary: Mapped[str | None] = mapped_column(Text)
    confidence: Mapped[float | None] = mapped_column(Float)
    timeline_months: Mapped[float | None] = mapped_column(Float)
    student_count: Mapped[int | None] = mapped_column(Integer)
    answer: Mapped[str | None] = mapped_column(Text)  # Nusrat's suggested answer
    hot: Mapped[bool] = mapped_column(Boolean, default=False)
    model: Mapped[str | None] = mapped_column(String(120))
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    error: Mapped[str | None] = mapped_column(Text)
    classified_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    handled_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    handled_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    answer_message_id: Mapped[int | None] = mapped_column(ForeignKey("messages.id", ondelete="SET NULL"))
    created_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class Suppression(Base):
    """Never contact again: an email address, a phone number or a whole domain."""

    __tablename__ = "suppressions"
    __table_args__ = (UniqueConstraint("org_id", "kind", "value"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    org_id: Mapped[int] = mapped_column(ForeignKey("organizations.id"), index=True)
    kind: Mapped[str] = mapped_column(String(10))  # email | phone | domain
    value: Mapped[str] = mapped_column(String(254))  # email and domain lower-case, phone as 880…
    reason: Mapped[str] = mapped_column(String(30), default="manual")  # unsubscribe | not_interested | bounce | manual
    note: Mapped[str | None] = mapped_column(Text)
    lead_id: Mapped[int | None] = mapped_column(ForeignKey("leads.id", ondelete="SET NULL"))
    created_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class LeadGuide(Base):
    """Arif's playbook for one lead: the angle, what to say, questions to ask, answers to objections."""

    __tablename__ = "lead_guides"

    id: Mapped[int] = mapped_column(primary_key=True)
    org_id: Mapped[int] = mapped_column(ForeignKey("organizations.id"), index=True)
    lead_id: Mapped[int] = mapped_column(ForeignKey("leads.id", ondelete="CASCADE"), unique=True)
    content: Mapped[dict] = mapped_column(JSON, default=dict)
    language: Mapped[str | None] = mapped_column(String(5))
    model: Mapped[str | None] = mapped_column(String(120))
    cost_usd: Mapped[float] = mapped_column(Float, default=0.0)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    error: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, onupdate=utcnow)


# ---------- Phase 5: intelligence ----------


class Proposal(Base):
    """A change an agent suggests (a new search, a rule): nothing changes until a person approves it."""

    __tablename__ = "proposals"
    __table_args__ = (Index("ix_proposals_org_status", "org_id", "status"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    org_id: Mapped[int] = mapped_column(ForeignKey("organizations.id"))
    agent: Mapped[str] = mapped_column(String(30))
    kind: Mapped[str] = mapped_column(String(30))  # source_add | setting | note
    title: Mapped[str] = mapped_column(Text)
    detail: Mapped[str | None] = mapped_column(Text)
    payload: Mapped[dict] = mapped_column(JSON, default=dict)
    status: Mapped[str] = mapped_column(String(20), default="open")  # open | approved | dismissed | failed
    result: Mapped[str | None] = mapped_column(Text)
    decided_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    decided_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class Report(Base):
    """Farhan's weekly report: the numbers, and a short written reading of them."""

    __tablename__ = "reports"
    __table_args__ = (Index("ix_reports_org_created", "org_id", "created_at"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    org_id: Mapped[int] = mapped_column(ForeignKey("organizations.id"))
    agent: Mapped[str] = mapped_column(String(30), default="farhan")
    kind: Mapped[str] = mapped_column(String(20), default="weekly")
    period_start: Mapped[datetime] = mapped_column(UTCDateTime)
    period_end: Mapped[datetime] = mapped_column(UTCDateTime)
    data: Mapped[dict] = mapped_column(JSON, default=dict)
    narrative: Mapped[dict] = mapped_column(JSON, default=dict)  # headline, findings, suggestions
    language: Mapped[str | None] = mapped_column(String(5))
    model: Mapped[str | None] = mapped_column(String(120))
    cost_usd: Mapped[float] = mapped_column(Float, default=0.0)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class ChatMessage(Base):
    """One line of a person's conversation with Maya (their own; nobody else reads it)."""

    __tablename__ = "chat_messages"
    __table_args__ = (Index("ix_chat_messages_user", "user_id", "created_at"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    org_id: Mapped[int] = mapped_column(ForeignKey("organizations.id"))
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    role: Mapped[str] = mapped_column(String(20))  # user | assistant
    content: Mapped[str] = mapped_column(Text, default="")
    data: Mapped[dict] = mapped_column(JSON, default=dict)  # tools used, actions offered, cost
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class KnowledgeDoc(Base):
    """The email knowledge base: the company's own material (documents, past emails, brochures, pictures) that
    Tania reads to write the style guide and the designed emails. kind "style_guide" is the guide itself."""

    __tablename__ = "knowledge_docs"
    __table_args__ = (Index("ix_knowledge_org_kind", "org_id", "kind"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    org_id: Mapped[int] = mapped_column(ForeignKey("organizations.id"))
    title: Mapped[str] = mapped_column(String(200))
    # guide | example | product | brand | image | other | style_guide
    kind: Mapped[str] = mapped_column(String(20), default="other")
    source: Mapped[str] = mapped_column(String(10), default="upload")  # upload | paste | agent
    filename: Mapped[str | None] = mapped_column(String(255))
    mime: Mapped[str | None] = mapped_column(String(100))
    text: Mapped[str] = mapped_column(Text, default="")  # what the agents read
    html: Mapped[str | None] = mapped_column(Text)  # an uploaded HTML email, shown only in a sandboxed preview
    image_path: Mapped[str | None] = mapped_column(String(200))  # a picture for the designed emails (PNG)
    data: Mapped[dict] = mapped_column(JSON, default=dict)  # the style guide's parts, brand colour, logo
    size: Mapped[int] = mapped_column(Integer, default=0)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    model: Mapped[str | None] = mapped_column(String(120))
    created_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, onupdate=utcnow)

