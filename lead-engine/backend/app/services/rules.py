"""The company's pipeline rules (the old Sheet's settings tab), read the way the n8n workflows read them."""

import math

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import DmRole, Product, Setting

_OFF = {"no", "off", "false", "0"}


class Rules:
    """Setting values are text. An empty value means "not set": the default applies, as in n8n."""

    def __init__(self, values: dict[str, str | None]):
        self.values = {str(k).strip(): str(v if v is not None else "").strip() for k, v in values.items()}

    def text(self, key: str, default: str = "") -> str:
        return self.values.get(key) or default

    def num(self, key: str, default: float) -> float:
        raw = self.values.get(key, "")
        try:
            n = float(raw)
        except ValueError:
            return default
        return n if raw and math.isfinite(n) else default

    def int(self, key: str, default: int) -> int:
        return int(self.num(key, default))

    def on(self, key: str, default: bool = True) -> bool:
        """`yes` unless written as no/off (n8n: String(S.x || 'yes').toLowerCase() !== 'no')."""
        raw = self.values.get(key, "").lower()
        return default if not raw else raw not in _OFF


async def load_rules(db: AsyncSession, org_id: int) -> Rules:
    rows = await db.execute(select(Setting.key, Setting.value).where(Setting.org_id == org_id))
    return Rules({k: v for k, v in rows})


async def set_rule(db: AsyncSession, org_id: int, key: str, value: str | None, description: str | None = None) -> None:
    row = await db.scalar(select(Setting).where(Setting.org_id == org_id, Setting.key == key))
    if row is None:
        db.add(Setting(org_id=org_id, key=key, value=value, description=description))
    else:
        row.value = value


# ---------- decision-maker roles (the "roles" tab) ----------

def _norm_words(s: str | None) -> str:
    import re

    return re.sub(r"[^a-z0-9\u0980-\u09ff]+", " ", str(s or "").lower()).strip()


class RoleMatcher:
    """Whole words only, longest keyword first: "vice principal" is P2 and is not also read as "principal" (P1)."""

    def __init__(self, roles: list[tuple[str, str | None, str | None]]):
        keys: list[tuple[str, str]] = []
        for role, priority, keywords in roles:
            p = str(priority or "").strip().upper()[:2]
            if p not in ("P1", "P2", "P3"):
                continue
            for k in [role, *str(keywords or "").split(",")]:
                k = _norm_words(k)
                if k:
                    keys.append((k, p))
        self.keys = sorted(keys, key=lambda kp: -len(kp[0]))

    def priority(self, title: str | None) -> str:
        t = " " + _norm_words(title) + " "
        if not t.strip():
            return ""
        best = ""
        for k, p in self.keys:
            if f" {k} " in t:
                if not best or p < best:
                    best = p
                t = t.replace(f" {k} ", " # ")
        return best


async def load_roles(db: AsyncSession, org_id: int) -> RoleMatcher:
    rows = await db.execute(select(DmRole.role, DmRole.priority, DmRole.keywords).where(DmRole.org_id == org_id))
    return RoleMatcher([tuple(r) for r in rows])


# ---------- products (the "products" tab) ----------

# The product the agents talk about when the company has listed none (and the blanks of a listed one):
# built from the company profile, so a new company never pitches somebody else's product.
EMPTY_PRODUCT = {
    "product_id": "main", "name": "", "website": "", "for_whom": "", "problems_solved": "", "buying_signals": "",
    "one_liner_en": "", "one_liner_bn": "", "pitch_en": "", "pitch_bn": "", "proof": "", "demo_link": "",
}
_PRODUCT_FIELDS = (
    "name", "website", "for_whom", "problems_solved", "buying_signals", "one_liner_en", "one_liner_bn",
    "pitch_en", "pitch_bn", "proof", "demo_link",
)


class Catalog:
    def __init__(self, products: list[dict], default: dict | None = None):
        self.products = products
        self.default = default or dict(EMPTY_PRODUCT)

    @property
    def listed(self) -> list[dict]:
        return self.products or [self.default]

    def by_id(self, ident: str | None) -> dict:
        k = str(ident or "").strip().lower()
        for p in self.products:
            if str(p["product_id"]).strip().lower() == k:
                return p
        for p in self.products:
            if str(p["name"]).strip().lower() == k:
                return p
        return self.products[0] if self.products else self.default


def default_product(org, prof=None) -> dict:
    from app.services.profile import profile_of

    prof = prof or profile_of(org)
    base = prof.product_defaults(getattr(org, "name", "") or "", getattr(org, "website", None))
    product_id = str(base.get("name") or "main").strip().lower().replace(" ", "-") or "main"
    return {**EMPTY_PRODUCT, **base, "product_id": product_id}


async def load_catalog(db: AsyncSession, org_id: int) -> Catalog:
    from app.db.models import Organization

    default = default_product(await db.get(Organization, org_id))
    out = []
    for p in await db.scalars(select(Product).where(Product.org_id == org_id, Product.active.is_(True)).order_by(Product.id)):
        row = dict(default, product_id=p.ref)
        for f in _PRODUCT_FIELDS:
            v = getattr(p, f)
            if v is not None and str(v).strip():
                row[f] = v
        out.append(row)
    return Catalog(out, default)
