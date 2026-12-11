"""Agents at work, with every outside service faked: dry runs change nothing and spend nothing, live runs do
the work, the kill switch stops them, the website form adds leads, and the Models page sets the router."""

import json
from datetime import timedelta

import httpx
import pytest
from sqlalchemy import func, select

from app.agents import runner
from app.agents.registry import SPECS
from app.core.security import encrypt_secret
from app.core.timeutil import utcnow
from app.db.models import (
    AiCall,
    Alert,
    Contact,
    DmRole,
    Integration,
    Lead,
    LeadEvent,
    LeadResearch,
    Notification,
    Source,
)
from app.db.session import sessionmaker
from app.services import crawler
from tests.conftest import login, make_org, make_user

API = "/api/v1"
FORM_TOKEN = "form-token-0123456789-abcdefghij"


class FakeWorld:
    """Answers for every outside service an agent may call; remembers what was called."""

    def __init__(self):
        self.calls: list[str] = []
        self.ai_answers: list[str] = []
        self.apify_used = 1.0

    def __call__(self, request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        self.calls.append(f"{request.method} {request.url.host}{request.url.path}")
        host, path = request.url.host, request.url.path
        if host == "openrouter.ai" and path.endswith("/models"):
            return httpx.Response(200, json={"data": [
                {"id": "anthropic/claude-haiku-5.5", "pricing": {"prompt": "0.0000001", "completion": "0.0000005"}},
                {"id": "google/gemini-3.1-flash-lite", "pricing": {"prompt": "0.00000025", "completion": "0.0000015"}},
            ]})
        if host == "openrouter.ai" and path.endswith("/credits"):
            return httpx.Response(200, json={"data": {"total_credits": 10, "total_usage": 9.5}})
        if host == "openrouter.ai" and path.endswith("/chat/completions"):
            content = self.ai_answers.pop(0)
            return httpx.Response(200, json={"model": "anthropic/claude-haiku-5.5",
                                             "choices": [{"message": {"content": content}}],
                                             "usage": {"prompt_tokens": 3000, "completion_tokens": 400, "cost": 0.0005}})
        if host == "api.apify.com" and path.endswith("/limits"):
            start = utcnow() - timedelta(days=15)
            return httpx.Response(200, json={"data": {
                "limits": {"maxMonthlyUsageUsd": 5}, "current": {"monthlyUsageUsd": self.apify_used},
                "monthlyUsageCycle": {"startAt": start.isoformat(), "endAt": (start + timedelta(days=30)).isoformat()}}})
        if host == "api.apify.com" and "crawler-google-places" in path:
            self.apify_used += 0.12
            return httpx.Response(201, json=[
                {"title": "Sunrise School", "categoryName": "School", "website": "https://sunrise.edu.bd",
                 "city": "Dhaka", "countryCode": "BD", "phone": "01711000001"},
                {"title": "Known College", "categoryName": "College", "website": "https://known.edu.bd", "city": "Dhaka"},
            ])
        if host == "api.apify.com":
            return httpx.Response(201, json=[])
        if host == "api.hunter.io" and path.endswith("/account"):
            return httpx.Response(200, json={"data": {"requests": {"searches": {"used": 20, "available": 25}},
                                                      "reset_date": "2027-01-01"}})
        if host == "api.hunter.io":
            return httpx.Response(200, json={"data": {"emails": [
                {"value": "head@sunrise.edu.bd", "first_name": "Karim", "last_name": "Uddin", "position": "Principal",
                 "confidence": 95}]}})
        if host == "api.telegram.org":
            return httpx.Response(200, json={"ok": True})
        if host == "sunrise.edu.bd":
            return httpx.Response(200, headers={"content-type": "text/html"}, text=(
                "<html><title>Sunrise</title><body><a href='/contact'>Contact</a><p>Email info@sunrise.edu.bd</p>"
                "<p>Admission forms at the office. Results as PDF.</p>" + "<p>x</p>" * 80 + "</body></html>"))
        if host == "www.bdjobs.com":
            return httpx.Response(200, headers={"content-type": "text/html"}, text="<html>" + "<div></div>" * 100)
        return httpx.Response(404, text=f"no fake for {url}")


@pytest.fixture
def world(monkeypatch):
    w = FakeWorld()
    monkeypatch.setattr(runner, "TRANSPORT", httpx.MockTransport(w))

    async def public(_host):
        return None

    async def mx(_domain):
        return True

    monkeypatch.setattr(crawler, "_public_host", public)
    monkeypatch.setattr(crawler, "has_mx", mx)
    return w


async def setup(client, keys=("openrouter", "apify", "hunter", "telegram")):
    org = await make_org()
    await make_user(org, "owner@x.com", "admin", owner=True)
    await make_user(org, "sup@x.com", "supervisor")
    await make_user(org, "u1@x.com")
    async with sessionmaker()() as db:
        for kind in keys:
            db.add(Integration(org_id=org, kind=kind, secret_enc=encrypt_secret(f"{kind}-secret-key-1234567890"),
                               secret_hint="••••7890", config={"chat_id": "42"} if kind == "telegram" else {}))
        db.add(Source(org_id=org, type="maps_query", value="school in Dhaka"))
        db.add(Source(org_id=org, type="maps_max_per_query", value="20"))
        db.add(DmRole(org_id=org, role="Principal", priority="P1", keywords="head teacher, headmaster"))
        db.add(Lead(org_id=org, ref="L1", institution_name="Known College", dedupe_key="known.edu.bd", stage="qualified"))
        await db.commit()
    return org, await login(client, "owner@x.com")


async def count(model, *where) -> int:
    async with sessionmaker()() as db:
        return await db.scalar(select(func.count()).select_from(model).where(*where)) or 0


async def run(client, h, code, mode="dry_run"):
    r = await client.post(f"{API}/agents/{code}/run?wait=true", headers=h, json={"mode": mode})
    assert r.status_code == 202, r.text
    return r.json()


async def test_all_eighteen_agents_start_off(client, world):
    _org, h = await setup(client)
    data = (await client.get(f"{API}/agents", headers=h)).json()
    assert len(data["agents"]) == 18 and {a["mode"] for a in data["agents"]} == {"off"}
    ready = {a["code"] for a in data["agents"] if a["implemented"]}
    assert ready == set(SPECS)  # all eighteen
    assert not data["halted"] and world.calls == []
    u1 = await login(client, "u1@x.com")
    assert (await client.get(f"{API}/agents", headers=u1)).status_code == 200  # everyone sees the Tower
    assert (await client.post(f"{API}/agents/rafi/run", headers=u1, json={})).status_code == 403
    assert (await client.patch(f"{API}/agents/rafi", headers=u1, json={"mode": "live"})).status_code == 403
    r = await client.patch(f"{API}/agents/nobody", headers=h, json={"mode": "live"})
    assert r.status_code == 404


async def test_rafi_dry_run_plans_without_spending_or_adding(client, world):
    _org, h = await setup(client)
    out = await run(client, h, "rafi")
    assert out["status"] == "ok" and out["mode"] == "dry_run"
    assert out["plan"]["maps_queries"] == ["school in Dhaka"] and out["plan"]["estimate_usd"] > 0
    assert "Dry run" in out["summary"]
    assert not any("acts/" in c for c in world.calls)  # no paid actor ran
    assert await count(Lead) == 1
    async with sessionmaker()() as db:
        assert (await db.scalar(select(Source).where(Source.type == "maps_query"))).last_run_at is None


async def test_rafi_live_adds_new_leads_once(client, world):
    _org, h = await setup(client)
    out = await run(client, h, "rafi", "live")
    assert out["status"] == "ok", out
    assert out["items_out"] == 1 and out["cost_usd"] == pytest.approx(0.12)
    async with sessionmaker()() as db:
        lead = await db.scalar(select(Lead).where(Lead.dedupe_key == "sunrise.edu.bd"))
        assert lead.stage == "new" and lead.phone == "8801711000001" and lead.source == "google_maps"
        ev = await db.scalar(select(LeadEvent).where(LeadEvent.lead_id == lead.id))
        assert (ev.kind, ev.actor, ev.agent) == ("captured", "agent", "rafi")
        assert (await db.scalar(select(Source).where(Source.type == "maps_query"))).last_run_at is not None
    # The search waits search_repeat_days now: a second run finds nothing due and adds nothing.
    again = await run(client, h, "rafi", "live")
    assert again["plan"]["maps_queries"] == [] and await count(Lead) == 2


async def test_kill_switch_stops_live_runs(client, world):
    _org, h = await setup(client)
    sup = await login(client, "sup@x.com")
    assert (await client.post(f"{API}/agents/halt", headers=sup, json={"halted": True})).json()["halted"]
    r = await client.post(f"{API}/agents/rafi/run?wait=true", headers=h, json={"mode": "live"})
    assert r.status_code == 409 and r.json()["detail"]["code"] == "agents_halted"
    assert (await run(client, h, "rafi"))["status"] == "ok"  # a dry run still may look
    # Even a scheduled live run is skipped while halted.
    run_id = await runner.run_agent(_org, "rafi", trigger="schedule", mode="live")
    out = (await client.get(f"{API}/agent-runs/{run_id}", headers=h)).json()
    assert out["status"] == "skipped" and await count(Lead) == 1
    await client.post(f"{API}/agents/halt", headers=h, json={"halted": False})
    audit = (await client.get(f"{API}/audit?action=agent", headers=h)).json()
    assert {a["action"] for a in audit} >= {"agent.halt", "agent.resume", "agent.run"}


async def test_tanvir_then_mithila_take_a_lead_from_new_to_qualified(client, world):
    org, h = await setup(client)
    async with sessionmaker()() as db:
        db.add(Lead(org_id=org, ref="L2", institution_name="Sunrise School", website="sunrise.edu.bd",
                    signal_type="listing", source="google_maps", stage="new", dedupe_key="sunrise.edu.bd"))
        await db.commit()
    dry = await run(client, h, "tanvir")
    assert "would read 1 websites" in dry["summary"] and await count(LeadResearch) == 0
    out = await run(client, h, "tanvir", "live")
    assert out["items_out"] == 1
    async with sessionmaker()() as db:
        research = await db.scalar(select(LeadResearch))
        assert research.ok and {"email": "info@sunrise.edu.bd", "mx": True} in research.emails

    # Mithila's dry run estimates and calls no AI.
    dry = await run(client, h, "mithila")
    assert dry["plan"]["estimate_usd"] > 0 and not any("chat/completions" in c for c in world.calls)
    # First answer is broken JSON: the self-check asks once more.
    world.ai_answers = ["not json", json.dumps({
        "best_product_id": "eduvas", "is_target_customer": True, "is_education_institution": True,
        "institution_type": "school", "need_score": 30, "urgency_score": 10, "who_score": 0,
        "observations": ["results are posted as PDF"], "people": [], "ai_reason": "manual work"})]
    out = await run(client, h, "mithila", "live")
    assert out["status"] == "ok", out
    assert out["cost_usd"] == pytest.approx(0.001)
    async with sessionmaker()() as db:
        lead = await db.scalar(select(Lead).where(Lead.ref == "L2"))
        assert lead.stage == "qualified" and lead.need_score == 30 and lead.intent_label == "Warm"
        assert lead.top_contact_name == "Karim Uddin" and lead.top_contact_priority == "P1"  # found by Hunter
        calls = list(await db.scalars(select(AiCall).order_by(AiCall.id)))
        assert [c.ok for c in calls] == [False, True] and calls[1].attempt == 2
        names = {c.full_name for c in await db.scalars(select(Contact).where(Contact.lead_id == lead.id))}
        assert "Karim Uddin" in names
        kinds = [e.kind for e in await db.scalars(select(LeadEvent).where(LeadEvent.lead_id == lead.id))]
        assert kinds == ["researched", "hunter", "scored", "stage_changed"]


async def test_mithila_stops_at_the_daily_ai_budget(client, world):
    org, h = await setup(client)
    async with sessionmaker()() as db:
        lead = Lead(org_id=org, ref="L3", institution_name="Budget School", stage="new")
        db.add(lead)
        await db.flush()
        db.add(LeadResearch(org_id=org, lead_id=lead.id, ok=False, error="no website"))
        db.add(AiCall(org_id=org, task="score", model="x", cost_usd=5.0))
        await db.commit()
    out = await run(client, h, "mithila", "live")
    assert out["status"] == "error" and "budget" in out["error"]
    async with sessionmaker()() as db:
        assert (await db.scalar(select(Lead).where(Lead.ref == "L3"))).stage == "new"  # tried again tomorrow


async def test_sentinel_reports_new_problems_once_and_then_resolves(client, world):
    org, h = await setup(client)
    dry = await run(client, h, "sentinel")
    assert "openrouter_credit" in {i["key"] for i in dry["plan"]["issues"]}
    assert await count(Alert) == 0 and await count(Notification) == 0
    out = await run(client, h, "sentinel", "live")
    keys = {i["key"] for i in out["plan"]["issues"]}
    assert keys == {"openrouter_credit", "hunter"}  # $0.50 credit left; 5 Hunter searches left
    assert await count(Alert, Alert.status == "open") == 2
    assert await count(Notification, Notification.kind == "alert") == 2
    assert sum("api.telegram.org" in c for c in world.calls) == 1
    # Same problems an hour later: not sent again.
    await run(client, h, "sentinel", "live")
    assert sum("api.telegram.org" in c for c in world.calls) == 1
    alerts = (await client.get(f"{API}/alerts", headers=h)).json()
    assert {a["key"] for a in alerts} == keys and all(a["count"] == 2 for a in alerts)
    # Hunter recovers: its alert resolves and the resolution is reported.
    world_answer = world.__call__

    def better(request):
        if request.url.host == "api.hunter.io":
            return httpx.Response(200, json={"data": {"requests": {"searches": {"used": 1, "available": 25}}}})
        return world_answer(request)

    runner.TRANSPORT = httpx.MockTransport(better)
    await run(client, h, "sentinel", "live")
    assert await count(Alert, Alert.status == "resolved", Alert.key == "hunter") == 1
    resolved = await count(Notification, Notification.kind == "alert")
    assert resolved == 3


async def test_agent_settings_and_activity(client, world):
    _org, h = await setup(client)
    r = await client.patch(f"{API}/agents/tanvir", headers=h, json={"mode": "dry_run", "interval_minutes": 45,
                                                                    "batch_size": 5})
    t = next(a for a in r.json()["agents"] if a["code"] == "tanvir")
    assert (t["mode"], t["interval_minutes"], t["batch_size"]) == ("dry_run", 45, 5)
    assert t["next_run_at"] is not None  # switched on: runs within a tick
    await run(client, h, "rafi", "live")
    feed = (await client.get(f"{API}/activity", headers=h)).json()
    assert feed[0]["type"] in ("run", "event") and {"captured"} <= {f["kind"] for f in feed}
    u1 = await login(client, "u1@x.com")
    mine = (await client.get(f"{API}/activity", headers=u1)).json()
    assert all(f["type"] == "run" for f in mine)  # leads not given to them stay hidden
    runs = (await client.get(f"{API}/agents/rafi/runs", headers=h)).json()
    detail = (await client.get(f"{API}/agent-runs/{runs[0]['id']}", headers=u1)).json()
    assert detail["log"] == [] and detail["summary"]


async def test_website_form_adds_a_lead_and_stacks_a_second_message(client, world):
    org, h = await setup(client)
    url = f"{API}/webhooks/form/eduvas"
    body = {"institution_name": "Lake School", "name": "Rina", "role": "Principal", "email": "Rina@LakeSchool.edu.bd",
            "phone": "01811000009", "student_count": "650 students", "message": "We need a result system",
            "form_type": "readiness"}
    assert (await client.post(url, json=body)).status_code == 404  # no token set up yet
    async with sessionmaker()() as db:
        db.add(Integration(org_id=org, kind="website_form", secret_enc=encrypt_secret(FORM_TOKEN), config={}))
        await db.commit()
    assert (await client.post(url, json=body, headers={"X-Form-Token": "wrong"})).status_code == 401
    r = await client.post(url, json=body, headers={"X-Form-Token": FORM_TOKEN})
    assert r.status_code == 202
    r = await client.post(url, data={**body, "message": "Any update?"}, headers={"X-Form-Token": FORM_TOKEN})
    assert r.status_code == 202
    async with sessionmaker()() as db:
        lead = await db.scalar(select(Lead).where(Lead.source == "website_form"))
        assert lead.ref.startswith("F") and lead.signal_count == 2 and lead.student_count == 650
        assert lead.phone == "8801811000009" and lead.dedupe_key == "rina@lakeschool.edu.bd"
        assert "Any update?" in lead.post_text
    assert await count(Notification, Notification.kind == "lead.inbound") == 2
    assert (await client.post(url, json={"message": "hi"}, headers={"X-Form-Token": FORM_TOKEN})).status_code == 422


async def test_models_page_sets_profile_pins_and_budget(client, world):
    _org, h = await setup(client)
    m = (await client.get(f"{API}/models", headers=h)).json()
    assert m["profile"] == "economy" and m["groups"]["classify"]["model"] == "anthropic/claude-haiku-5.5"
    assert m["groups"]["analysis"]["model"] == "anthropic/claude-sonnet-5.5"
    r = await client.put(f"{API}/models", headers=h, json={"profile": "balanced", "classify": "anthropic/claude-opus-5.5",
                                                           "daily_budget_usd": 2.5})
    m = r.json()
    assert m["profile"] == "balanced" and m["groups"]["write"]["model"] == "anthropic/claude-sonnet-5.5"
    assert m["groups"]["classify"] == {**m["groups"]["classify"], "model": "anthropic/claude-opus-5.5", "pinned": True}
    assert m["daily_budget_usd"] == 2.5
    m = (await client.put(f"{API}/models", headers=h, json={"classify": ""})).json()
    assert m["groups"]["classify"]["model"] == "anthropic/claude-haiku-5.5" and not m["groups"]["classify"]["pinned"]
    assert (await client.put(f"{API}/models", headers=h, json={"write": "rm -rf /"})).status_code == 422
    sup = await login(client, "sup@x.com")
    assert (await client.get(f"{API}/models", headers=sup)).status_code == 403
