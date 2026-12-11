from datetime import datetime
from typing import Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    EmailStr,
    Field,
    create_model,
    field_validator,
)

from app.db import models as M
from app.services.images import upload_url
from app.services.leads import STAGES

Lang = Literal["bn", "en"]
Theme = Literal["light", "dark", "system"]
RoleName = Literal["admin", "supervisor", "user"]


def _strip(v: str | None) -> str | None:
    if v is None:
        return None
    v = v.strip()
    return v or None


class Out(BaseModel):
    model_config = ConfigDict(from_attributes=True)


# ---------- auth ----------
class LoginIn(BaseModel):
    email: EmailStr
    password: str = Field(max_length=200)


class MfaLoginIn(BaseModel):
    mfa_token: str
    code: str = Field(min_length=6, max_length=8)


class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int


class LoginOut(BaseModel):
    mfa_required: bool = False
    mfa_token: str | None = None
    access_token: str | None = None
    expires_in: int | None = None


class RegisterIn(BaseModel):
    full_name: str = Field(min_length=2, max_length=120)
    email: EmailStr
    password: str = Field(max_length=200)
    phone: str | None = Field(default=None, max_length=40)
    title: str | None = Field(default=None, max_length=120)
    note: str | None = Field(default=None, max_length=1000)

    _s = field_validator("full_name", "phone", "title", "note")(_strip)


class ForgotIn(BaseModel):
    email: EmailStr


class ResetIn(BaseModel):
    token: str
    password: str = Field(max_length=200)


# ---------- users ----------
class UserOut(Out):
    id: int
    email: str
    full_name: str
    title: str | None
    department: str | None
    phone: str | None
    whatsapp: str | None
    avatar_url: str | None = None
    role: str
    status: str
    is_org_owner: bool
    is_platform_owner: bool
    supervisor_id: int | None
    language: str | None
    theme: str
    timezone: str | None
    totp_enabled: bool
    request_note: str | None
    last_login_at: datetime | None
    approved_at: datetime | None
    created_at: datetime

    @classmethod
    def of(cls, user) -> "UserOut":
        out = cls.model_validate(user)
        out.avatar_url = upload_url(user.avatar_path)
        return out


class OrgOut(Out):
    id: int
    slug: str
    name: str
    status: str
    plan: str
    website: str | None
    email: str | None
    phone: str | None
    whatsapp_number: str | None
    address: str | None
    logo_url: str | None = None
    default_language: str
    timezone: str
    description: str | None = None
    industry: str | None = None
    profile: dict = {}
    agent_names: dict = {}

    @classmethod
    def of(cls, org) -> "OrgOut":
        from app.services.profile import effective_profile

        out = cls.model_validate(org)
        out.logo_url = upload_url(org.logo_path)
        out.profile = effective_profile(org)
        out.agent_names = org.agent_names or {}
        return out


class MeOut(BaseModel):
    user: UserOut
    org: OrgOut
    email_signature: str | None
    notify_prefs: dict
    permissions: list[str]
    needs_password_change: bool
    needs_2fa_setup: bool


class MeUpdateIn(BaseModel):
    full_name: str | None = Field(default=None, min_length=2, max_length=120)
    title: str | None = Field(default=None, max_length=120)
    department: str | None = Field(default=None, max_length=120)
    phone: str | None = Field(default=None, max_length=40)
    whatsapp: str | None = Field(default=None, max_length=40)
    language: Lang | None = None
    theme: Theme | None = None
    timezone: str | None = Field(default=None, max_length=64)
    email_signature: str | None = Field(default=None, max_length=4000)
    notify_prefs: dict | None = None

    _s = field_validator("full_name", "title", "department", "phone", "whatsapp", "timezone")(_strip)


class PasswordChangeIn(BaseModel):
    current_password: str = Field(max_length=200)
    new_password: str = Field(max_length=200)


class TotpSetupOut(BaseModel):
    secret: str
    otpauth_uri: str


class TotpCodeIn(BaseModel):
    code: str = Field(min_length=6, max_length=8)


class TotpDisableIn(BaseModel):
    password: str = Field(max_length=200)
    code: str = Field(min_length=6, max_length=8)


class SessionOut(Out):
    id: int
    user_agent: str | None
    ip: str | None
    created_at: datetime
    last_used_at: datetime
    current: bool = False


class ApproveIn(BaseModel):
    role: RoleName = "user"
    supervisor_id: int | None = None


class RejectIn(BaseModel):
    reason: str | None = Field(default=None, max_length=500)


class UserUpdateIn(BaseModel):
    role: RoleName | None = None
    supervisor_id: int | None = None
    clear_supervisor: bool = False
    title: str | None = Field(default=None, max_length=120)
    department: str | None = Field(default=None, max_length=120)

    _s = field_validator("title", "department")(_strip)


class ResetLinkOut(BaseModel):
    url: str
    expires_at: datetime


# ---------- organisation ----------
class OrgUpdateIn(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=200)
    website: str | None = Field(default=None, max_length=300)
    email: EmailStr | None = None
    phone: str | None = Field(default=None, max_length=40)
    whatsapp_number: str | None = Field(default=None, max_length=40)
    address: str | None = Field(default=None, max_length=1000)
    default_language: Lang | None = None
    timezone: str | None = Field(default=None, max_length=64)
    description: str | None = Field(default=None, max_length=2000)
    industry: str | None = Field(default=None, max_length=200)
    # the company profile (services/profile.py) and agent names: cleaned on save, unknown keys dropped
    profile: dict | None = None
    agent_names: dict[str, dict[str, str | None]] | None = None

    _s = field_validator("name", "website", "phone", "whatsapp_number", "address", "timezone", "description",
                         "industry")(_strip)


# ---------- integrations ----------
class IntegrationOut(BaseModel):
    kind: str
    group: str
    phase: int
    available: bool
    secret_label: str | None
    config_fields: list[dict]
    docs_url: str | None
    configured: bool
    secret_hint: str | None
    config: dict
    status: str | None
    last_test_at: datetime | None
    last_test_message: str | None
    updated_at: datetime | None


class IntegrationIn(BaseModel):
    secret: str | None = Field(default=None, min_length=8, max_length=500)
    config: dict[str, str] | None = None


# ---------- misc ----------
class AuditOut(BaseModel):
    id: int
    action: str
    entity: str | None
    entity_id: str | None
    before: dict | None
    after: dict | None
    ip: str | None
    created_at: datetime
    user_id: int | None
    user_name: str | None


class NotificationOut(Out):
    id: int
    kind: str
    data: dict
    link: str | None
    read_at: datetime | None
    created_at: datetime


class NotificationsOut(BaseModel):
    unread: int
    items: list[NotificationOut]


class ChecklistItem(BaseModel):
    key: str
    done: bool
    link: str
    phase: int = 0


class MetaOut(BaseModel):
    app_name: str
    version: str
    org_name: str | None
    org_logo_url: str | None
    default_language: str
    registration_open: bool


# ---------- Phase 1: leads, data ----------
def _columns_model(name: str, model: type, exclude: tuple[str, ...] = ()) -> type[BaseModel]:
    """An output model with every column of a table (org_id left out), so the API always matches the database."""
    fields: dict = {}
    for col in model.__table__.columns:
        if col.name == "org_id" or col.name in exclude:
            continue
        try:
            py = col.type.python_type
        except NotImplementedError:  # a TypeDecorator such as UTCDateTime: use what it stores
            py = col.type.impl_instance.python_type
        fields[col.name] = (py | None, None)
    return create_model(name, __base__=Out, **fields)


LeadOut = _columns_model("LeadOut", M.Lead)
# The table view leaves out the long texts; the detail drawer has them.
LeadRow = _columns_model(
    "LeadRow", M.Lead,
    exclude=("post_text", "ai_reason", "pain_summary", "message_text", "reply_text", "product_reason", "call_line",
             "notes", "source_url", "extra", "gate_fail_reason"),
)
ContactOut = _columns_model("ContactOut", M.Contact)
CallOut = _columns_model("CallOut", M.Call)
ProductOut = _columns_model("ProductOut", M.Product)
SourceOut = _columns_model("SourceOut", M.Source)
TemplateOut = _columns_model("TemplateOut", M.Template)
DmRoleOut = _columns_model("DmRoleOut", M.DmRole)
SettingOut = _columns_model("SettingOut", M.Setting)


class ContactRow(ContactOut):  # type: ignore[valid-type,misc]
    lead_name: str | None = None


class CallRow(CallOut):  # type: ignore[valid-type,misc]
    lead_name: str | None = None


class LeadPage(BaseModel):
    items: list[LeadRow]  # type: ignore[valid-type]
    total: int
    page: int
    page_size: int


class ContactPage(BaseModel):
    items: list[ContactRow]
    total: int
    page: int
    page_size: int


class EventOut(Out):
    id: int
    kind: str
    actor: str
    user_id: int | None
    user_name: str | None = None
    agent: str | None
    data: dict
    created_at: datetime


class LeadDetailOut(BaseModel):
    lead: LeadOut  # type: ignore[valid-type]
    owner_name: str | None
    contacts: list[ContactOut]  # type: ignore[valid-type]
    events: list[EventOut]
    calls: list[CallOut]  # type: ignore[valid-type]


def _stage(v: str | None) -> str | None:
    if v is not None and v not in STAGES:
        raise ValueError("unknown stage")
    return v


class LeadCreateIn(BaseModel):
    institution_name: str = Field(min_length=2, max_length=300)
    institution_type: str | None = Field(default=None, max_length=40)
    city: str | None = Field(default=None, max_length=200)
    website: str | None = Field(default=None, max_length=500)
    email: EmailStr | None = None
    phone: str | None = Field(default=None, max_length=40)
    whatsapp: str | None = Field(default=None, max_length=40)
    fb_page_url: str | None = Field(default=None, max_length=500)
    notes: str | None = Field(default=None, max_length=4000)
    product: str | None = Field(default=None, max_length=60)

    _s = field_validator("institution_name", "institution_type", "city", "website", "phone", "whatsapp",
                         "fb_page_url", "notes", "product")(_strip)


class LeadUpdateIn(BaseModel):
    stage: str | None = None
    owner_id: int | None = None
    clear_owner: bool = False
    institution_name: str | None = Field(default=None, min_length=2, max_length=300)
    institution_type: str | None = Field(default=None, max_length=40)
    city: str | None = Field(default=None, max_length=200)
    website: str | None = Field(default=None, max_length=500)
    email: EmailStr | None = None
    phone: str | None = Field(default=None, max_length=40)
    whatsapp: str | None = Field(default=None, max_length=40)
    fb_page_url: str | None = Field(default=None, max_length=500)
    top_contact_name: str | None = Field(default=None, max_length=200)
    top_contact_role: str | None = Field(default=None, max_length=200)
    student_count: int | None = Field(default=None, ge=0, le=1_000_000)
    product: str | None = Field(default=None, max_length=60)
    notes: str | None = Field(default=None, max_length=10000)

    _stage = field_validator("stage")(_stage)


class NoteIn(BaseModel):
    text: str = Field(min_length=1, max_length=4000)


class BulkIn(BaseModel):
    ids: list[int] = Field(min_length=1, max_length=2000)
    action: Literal["stage", "assign", "delete"]
    stage: str | None = None
    owner_id: int | None = None

    _stage = field_validator("stage")(_stage)


class PipelineCard(BaseModel):
    id: int
    institution_name: str
    city: str | None
    institution_type: str | None
    source: str | None
    intent_label: str | None
    intent_score: int | None
    owner_id: int | None
    has_email: bool
    has_phone: bool
    updated_at: datetime


class PipelineColumn(BaseModel):
    stage: str
    count: int
    items: list[PipelineCard]


class ProductIn(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    active: bool | None = None
    website: str | None = Field(default=None, max_length=500)
    for_whom: str | None = Field(default=None, max_length=2000)
    problems_solved: str | None = Field(default=None, max_length=4000)
    buying_signals: str | None = Field(default=None, max_length=4000)
    one_liner_en: str | None = Field(default=None, max_length=1000)
    one_liner_bn: str | None = Field(default=None, max_length=1000)
    pitch_en: str | None = Field(default=None, max_length=6000)
    pitch_bn: str | None = Field(default=None, max_length=6000)
    proof: str | None = Field(default=None, max_length=4000)
    demo_link: str | None = Field(default=None, max_length=500)


class ImportJobOut(Out):
    id: int
    kind: str
    filename: str
    status: str
    options: dict
    summary: dict
    error: str | None
    created_at: datetime
    finished_at: datetime | None
    user_id: int | None
    user_name: str | None = None


class SheetOptionIn(BaseModel):
    table: str | None = None
    mapping: dict[str, str | None] | None = None


class ImportOptionsIn(BaseModel):
    policy: Literal["fill", "overwrite", "skip"] = "fill"
    sheets: dict[str, SheetOptionIn] = {}


class SnapshotIn(BaseModel):
    name: str = Field(pattern=r"^sheet_snapshot_[0-9-]+\.json$")


class SnapshotOut(BaseModel):
    name: str
    taken_at: str | None
    size: int
    tabs: dict[str, int]
