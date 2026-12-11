"""Rumi, Quality Reviewer (floor 6B): reads every email draft before a person does, and scores it 0-100.

The question is the reader's: is every claim backed by what we know about them (no invented facts), does it say
one concrete thing about them, is there one clear ask, is it short, plain and polite, is the language right? He
returns the score, the claims nothing backs, and up to four fixes. A draft under review_min (default 70), or with
an unsupported claim, goes back to Sadia once with his notes (review_autofix, default yes; review_rewrites, default 1).
Approvals shows his score and notes next to the draft. One small AI call per draft.
"""

from __future__ import annotations

import hashlib

from pydantic import BaseModel, ConfigDict, field_validator
from sqlalchemy import select

from app.agents import sadia
from app.agents.base import RunContext
from app.agents.write_logic import context_block
from app.core.timeutil import utcnow
from app.db.models import Lead, Message
from app.services import ai, knowledge, outreach
from app.services.profile import agent_name, profile_of
from app.services.rules import load_catalog

EST_OUT = 350
VERSION = 2  # a better rubric reads every waiting draft again
SYSTEM = """You check a sales email draft for {COMPANY} before a person sees it. Be strict and fair.
The ONLY facts the email may state about the reader are in "FACTS ABOUT THE LEAD"; facts about us may come from
"ABOUT US". Lines in "OUR STANDARD LINES" were written and approved by the company: never flag them, or what they
say. A specific fact about the reader found in none of these is an unsupported claim. Not claims: a general line
about the time of year (a new session, admissions season), a plain consequence of a listed fact, a polite question.
Score 0-100:
- 30: every claim is backed, and the email names one concrete, checkable thing about the reader
- 20: one clear, easy ask (a short call or demo)
- 20: short and plain: no jargon, no long sentences, nothing a busy person would skip
- 15: polite and calm: no hype, no flattery, no pressure
- 15: correct language and grammar for {LANG}, names spelled as given
{GUIDE}Return ONLY JSON:
{{"score": number, "grounded": true|false, "unsupported": [string], "issues": [string], "strengths": [string],
  "summary": string}}
"issues": at most 4 short, concrete fixes the writer can act on. "summary": one sentence.
Keep it short: every string under 25 words, quote at most 8 words of the draft."""


class ReviewAnswer(BaseModel):
    model_config = ConfigDict(extra="ignore")
    score: float
    grounded: bool = True
    unsupported: list[str] = []
    issues: list[str] = []
    strengths: list[str] = []
    summary: str = ""

    @field_validator("unsupported", "issues", "strengths", mode="before")
    @classmethod
    def _list(cls, v):
        return [str(x).strip() for x in v if str(x or "").strip()][:4] if isinstance(v, list) else []

    @field_validator("score", mode="before")
    @classmethod
    def _score(cls, v):
        return max(0.0, min(100.0, float(v)))


def text_hash(m: Message) -> str:
    return hashlib.sha1(f"{m.subject or ''}\n{m.body or ''}".encode()).hexdigest()[:16]


async def pending(db, org_id: int, limit: int = 500) -> list[tuple[Message, Lead]]:
    rows = (await db.execute(select(Message, Lead).join(Lead, Lead.id == Message.lead_id).where(
        Message.org_id == org_id, Message.channel == "email", Message.status == "draft")
        .order_by(Message.created_at))).all()
    out = [(m, lead) for m, lead in rows
           if (r := (m.meta or {}).get("review") or {}).get("hash") != text_hash(m) or r.get("v") != VERSION]
    return out[:limit]


async def queue_size(db, org_id: int) -> int:
    return len(await pending(db, org_id))


async def review(ctx: RunContext, m: Message, lead: Lead, about_us: str, guide: str, standard: list[str] = ()) -> dict:
    prof = profile_of(ctx.org, ctx.rules)
    system = (SYSTEM.replace("{COMPANY}", prof.company).replace("{LANG}", "Bengali" if m.language == "bn" else "English")
              .replace("{GUIDE}", f"The company's style guide (judge against it too):\n{guide}\n" if guide else ""))
    lines = "\n".join(f"- {x}" for x in standard if x) or "(none)"
    user = (f"--- FACTS ABOUT THE LEAD ---\n{context_block(lead, prof)}\n\n--- ABOUT US ---\n{about_us}\n\n"
            f"--- OUR STANDARD LINES ---\n{lines}\n\n--- DRAFT ---\nSubject: {m.subject or ''}\n\n{m.body}")
    res = await ai.complete_json(ctx.db, ctx.client, org_id=ctx.org_id, rules=ctx.rules, task="review", system=system,
                                 user=user, schema=ReviewAnswer, agent="rumi", run_id=ctx.run.id, lead_id=lead.id,
                                 temperature=0.1, max_tokens=1400)
    ctx.add_cost(res.cost)
    out = {**res.data, "score": round(float(res.data["score"])), "hash": text_hash(m), "v": VERSION, "model": res.model_used,
           "at": utcnow().isoformat()}
    m.meta = {**(m.meta or {}), "review": out}
    return out


async def run(ctx: RunContext) -> None:
    rules = ctx.rules
    batch = int(ctx.cfg("batch_size", rules.int("review_per_run", 10)))
    todo = await pending(ctx.db, ctx.org_id, batch)
    ctx.count(items_in=len(todo))
    route = ai.route(rules, "review")
    ctx.plan(model=route.model, drafts=[{"id": lead.id, "name": lead.institution_name, "message": m.id} for m, lead in todo])
    if not todo:
        ctx.summary("Nothing to review: every draft has been read.")
        return
    if ctx.dry:
        est = ai.estimate_cost(route.model, 2200 * len(todo), EST_OUT * len(todo))
        ctx.summary(f"Dry run: would review {len(todo)} drafts with {route.model}; estimated AI cost ${est:.4f}.")
        return
    prof = profile_of(ctx.org, rules)
    catalog = await load_catalog(ctx.db, ctx.org_id)
    guide = knowledge.guide_brief(await knowledge.style_guide(ctx.db, ctx.org_id), 1000)
    minimum = rules.num("review_min", 70)
    rounds = rules.int("review_rewrites", 1)
    done = sent_back = 0
    for m, lead in todo:
        product = catalog.by_id(lead.product)
        about_us = " ".join(x for x in (prof.description, product.get("pitch_en"), product.get("one_liner_en"),
                                         product.get("proof")) if x)[:1500]
        try:
            # the company's own fixed lines (template pitch, timing line, demo ask) are not the writer's claims
            lang = m.language or "en"
            standard = [product.get("pitch_bn" if lang == "bn" else "pitch_en"), outreach.season_line(rules, lang, prof=prof),
                        outreach.demo_ask(rules, product, lang), product.get("one_liner_bn" if lang == "bn" else "one_liner_en")]
            r = await review(ctx, m, lead, about_us, guide, standard)
        except ai.AiError as exc:
            ctx.log(f"{lead.institution_name}: review failed ({exc})", "error")
            await ctx.commit()
            if exc.code in ("budget", "no_key"):
                ctx.run.error = str(exc)
                break
            continue
        done += 1
        ctx.count(items_out=1)
        weak = r["score"] < minimum or not r.get("grounded", True)
        ctx.log(f"{lead.institution_name}: {r['score']}/100" + (" (unsupported claims)" if not r.get("grounded", True) else ""))
        round_no = int((m.meta or {}).get("review_round") or 0)
        if weak and rules.on("review_autofix") and round_no < rounds and m.kind == "first" and m.agent == "sadia":
            notes = "; ".join([*(f"Remove or back up: {c}" for c in r.get("unsupported") or []), *(r.get("issues") or [])])
            try:
                written = await sadia.rewrite(ctx.db, ctx.client, org_id=ctx.org_id, rules=rules, lead=lead,
                                              feedback=f"Quality review ({r['score']}/100): {notes}", user=None)
            except ai.AiError as exc:
                ctx.log(f"{lead.institution_name}: rewrite failed ({exc})", "warning")
            else:
                for d in written.drafts:
                    d.meta = {**(d.meta or {}), "review_round": round_no + 1, "previous_review": r["score"]}
                sent_back += 1
                ctx.log(f"{lead.institution_name}: sent back to {agent_name(ctx.org, 'sadia')} with the notes")
        await ctx.commit()
    ctx.summary(f"Reviewed {done} drafts" + (f"; {sent_back} sent back for a rewrite" if sent_back else "")
                + f". AI cost ${ctx.run.cost_usd:.4f}.")
