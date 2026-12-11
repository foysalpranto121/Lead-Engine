"""Laila, Compliance Officer (floor 7A): checks every email to a lead outside Bangladesh against that country's
email law before it can go, and writes what she found on the message (Approvals shows it).

Rules, by region (services/countries.region):
- EU, EEA, UK, Switzerland (GDPR, PECR): work addresses only; a personal mailbox (gmail, yahoo ...) needs prior
  consent, so it is held. The sender and an easy opt-out must be in the email.
- USA (CAN-SPAM): the sender's postal address in every email, an opt-out, and no "Re:"/"Fwd:" on a first email.
- Canada (CASL): only to an address the business published itself, about its work; personal mailboxes are held.
- Australia and New Zealand (Spam Act): the same idea as Canada, plus the sender and an unsubscribe.
- Elsewhere: the sender and an opt-out.
A held email stays in Approvals; Imran sends it only if a person ticks "checked, send anyway". She is free: no AI.
"""

from __future__ import annotations

import hashlib

from sqlalchemy import select

from app.agents.base import RunContext
from app.core.timeutil import utcnow
from app.db.models import Lead, Message, Organization
from app.services import countries
from app.services.outreach import public_base

FREE_MAIL = {
    "gmail.com", "googlemail.com", "yahoo.com", "yahoo.co.uk", "ymail.com", "hotmail.com", "hotmail.co.uk",
    "outlook.com", "live.com", "msn.com", "icloud.com", "me.com", "aol.com", "proton.me", "protonmail.com",
    "gmx.com", "gmx.de", "web.de", "yandex.com", "mail.ru", "zoho.com",
}
LAWS = {"eu": "GDPR / PECR", "us": "CAN-SPAM", "ca": "CASL", "au": "Spam Act", "other": "general good practice"}


def _hash(m: Message) -> str:
    return hashlib.sha1(f"{m.subject or ''}\n{m.body or ''}\n{m.to_addr or ''}".encode()).hexdigest()[:16]


def check(msg: Message, lead: Lead, org: Organization | None, *, has_unsubscribe_link: bool) -> dict:
    """What the law of the lead's country asks of this email: {region, law, issues, block}."""
    reg = countries.region(lead.country)
    if reg == "bd":
        return {"region": "bd", "law": "", "issues": [], "block": False}
    issues: list[str] = []
    block = False
    domain = (msg.to_addr or "").rsplit("@", 1)[-1].lower()
    personal = domain in FREE_MAIL
    if not (org and (org.address or "").strip()):
        issues.append("The company's postal address is not set (Settings > Company): the email must name the "
                      "sender and where it is.")
        block = reg in ("us", "eu", "ca", "au")
    if reg == "eu" and personal:
        issues.append("A personal mailbox in Europe or the UK: GDPR and PECR need the person's consent first. "
                      "Write to a work address instead.")
        block = True
    if reg == "ca":
        if personal:
            issues.append("A personal mailbox in Canada: CASL needs consent first.")
            block = True
        else:
            issues.append("Canada (CASL): send only if the business published this address itself and the message "
                          "is about its work.")
    if reg == "au" and personal:
        issues.append("A personal mailbox in Australia or New Zealand: the Spam Act needs consent first.")
        block = True
    if reg == "us" and msg.kind == "first" and (msg.subject or "").strip().lower().startswith(("re:", "fwd:", "fw:")):
        issues.append("The subject starts with Re:/Fwd: on a first email: CAN-SPAM forbids misleading subjects.")
        block = True
    if not has_unsubscribe_link:
        issues.append("No unsubscribe link yet (the app has no public address): only \"reply unsubscribe\" works. "
                      "Accepted, but a link is better.")
    return {"region": reg, "law": LAWS.get(reg, ""), "issues": issues, "block": block}


def queue_stmt(org_id: int):
    return (select(Message, Lead).join(Lead, Lead.id == Message.lead_id)
            .where(Message.org_id == org_id, Message.channel == "email", Message.status.in_(("draft", "approved"))))


async def pending(db, org_id: int) -> list[tuple[Message, Lead]]:
    rows = (await db.execute(queue_stmt(org_id))).all()
    return [(m, lead) for m, lead in rows
            if countries.region(lead.country) != "bd" and ((m.meta or {}).get("compliance") or {}).get("hash") != _hash(m)]


async def queue_size(db, org_id: int) -> int:
    return len(await pending(db, org_id))


async def run(ctx: RunContext) -> None:
    todo = await pending(ctx.db, ctx.org_id)
    ctx.count(items_in=len(todo))
    ctx.plan(emails=[{"id": lead.id, "name": lead.institution_name, "country": lead.country, "message": m.id}
                     for m, lead in todo[:100]])
    if not todo:
        ctx.summary("Nothing to check: every email to a lead abroad has been checked.")
        return
    org = await ctx.db.get(Organization, ctx.org_id)
    link = bool(public_base())
    if ctx.dry:
        held = sum(check(m, lead, org, has_unsubscribe_link=link)["block"] for m, lead in todo)
        ctx.summary(f"Dry run: would check {len(todo)} emails to leads abroad; {held} would be held. Free.")
        return
    held = 0
    for m, lead in todo:
        result = check(m, lead, org, has_unsubscribe_link=link)
        result.update(hash=_hash(m), checked_at=utcnow().isoformat())
        m.meta = {**(m.meta or {}), "compliance": result}
        held += result["block"]
        ctx.count(items_out=1)
        ctx.log(f"{lead.institution_name} ({lead.country}, {result['law']}): "
                + ("held: " if result["block"] else "ok") + ("; ".join(result["issues"]) if result["block"] else ""))
    await ctx.commit()
    ctx.summary(f"Checked {len(todo)} emails to leads abroad; {held} held until a person looks." if held
                else f"Checked {len(todo)} emails to leads abroad; all may go.")
