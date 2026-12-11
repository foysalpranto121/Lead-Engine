"""Farhan, Insights Analyst (floor 9): once a week he reads the last seven days against the seven before and writes
a short report: the headline, what the numbers say, and a few things to try. Suggestions that would change a
setting become proposals: nothing changes until a person approves one. One AI call a week (the reading);
the numbers themselves cost nothing.

A dry run shows the numbers and the estimated cost; it calls no AI and saves nothing.
"""

import json
from datetime import timedelta

from pydantic import BaseModel, field_validator
from sqlalchemy import select

from app.agents.base import RunContext
from app.agents.arif import guide_language
from app.db.models import Lead, Proposal, Report
from app.services.profile import agent_name
from app.services import ai, analytics
from app.services.notify import notify_admins
from app.services.rules import Rules, load_catalog

EST_OUTPUT_TOKENS = 900

SYSTEM = """You are the insights analyst of {COMPANY}'s sales team. We sell {PRODUCT}: {ONE_LINER}
You read last week's numbers against the week before. Write in {LANG}. Use only the numbers given and never invent
any. Short and concrete: a busy owner reads this on a phone.
Return ONLY JSON:
{
 "headline": string,                                   // one sentence: the most important thing this week
 "findings": [string],                                 // 3-5 short findings, each with its numbers
 "suggestions": [{"title": string, "why": string}]     // 2-3 concrete things to try next week
}"""


class Suggestion(BaseModel):
    title: str
    why: str = ""


class ReportAnswer(BaseModel):
    headline: str
    findings: list[str]
    suggestions: list[Suggestion] = []

    @field_validator("findings", mode="before")
    @classmethod
    def _lines(cls, v):
        return [str(x).strip() for x in (v if isinstance(v, list) else [v]) if str(x).strip()][:6]


def compact(d: dict) -> dict:
    """What the AI needs from the numbers (no names of people)."""
    return {
        "funnel": d["funnel"], "path": d["pathway"], "sequence_steps": d["steps"], "templates": d["templates"][:5],
        "reply_kinds": d["categories"], "channels": d["channels"], "sources": d["sources"][:8],
        "top_cities": d["cities"][:8], "cost_usd": d["cost"],
        "agents": [{k: a[k] for k in ("agent", "runs", "errors", "items")} for a in d["agents"]],
    }


def rule_proposals(this: dict, rules: Rules, org=None) -> list[dict]:
    """Setting changes the numbers point to. Each one waits for a person."""
    out = []
    for s in this["steps"]:
        if s["step"] >= 1 and s["sent"] >= 10 and s["replied"] == 0:
            out.append({"kind": "setting", "title": f"Stop at follow-up {s['step'] - 1}",
                        "detail": f"Follow-up {s['step']} brought no reply from {s['sent']} emails. Fewer emails also "
                                  "keep the sender's reputation clean.",
                        "payload": {"key": "max_followups", "value": str(s["step"] - 1)}})
    f = this["funnel"]
    if f["captured"] >= 20 and f["qualified"] == 0:
        out.append({"kind": "note", "title": "No lead qualified this week",
                    "detail": f"{f['captured']} leads were found and none qualified: look at the sources ({agent_name(org, 'nadia')}'s "
                              "ideas) and the score limits on the Pipeline rules page.", "payload": {}})
    bad = [a for a in this["agents"] if a["errors"] >= 3]
    for a in bad:
        out.append({"kind": "note", "title": f"{agent_name(org, a['agent'])} failed {a['errors']} times",
                    "detail": "Open the agent's room in the Tower and read the last runs' log.", "payload": {}})
    return out


async def run(ctx: RunContext) -> None:
    db, rules = ctx.db, ctx.rules
    scope = [Lead.org_id == ctx.org_id]
    since, until = analytics.period(7)
    this = await analytics.deep(db, ctx.org_id, scope, since, until)
    last = await analytics.deep(db, ctx.org_id, scope, since - timedelta(days=7), since)
    data = {"this_week": compact(this), "last_week": compact(last)}
    route = ai.route(rules, "analyze")
    lang = guide_language(rules, ctx.org)
    proposals = rule_proposals(this, rules, ctx.org)
    ctx.plan(model=route.model, fallback=route.fallback, profile=route.profile, language=lang,
             funnel=this["funnel"], proposals=[{"name": p["title"]} for p in proposals])
    product = (await load_catalog(db, ctx.org_id)).listed[0]
    system = (SYSTEM.replace("{COMPANY}", rules.text("company_name", ctx.org.name)).replace("{PRODUCT}", product["name"])
              .replace("{ONE_LINER}", product.get("one_liner_en") or "").replace("{LANG}", "Bengali" if lang == "bn" else "English"))
    user = json.dumps(data, default=str)
    if ctx.dry:
        tin = ai.estimate_tokens(system + user)
        est = ai.estimate_cost(route.model, tin, EST_OUTPUT_TOKENS * (2 if lang == "bn" else 1))
        ctx.plan(estimate_usd=round(est, 4), tokens_in=tin)
        ctx.summary(f"Dry run: would write this week's report with {route.model} (estimated ${est:.4f}) and "
                    f"{len(proposals)} proposals.")
        return
    narrative, model, cost = {}, None, 0.0
    try:
        res = await ai.complete_json(db, ctx.client, org_id=ctx.org_id, rules=rules, task="analyze", system=system,
                                     user=user, schema=ReportAnswer, agent="farhan", run_id=ctx.run.id,
                                     temperature=0.3, max_tokens=1600)
        narrative, model, cost = res.data, res.model_used, res.cost
        ctx.add_cost(cost)
    except ai.AiError as exc:
        ctx.log(f"the written reading failed ({exc}); the report keeps the numbers", "warning")
        if exc.code in ("budget", "no_key"):
            ctx.run.error = str(exc)
    report = Report(org_id=ctx.org_id, period_start=since, period_end=until,
                    data=json.loads(json.dumps({"this_week": this, "last_week": last}, default=str)),
                    narrative=narrative, language=lang, model=model,
                    cost_usd=round(cost, 6))
    db.add(report)
    open_titles = set((await db.scalars(select(Proposal.title).where(
        Proposal.org_id == ctx.org_id, Proposal.status == "open"))).all())
    added = 0
    for p in proposals:
        if p["title"] in open_titles:
            continue
        db.add(Proposal(org_id=ctx.org_id, agent="farhan", kind=p["kind"], title=p["title"], detail=p["detail"],
                        payload=p["payload"]))
        added += 1
    for s in narrative.get("suggestions", []) if narrative else []:
        if s["title"] not in open_titles:
            db.add(Proposal(org_id=ctx.org_id, agent="farhan", kind="note", title=s["title"], detail=s.get("why")))
            added += 1
    await db.flush()
    await notify_admins(db, ctx.org_id, "report.ready", {"headline": (narrative or {}).get("headline", "")},
                        link="/insights")
    ctx.count(items_out=1)
    await ctx.commit()
    ctx.summary(f"Weekly report written ({this['funnel']['captured']} found, {this['funnel']['qualified']} qualified, "
                f"{this['funnel']['replied']} replied); {added} proposals. AI cost ${cost:.4f}.")
