"""Maya, Chief of Staff: the morning briefing, and a chat that answers with tools (OpenRouter tool calling).

Maya acts with the asking person's rights: she sees only their leads, starts only dry runs herself, and turns a
live run into a button the person must press. She never sends messages, spends money or changes settings on her
own: a new search becomes a proposal for a person to approve."""

import json
import httpx
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents import runner
from app.agents.registry import SPECS
from app.core.deps import has_perm
from app.db.models import (
    ChatMessage,
    Lead,
    LeadGuide,
    Message,
    Organization,
    Proposal,
    Reply,
    User,
)
from app.services import ai, analytics
from app.services.lead_query import visible
from app.services.leads import STAGES
from app.services.profile import agent_name, profile_of
from app.services.rules import Rules

MAX_STEPS = 5
HISTORY = 12

SYSTEM = """You are {MAYA}, chief of staff of {COMPANY}'s sales office in LEAD ENGINE. {ABOUT}Agents do the work: {TEAM}.
Answer in the language of the question (Bengali or English), short and plain. Use the tools for every fact and number;
never invent one. You cannot send messages to leads, spend money or change settings yourself: start a dry run, offer a
live run (the person confirms it), make a search proposal, or say which page to use (Approvals, Inbox, WhatsApp, Calls,
Sequences, Insights, Agent Tower)."""

TOOLS = [
    {"type": "function", "function": {
        "name": "pipeline_stats",
        "description": "Leads by stage, and what happened in the last N days: found, qualified, contacted, replied, "
                       "interested, meetings, won, and the cost.",
        "parameters": {"type": "object", "properties": {"days": {"type": "integer", "minimum": 1, "maximum": 90}}}}},
    {"type": "function", "function": {
        "name": "find_leads",
        "description": "Find leads by a word in the name or city, and/or by stage. Up to 20, best score first.",
        "parameters": {"type": "object", "properties": {
            "query": {"type": "string"}, "stage": {"type": "string", "enum": list(STAGES)},
            "limit": {"type": "integer", "minimum": 1, "maximum": 20}}}}},
    {"type": "function", "function": {
        "name": "lead_details",
        "description": "One lead: facts, score, the messages sent, the replies, and the playbook's angle.",
        "parameters": {"type": "object", "properties": {"lead_id": {"type": "integer"}}, "required": ["lead_id"]}}},
    {"type": "function", "function": {
        "name": "agents_status",
        "description": "Every agent: on/off, its last run and what waits in its queue.",
        "parameters": {"type": "object", "properties": {}}}},
    {"type": "function", "function": {
        "name": "start_agent",
        "description": "Start an agent. A dry run only looks and costs nothing: it starts at once. A live run is not "
                       "started: the person gets a button to confirm it.",
        "parameters": {"type": "object", "properties": {
            "code": {"type": "string", "enum": [c for c, s in SPECS.items() if s.implemented]},
            "mode": {"type": "string", "enum": ["dry_run", "live"]}}, "required": ["code", "mode"]}}},
    {"type": "function", "function": {
        "name": "suggest_search",
        "description": "Suggest a new Google Maps search such as 'coaching center in Sylhet'. It becomes a proposal "
                       "that a person approves on the Penthouse page.",
        "parameters": {"type": "object", "properties": {"query": {"type": "string"}}, "required": ["query"]}}},
]


# ---------- the tools ----------

def _brief(lead: Lead) -> dict:
    return {"id": lead.id, "name": lead.institution_name, "city": lead.city, "stage": lead.stage,
            "score": lead.intent_score, "label": lead.intent_label, "type": lead.institution_type}


async def run_tool(db: AsyncSession, user: User, org: Organization, rules: Rules, name: str, args: dict,
                   actions: list[dict]) -> dict:
    if name == "pipeline_stats":
        days = max(1, min(90, int(args.get("days") or 7)))
        since, until = analytics.period(days)
        d = await analytics.deep(db, org.id, visible(user), since, until)
        stages = dict((await db.execute(select(Lead.stage, func.count()).where(*visible(user))
                                        .group_by(Lead.stage))).all())
        return {"days": days, "stages_now": stages, "in_period": d["funnel"], "reply_kinds": d["categories"],
                "cost_usd": d["cost"]}
    if name == "find_leads":
        stmt = select(Lead).where(*visible(user))
        if args.get("query"):
            like = f"%{str(args['query']).strip().lower()}%"
            stmt = stmt.where(or_(func.lower(Lead.institution_name).like(like), func.lower(Lead.city).like(like)))
        if args.get("stage") in STAGES:
            stmt = stmt.where(Lead.stage == args["stage"])
        limit = max(1, min(20, int(args.get("limit") or 10)))
        rows = await db.scalars(stmt.order_by(Lead.intent_score.desc().nulls_last(), Lead.id).limit(limit))
        return {"leads": [_brief(lead) for lead in rows]}
    if name == "lead_details":
        lead = await db.scalar(select(Lead).where(Lead.id == int(args.get("lead_id") or 0), *visible(user)))
        if lead is None:
            return {"error": "no such lead (or not yours)"}
        sent = await db.scalars(select(Message).where(Message.lead_id == lead.id, Message.status == "sent")
                                .order_by(Message.sent_at.desc()).limit(3))
        replies = await db.scalars(select(Reply).where(Reply.lead_id == lead.id).order_by(Reply.received_at.desc())
                                   .limit(3))
        guide = await db.scalar(select(LeadGuide).where(LeadGuide.lead_id == lead.id))
        return {**_brief(lead), "contact": lead.top_contact_name, "role": lead.top_contact_role,
                "why": lead.ai_reason, "situation": lead.pain_summary, "calls": lead.call_count or 0,
                "last_call": lead.last_call_outcome,
                "sent": [{"channel": m.channel, "kind": m.kind, "subject": m.subject, "at": m.sent_at} for m in sent],
                "replies": [{"kind": r.category, "summary": r.summary or r.text[:200], "at": r.received_at}
                            for r in replies],
                "playbook_angle": (guide.content or {}).get("angle") if guide else None}
    if name == "agents_status":
        rows = await runner.ensure_agents(db, org.id)
        return {"halted": org.agents_halted, "agents": [
            {"code": c, "ready": s.implemented, "mode": rows[c].mode if c in rows else "off",
             "last_run": rows[c].last_run_at if c in rows else None,
             "last": (rows[c].last_summary or "")[:200] if c in rows else ""} for c, s in SPECS.items()]}
    if name == "start_agent":
        code, mode = str(args.get("code") or ""), str(args.get("mode") or "dry_run")
        spec = SPECS.get(code)
        if spec is None or not spec.implemented:
            return {"error": "no such agent"}
        if not has_perm(user, "agents.control"):
            return {"error": "this person may not start agents"}
        if runner.is_running(org.id, code):
            return {"error": "already running"}
        if mode == "live":
            if org.agents_halted:
                return {"error": "the kill switch is on"}
            actions.append({"type": "run_live", "agent": code})
            return {"needs_confirmation": True, "note": "the person got a button to start the live run"}
        runner.start_in_background(org.id, code, trigger="manual", mode="dry_run", user_id=user.id)
        actions.append({"type": "dry_run_started", "agent": code})
        return {"started": True, "note": "the dry run result shows in the agent's room in the Agent Tower"}
    if name == "suggest_search":
        query = str(args.get("query") or "").strip()[:120]
        if not query:
            return {"error": "no query"}
        if not has_perm(user, "agents.configure"):
            return {"error": "this person may not change searches"}
        p = Proposal(org_id=org.id, agent="maya", kind="source_add", title=f"Search Google Maps: {query}",
                     detail=f"Asked by {user.full_name} in a chat with {agent_name(org, 'maya')}.",
                     payload={"type": "maps_query", "value": query})
        db.add(p)
        await db.flush()
        actions.append({"type": "proposal", "id": p.id})
        return {"proposal_id": p.id, "note": "it waits on the Penthouse page for approval"}
    return {"error": f"unknown tool {name}"}


async def chat(db: AsyncSession, client: httpx.AsyncClient, *, user: User, org: Organization, rules: Rules,
               text: str) -> ChatMessage:
    """One question to Maya: she may use up to five tool steps, then answers. Both lines are kept."""
    rows = list(await db.scalars(select(ChatMessage).where(ChatMessage.user_id == user.id)
                                 .order_by(ChatMessage.id.desc()).limit(HISTORY)))
    history = [{"role": m.role, "content": m.content} for m in reversed(rows) if m.content]
    prof = profile_of(org, rules)
    jobs = [("rafi", "finds leads"), ("tanvir", "reads websites"), ("mithila", "scores"), ("sadia", "writes messages"),
            ("arif", "writes playbooks"), ("imran", "sends approved emails"), ("rakib", "makes the call list"),
            ("nusrat", "reads replies"), ("nadia", "suggests searches"), ("farhan", "writes the weekly report"),
            ("sentinel", "watches health and costs")]
    team = ", ".join(f"{agent_name(org, code)} {job}" for code, job in jobs)
    about = f"The company: {prof.description} " if prof.description else ""
    system = (SYSTEM.replace("{COMPANY}", prof.company).replace("{MAYA}", agent_name(org, "maya"))
              .replace("{ABOUT}", about).replace("{TEAM}", team))
    messages: list[dict] = [{"role": "system", "content": system}, *history, {"role": "user", "content": text}]
    actions: list[dict] = []
    used: list[str] = []
    cost = 0.0
    answer = ""
    for _step in range(MAX_STEPS):
        turn = await ai.chat_tools(db, client, org_id=org.id, rules=rules, task="chief", messages=messages,
                                   tools=TOOLS, agent="maya")
        cost += turn.cost
        if not turn.tool_calls:
            answer = turn.content
            break
        messages.append({"role": "assistant", "content": turn.content or None, "tool_calls": [
            {"id": c["id"], "type": "function", "function": {"name": c["name"], "arguments": json.dumps(c["arguments"])}}
            for c in turn.tool_calls]})
        for c in turn.tool_calls:
            result = await run_tool(db, user, org, rules, c["name"], c["arguments"], actions)
            used.append(c["name"])
            messages.append({"role": "tool", "tool_call_id": c["id"], "content": json.dumps(result, default=str)[:6000]})
    else:
        answer = turn.content or "…"
    # Both lines are kept only when Maya could answer: a failed try leaves no half conversation.
    db.add(ChatMessage(org_id=org.id, user_id=user.id, role="user", content=text))
    await db.flush()
    reply = ChatMessage(org_id=org.id, user_id=user.id, role="assistant", content=answer.strip() or "…",
                        data={"tools": used, "actions": actions, "cost": round(cost, 6)})
    db.add(reply)
    await db.flush()
    return reply
