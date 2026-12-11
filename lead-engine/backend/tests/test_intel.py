"""Phase 5: Insights numbers, Nadia's search ideas and their approval, Farhan's weekly report, Maya's briefing and
tool-using chat (live runs only offered, never started), and the Model Lab (nothing but AI calls)."""

import json
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from sqlalchemy import select

from app.agents import maya as maya_agent
from app.agents import runner
from app.core.timeutil import utcnow
from app.db.models import (
    AgentRun,
    AiCall,
    ChatMessage,
    Lead,
    LeadGuide,
    Message,
    Notification,
    Proposal,
    Reply,
    Report,
    Setting,
    Source,
)
from app.db.session import sessionmaker
from app.services import outreach
from tests.test_outreach import add_lead, get, one, setup

API = "/api/v1"


class Brain:
    """OpenRouter, faked: answers are queued; a dict with "tool_calls" is a tool step."""

    def __init__(self):
        self.answers: list = []
        self.requests: list[dict] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        if request.url.host == "openrouter.ai" and request.url.path.endswith("/chat/completions"):
            body = json.loads(request.content)
            self.requests.append(body)
            a = self.answers.pop(0)
            if isinstance(a, dict) and "tool_calls" in a:
                msg = {"content": a.get("content", ""), "tool_calls": [
                    {"id": f"c{i}", "type": "function",
                     "function": {"name": name, "arguments": json.dumps(args)}} for i, (name, args) in enumerate(a["tool_calls"])]}
            else:
                msg = {"content": a if isinstance(a, str) else json.dumps(a)}
            return httpx.Response(200, json={"model": body["model"], "choices": [{"message": msg}],
                                             "usage": {"prompt_tokens": 900, "completion_tokens": 150, "cost": 0.002}})
        if request.url.host == "openrouter.ai" and request.url.path.endswith("/models"):
            return httpx.Response(200, json={"data": []})
        return httpx.Response(404)


@pytest.fixture
def brain(monkeypatch):
    b = Brain()
    monkeypatch.setattr(runner, "TRANSPORT", httpx.MockTransport(b))
    monkeypatch.setattr(outreach, "in_send_window", lambda rules, now=None, country=None: True)
    return b


async def test_insights_numbers(client, brain):
    org, h = await setup(client)
    a = await add_lead(org, "I1", stage="replied", qualified_at=utcnow() - timedelta(days=2), source="google_maps")
    b = await add_lead(org, "I2", stage="contacted", qualified_at=utcnow() - timedelta(days=3), source="bdjobs",
                       city="Sylhet")
    now = utcnow()
    async with sessionmaker()() as db:
        for lead_id in (a, b):
            db.add(Message(org_id=org, lead_id=lead_id, channel="email", kind="first", status="sent",
                           template_ref="email_en_1", body="x", sent_at=now - timedelta(days=2)))
        db.add(Reply(org_id=org, lead_id=a, channel="email", text="yes", category="Interested",
                     received_at=now - timedelta(hours=20)))
        await db.commit()
    r = await client.get(f"{API}/insights/deep?days=7", headers=h)
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["funnel"]["qualified"] == 2 and d["funnel"]["contacted"] == 2 and d["funnel"]["interested"] == 1
    assert d["steps"][0] == {"step": 0, "sent": 2, "replied": 1}
    assert d["templates"][0]["template"] == "email_en_1"
    assert sum(sum(row) for row in d["heatmap"]) == 1
    assert {s["source"] for s in d["sources"]} == {"google_maps", "bdjobs"}
    b_ = (await client.get(f"{API}/briefing", headers=h)).json()
    assert b_["replies"] == 1 and b_["qualified"] == 0


async def test_nadia_ideas_need_a_person(client, brain):
    org, h = await setup(client)
    async with sessionmaker()() as db:
        db.add(Source(org_id=org, type="maps_query", value="school in Dhaka"))
        db.add(Source(org_id=org, type="maps_query", value="school Sylhet"))
        await db.commit()
    run = await get(AgentRun, await runner.run_agent(org, "nadia", trigger="manual", mode="dry_run"))
    assert run.status == "ok" and run.plan["ideas"] and await one(select(Proposal)) == []
    names = [i["name"] for i in run.plan["ideas"]]
    assert "school in Dhaka" not in names and "school in Sylhet" not in names and names[0] == "school in Chattogram"
    await runner.run_agent(org, "nadia", trigger="manual", mode="live")
    props = await one(select(Proposal).order_by(Proposal.id))
    assert len(props) == 5 and all(p.status == "open" for p in props)
    assert len(await one(select(Source))) == 2  # nothing added yet

    r = await client.post(f"{API}/proposals/{props[0].id}/approve", headers=h)
    assert r.status_code == 200, r.text
    assert any(s.value == "school in Chattogram" and s.active for s in await one(select(Source)))
    assert (await client.post(f"{API}/proposals/{props[1].id}/dismiss", headers=h)).status_code == 200
    assert (await client.post(f"{API}/proposals/{props[1].id}/approve", headers=h)).status_code == 409
    await runner.run_agent(org, "nadia", trigger="manual", mode="live")  # tops up to 5 open, never repeats
    values = [p.payload["value"] for p in await one(select(Proposal))]
    assert len(values) == len(set(values)) and len([p for p in await one(select(Proposal)) if p.status == "open"]) == 5


async def test_farhan_weekly_report(client, brain):
    org, h = await setup(client)
    now = utcnow()
    async with sessionmaker()() as db:  # follow-up 2 went to 10 leads and drew no reply
        for i in range(10):
            lead = Lead(org_id=org, ref=f"F{i}", institution_name=f"School {i}", stage="contacted", dedupe_key=f"f{i}")
            db.add(lead)
            await db.flush()
            db.add(Message(org_id=org, lead_id=lead.id, channel="email", kind="followup", step=2, status="sent",
                           body="x", sent_at=now - timedelta(days=1)))
        await db.commit()
    run = await get(AgentRun, await runner.run_agent(org, "farhan", trigger="manual", mode="dry_run"))
    assert run.status == "ok" and run.plan["estimate_usd"] > 0 and not brain.requests
    brain.answers = [{"headline": "Follow-up 2 did not work", "findings": ["10 sent, 0 replies"],
                      "suggestions": [{"title": "Try a shorter follow-up", "why": "no replies"}]}]
    await runner.run_agent(org, "farhan", trigger="manual", mode="live")
    rep = (await one(select(Report)))[0]
    assert rep.narrative["headline"] == "Follow-up 2 did not work" and rep.data["this_week"]["steps"]
    props = {p.title: p for p in await one(select(Proposal))}
    assert "Stop at follow-up 1" in props and "Try a shorter follow-up" in props
    r = await client.post(f"{API}/proposals/{props['Stop at follow-up 1'].id}/approve", headers=h)
    assert r.status_code == 200 and r.json()["result"].endswith("→ 1")
    setting = (await one(select(Setting).where(Setting.key == "max_followups")))[0]
    assert setting.value == "1"
    assert await one(select(Notification).where(Notification.kind == "report.ready"))
    r = await client.get(f"{API}/reports", headers=h)
    assert r.status_code == 200 and r.json()[0]["narrative"]["headline"]


async def test_maya_chat_uses_tools_but_never_runs_live(client, brain, monkeypatch):
    org, h = await setup(client)
    await add_lead(org, "M1", institution_name="Moon School")
    started = []
    monkeypatch.setattr(runner, "start_in_background", lambda *a, **k: started.append((a, k)))
    brain.answers = [
        {"tool_calls": [("find_leads", {"query": "moon"}), ("start_agent", {"code": "imran", "mode": "live"}),
                        ("start_agent", {"code": "tanvir", "mode": "dry_run"})]},
        "Moon School is qualified. I started Tanvir's dry run; press the button to run Imran live.",
    ]
    r = await client.post(f"{API}/maya/chat", headers=h, json={"text": "Moon school-er ki obostha?"})
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["content"].startswith("Moon School") and out["data"]["tools"] == ["find_leads", "start_agent", "start_agent"]
    assert {"type": "run_live", "agent": "imran"} in out["data"]["actions"]
    assert len(started) == 1 and started[0][1]["mode"] == "dry_run"  # the live run was only offered
    tool_result = json.loads(brain.requests[1]["messages"][-3]["content"])
    assert tool_result["leads"][0]["name"] == "Moon School"
    msgs = (await client.get(f"{API}/maya/messages", headers=h)).json()
    assert [m["role"] for m in msgs] == ["user", "assistant"]
    assert (await client.delete(f"{API}/maya/messages", headers=h)).status_code == 204
    assert await one(select(ChatMessage)) == []


async def test_maya_morning_briefing(client, brain, monkeypatch):
    org, _ = await setup(client)
    await add_lead(org, "B1", captured_at=utcnow() - timedelta(hours=2))
    monkeypatch.setattr(maya_agent, "utcnow", lambda: datetime(2026, 12, 5, 3, 0, tzinfo=UTC))  # 9:00 in Dhaka
    run = await get(AgentRun, await runner.run_agent(org, "maya", trigger="manual", mode="live"))
    assert run.status == "ok" and "briefing sent to 3" in run.summary
    assert len(await one(select(Notification).where(Notification.kind == "briefing"))) == 3


async def test_model_lab_changes_nothing(client, brain):
    org, h = await setup(client)
    lead_id = await add_lead(org)
    good = {"subject": "s", "personal_line": "Results go out as PDF notices.", "whatsapp_text": "Hello from Eduvas",
            "call_line": "রেজাল্ট কার্ড?"}
    brain.answers = [good, good]
    body = {"task": "write", "lead_id": lead_id, "models": ["anthropic/claude-haiku-5.5", "google/gemini-3.1-flash-lite"]}
    est = await client.post(f"{API}/lab/estimate", headers=h, json=body)
    assert est.status_code == 200 and est.json()["estimate_usd"] > 0 and not brain.requests
    r = await client.post(f"{API}/lab/run", headers=h, json=body)
    assert r.status_code == 200, r.text
    res = r.json()["results"]
    assert [x["model"] for x in res] == body["models"] and all(x["ok"] for x in res)
    assert [b["model"] for b in brain.requests] == body["models"] and all("models" not in b for b in brain.requests)
    assert await one(select(Message)) == [] and await one(select(LeadGuide)) == []
    assert {c.agent for c in await one(select(AiCall))} == {"lab"}
    hu = await client.post(f"{API}/auth/login", json={"email": "sup@x.com", "password": "Passw0rd-123"})
    sup = {"Authorization": f"Bearer {hu.json()['access_token']}"}
    assert (await client.post(f"{API}/lab/run", headers=sup, json=body)).status_code == 403
