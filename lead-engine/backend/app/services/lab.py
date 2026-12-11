"""Model Lab: the same real job (score a lead, write its message, read a reply, write a playbook) on two or three
models side by side: the answer, the cost and the time. It changes nothing: no lead, draft or reply is touched;
only the AI calls are logged (agent "lab")."""

import time

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents import arif, nusrat
from app.agents.mithila import lead_dict, site_dict
from app.agents.qualify_logic import ScoreAnswer, lead_text, website_url_of
from app.agents.qualify_logic import system_prompt as score_prompt
from app.agents.write_logic import WriteAnswer, context_block
from app.agents.write_logic import system_prompt as write_prompt
from app.db.models import Lead, LeadResearch, Organization
from app.services import ai, outreach
from app.services.profile import profile_of
from app.services.rules import Rules, load_catalog

TASKS = ("score", "write", "classify_reply", "guide")
SAMPLE_REPLY = "Thank you. We are interested, but how much does it cost, and does it work in Bengali?"


async def prompt_for(db: AsyncSession, org: Organization, rules: Rules, task: str, lead: Lead | None,
                     text: str | None) -> tuple[str, str, type]:
    catalog = await load_catalog(db, org.id)
    prof = profile_of(org, rules)
    product = catalog.by_id(lead.product if lead else None)
    if task == "classify_reply":
        last = (lead.message_text if lead else "") or ""
        reply = (text or SAMPLE_REPLY).strip()[:4000]
        return (nusrat.system_prompt(rules, org, product),
                f"--- OUR LAST MESSAGE ---\n{last[:1500]}\n\n--- THEIR REPLY (email) ---\n{reply}", nusrat.ReplyAnswer)
    if lead is None:
        raise ValueError("this job needs a lead")
    if task == "score":
        research = await db.scalar(select(LeadResearch).where(LeadResearch.lead_id == lead.id))
        url, _fb = website_url_of(lead_dict(lead))
        return (score_prompt(prof, catalog),
                lead_text(lead_dict(lead), url or (research.website if research else "") or "", site_dict(research)),
                ScoreAnswer)
    if task == "write":
        sender = await outreach.sender_of(db, org.id, rules)
        lang = outreach.lead_language(lead.country, rules)
        return (write_prompt(product, lead, lang, sender.name, outreach.demo_link(rules, product), prof),
                context_block(lead, prof), WriteAnswer)
    if task == "guide":
        return (arif.system_prompt(rules, org, product, arif.guide_language(rules, org)),
                await arif.lead_facts(db, lead, prof), arif.GuideAnswer)
    raise ValueError(f"unknown job {task}")


async def run(db: AsyncSession, client: httpx.AsyncClient, *, org: Organization, rules: Rules, task: str,
              models: list[str], lead: Lead | None, text: str | None) -> list[dict]:
    system, user, schema = await prompt_for(db, org, rules, task, lead, text)
    temperature = {"write": 0.6, "classify_reply": 0.3, "guide": 0.4}.get(task, 0.2)
    out = []
    for model in models:
        started = time.monotonic()
        try:
            res = await ai.complete_json(db, client, org_id=org.id, rules=rules, task=task, system=system, user=user,
                                         schema=schema, agent="lab", lead_id=lead.id if lead else None,
                                         temperature=temperature, max_tokens=1600, model=model)
            out.append({"model": model, "ok": True, "data": res.data, "model_used": res.model_used,
                        "cost": round(res.cost, 6), "tokens_in": res.tokens_in, "tokens_out": res.tokens_out,
                        "attempts": res.attempts, "ms": int((time.monotonic() - started) * 1000)})
        except ai.AiError as exc:
            out.append({"model": model, "ok": False, "error": f"{exc.code}: {exc}"[:300],
                        "ms": int((time.monotonic() - started) * 1000)})
            if exc.code in ("budget", "no_key"):
                break
    return out


def estimate(system: str, user: str, models: list[str], prices: dict | None = None) -> float:
    tin = ai.estimate_tokens(system + user)
    return round(sum(ai.estimate_cost(m, tin, 700, prices) for m in models), 5)
