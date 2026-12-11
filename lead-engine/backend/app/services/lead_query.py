"""Who sees which leads, and the filters the Leads table, the Pipeline and exports share."""

import re
from dataclasses import dataclass, field

from sqlalchemy import Select, or_

from app.core.deps import has_perm
from app.db.models import Lead, User


def visible(user: User) -> list:
    """Conditions for the leads a person may see: their company's, and without leads.read.all only
    the ones given to them."""
    conds = [Lead.org_id == user.org_id]
    if not has_perm(user, "leads.read.all"):
        conds.append(Lead.owner_id == user.id)
    return conds


def scope(stmt: Select, user: User) -> Select:
    return stmt.where(*visible(user))


@dataclass
class LeadFilter:
    q: str | None = None
    stages: list[str] = field(default_factory=list)
    sources: list[str] = field(default_factory=list)
    intents: list[str] = field(default_factory=list)
    types: list[str] = field(default_factory=list)
    owner: str | None = None  # "me" | "none" | a user id
    has: list[str] = field(default_factory=list)  # email | phone | whatsapp | website
    product: str | None = None

    def apply(self, stmt: Select, user: User) -> Select:
        if self.q:
            q = self.q.strip().lower()
            like = f"%{q}%"
            conds = [
                Lead.institution_name.ilike(like), Lead.city.ilike(like), Lead.email.ilike(like),
                Lead.website.ilike(like), Lead.ref.ilike(like), Lead.top_contact_name.ilike(like),
            ]
            digits = re.sub(r"\D", "", q)
            if len(digits) >= 5:  # a phone number in any form: match on its last digits
                tail = f"%{digits[-10:]}%"
                conds += [Lead.phone.like(tail), Lead.whatsapp.like(tail)]
            stmt = stmt.where(or_(*conds))
        if self.stages:
            stmt = stmt.where(Lead.stage.in_(self.stages))
        if self.sources:
            stmt = stmt.where(Lead.source.in_(self.sources))
        if self.intents:
            stmt = stmt.where(Lead.intent_label.in_(self.intents))
        if self.types:
            stmt = stmt.where(Lead.institution_type.in_(self.types))
        if self.product:
            stmt = stmt.where(Lead.product == self.product)
        if self.owner == "me":
            stmt = stmt.where(Lead.owner_id == user.id)
        elif self.owner == "none":
            stmt = stmt.where(Lead.owner_id.is_(None))
        elif self.owner and self.owner.isdigit():
            stmt = stmt.where(Lead.owner_id == int(self.owner))
        for h in self.has:
            col = {"email": Lead.email, "phone": Lead.phone, "whatsapp": Lead.whatsapp, "website": Lead.website}.get(h)
            if col is not None:
                stmt = stmt.where(col.is_not(None), col != "")
        return stmt


SORTS = {
    "captured_at": Lead.captured_at,
    "updated_at": Lead.updated_at,
    "institution_name": Lead.institution_name,
    "intent_score": Lead.intent_score,
    "city": Lead.city,
    "stage": Lead.stage,
}


def order(stmt: Select, sort: str, direction: str) -> Select:
    col = SORTS.get(sort, Lead.captured_at)
    col = col.desc().nulls_last() if direction == "desc" else col.asc().nulls_last()
    return stmt.order_by(col, Lead.id.desc())
