"""Phase 4: Rakib's call list and call outcomes, the WhatsApp rule (no cold WhatsApp) and work list, and the
company's WhatsApp link in every email."""

from datetime import timedelta

import httpx
import pytest
from sqlalchemy import select

from app.agents import rakib, runner
from app.core.timeutil import utcnow
from app.db.models import AgentRun, Call, Lead, LeadEvent, Message, Organization
from app.db.session import sessionmaker
from app.services import outreach
from tests.conftest import login
from tests.test_outreach import GOOD, World, add_lead, get, one, setup

API = "/api/v1"


@pytest.fixture
def world(monkeypatch):
    w = World()
    monkeypatch.setattr(runner, "TRANSPORT", httpx.MockTransport(w))
    monkeypatch.setattr(outreach, "in_send_window", lambda rules, now=None, country=None: True)
    return w


async def test_rakib_lists_the_right_people(client, world, monkeypatch):
    org, h = await setup(client)
    phone_only = await add_lead(org, "P1", email=None, whatsapp=None, phone="01711000002", intent_score=60)
    emailed = await add_lead(org, "P2", stage="contacted", sent_at=utcnow() - timedelta(days=3), phone="01711000003")
    fresh = await add_lead(org, "P3", stage="contacted", sent_at=utcnow() - timedelta(hours=5), phone="01711000004")
    callback = await add_lead(org, "P4", stage="contacted", call_count=1, last_call_outcome="call_back",
                              next_call_at=utcnow() - timedelta(minutes=30), phone="01711000005")
    cold = await add_lead(org, "P5", stage="cold", phone="01711000006")
    run_id = await runner.run_agent(org, "rakib", trigger="manual", mode="dry_run")
    run = await get(AgentRun, run_id)
    assert run.status == "ok"
    listed = [x["id"] for x in run.plan["leads"]]
    assert listed[0] == callback and set(listed) == {callback, emailed, phone_only}
    assert fresh not in listed and cold not in listed
    assert await one(select(Call)) == []

    monkeypatch.setattr(rakib, "work_time", lambda rules, now: True)
    await runner.run_agent(org, "rakib", trigger="manual", mode="live")
    calls = await one(select(Call).order_by(Call.id))
    assert len(calls) == 3 and calls[0].lead_id == callback
    assert "Karim Uddin" in calls[0].script and calls[0].ref.startswith("P4-")
    await runner.run_agent(org, "rakib", trigger="manual", mode="live")  # not listed twice
    assert len(await one(select(Call))) == 3

    r = await client.get(f"{API}/calls/today", headers=h)
    assert r.status_code == 200 and len(r.json()["calls"]) == 3


async def test_call_outcomes_move_the_lead(client, world, monkeypatch):
    org, h = await setup(client)
    a = await add_lead(org, "C1", email=None, whatsapp=None, phone="01711000002")
    b = await add_lead(org, "C2", stage="contacted", sent_at=utcnow() - timedelta(days=3))
    c = await add_lead(org, "C3", stage="contacted", sent_at=utcnow() - timedelta(days=3), email="x@c3.edu.bd")
    async with sessionmaker()() as db:  # C3 has a follow-up waiting for approval
        db.add(Message(org_id=org, lead_id=c, channel="email", kind="followup", step=1, status="draft", to_addr="x@c3.edu.bd",
                       subject="s", body="b"))
        await db.commit()
    monkeypatch.setattr(rakib, "work_time", lambda rules, now: True)
    await runner.run_agent(org, "rakib", trigger="manual", mode="live")
    calls = {x["lead_id"]: x for x in (await client.get(f"{API}/calls/today", headers=h)).json()["calls"]}

    r = await client.patch(f"{API}/calls/{calls[a]['id']}", headers=h, json={"outcome": "interested", "notes": "wants a demo"})
    assert r.status_code == 200, r.text
    lead = await get(Lead, a)
    assert lead.stage == "replied" and lead.handoff == "yes" and lead.call_count == 1 and "wants a demo" in lead.notes
    r = await client.patch(f"{API}/calls/{calls[a]['id']}", headers=h, json={"outcome": "demo_booked"})
    lead = await get(Lead, a)
    assert lead.stage == "meeting" and lead.call_count == 1  # the same call: counted once

    tomorrow = (rakib.dhaka_today() + timedelta(days=1)).isoformat()
    r = await client.patch(f"{API}/calls/{calls[b]['id']}", headers=h, json={"outcome": "call_back", "callback_date": tomorrow})
    lead = await get(Lead, b)
    assert lead.next_call_at.astimezone(rakib.DHAKA).hour == 10 and lead.stage == "contacted"
    bad = await client.patch(f"{API}/calls/{calls[b]['id']}", headers=h, json={"outcome": "maybe"})
    assert bad.status_code == 422

    r = await client.patch(f"{API}/calls/{calls[c]['id']}", headers=h, json={"outcome": "not_interested"})
    assert (await get(Lead, c)).stage == "lost"
    assert (await one(select(Message).where(Message.lead_id == c)))[0].status == "cancelled"
    kinds = [e.kind for e in await one(select(LeadEvent).where(LeadEvent.lead_id == c))]
    assert "call" in kinds and "followups_stopped" in kinds


async def test_no_cold_whatsapp_and_the_work_list(client, world):
    org, h = await setup(client)
    cold = await add_lead(org, "W1", email=None)  # a Google Maps school: WhatsApp only after interest
    inbound = await add_lead(org, "W2", email=None, source="website_form", whatsapp="8801711000009")
    world.ai_answers = [GOOD, GOOD]
    await runner.run_agent(org, "sadia", trigger="manual", mode="live")
    msgs = {m.lead_id: m for m in await one(select(Message))}
    assert msgs[cold].status == "held" and msgs[inbound].status == "draft"
    assert (await get(Lead, cold)).stage == "qualified"  # nothing to approve: it goes to the call list
    assert (await get(Lead, inbound)).stage == "approval"

    data = (await client.get(f"{API}/whatsapp", headers=h)).json()
    assert [i["lead"]["id"] for i in data["ready"]] == [inbound] and data["ready"][0]["reason"] == "inbound"
    assert [i["lead"]["id"] for i in data["cold"]] == [cold]

    # a call where they ask for the details on WhatsApp makes the cold lead ready
    async with sessionmaker()() as db:
        db.add(Call(org_id=org, ref="W1-x", date=rakib.dhaka_today(), lead_id=cold, phone="8801711000001"))
        await db.commit()
    call_id = (await one(select(Call)))[0].id
    await client.patch(f"{API}/calls/{call_id}", headers=h, json={"outcome": "send_whatsapp"})
    data = (await client.get(f"{API}/whatsapp", headers=h)).json()
    assert {i["lead"]["id"] for i in data["ready"]} == {cold, inbound} and not data["cold"]

    # a sales user sends a ready one for their own lead; a cold one needs someone who approves outreach
    async with sessionmaker()() as db:
        u1 = (await db.execute(select(Lead).where(Lead.id == cold))).scalar_one()
        from app.db.models import User

        user = (await db.execute(select(User).where(User.email == "u1@x.com"))).scalar_one()
        u1.owner_id = user.id
        other = await db.get(Lead, inbound)
        other.owner_id = user.id
        await db.commit()
    hu = await login(client, "u1@x.com")
    assert (await client.post(f"{API}/messages/{msgs[cold].id}/opened", headers=hu)).status_code == 204
    r = await client.post(f"{API}/messages/{msgs[cold].id}/sent", headers=hu)
    assert r.status_code == 200, r.text
    assert (await get(Lead, cold)).stage == "contacted"
    kinds = [e.kind for e in await one(select(LeadEvent).where(LeadEvent.lead_id == cold))]
    assert "wa_opened" in kinds and "sent" in kinds


async def test_cold_whatsapp_needs_an_approver(client, world):
    org, h = await setup(client)
    cold = await add_lead(org, "W1", email=None)
    world.ai_answers = [GOOD]
    await runner.run_agent(org, "sadia", trigger="manual", mode="live")
    msg = (await one(select(Message)))[0]
    async with sessionmaker()() as db:
        from app.db.models import User

        user = (await db.execute(select(User).where(User.email == "u1@x.com"))).scalar_one()
        (await db.get(Lead, cold)).owner_id = user.id
        await db.commit()
    hu = await login(client, "u1@x.com")
    assert (await client.post(f"{API}/messages/{msg.id}/sent", headers=hu)).status_code == 403
    assert (await client.post(f"{API}/messages/{msg.id}/sent", headers=h)).status_code == 200  # the owner may decide


async def test_emails_carry_the_company_whatsapp(client, world):
    org, h = await setup(client)
    async with sessionmaker()() as db:
        (await db.get(Organization, org)).whatsapp_number = "01410990637"
        await db.commit()
    lead_id = await add_lead(org)
    world.ai_answers = [GOOD]
    await runner.run_agent(org, "sadia", trigger="manual", mode="live")
    await client.post(f"{API}/approvals/{lead_id}/approve", headers=h, json={})
    await runner.run_agent(org, "imran", trigger="manual", mode="live")
    body = world.emails[0]["body"]
    assert "https://wa.me/8801410990637" in body["htmlContent"] and "https://wa.me/8801410990637" in body["textContent"]


async def test_add_a_call_by_hand(client, world):
    org, h = await setup(client)
    lead_id = await add_lead(org, stage="replied")
    r = await client.post(f"{API}/calls", headers=h, json={"lead_id": lead_id})
    assert r.status_code == 201 and r.json()["reason"].startswith("Added by")
    again = await client.post(f"{API}/calls", headers=h, json={"lead_id": lead_id})
    assert again.json()["id"] == r.json()["id"]
    no_phone = await add_lead(org, "N1", phone=None, whatsapp=None)
    assert (await client.post(f"{API}/calls", headers=h, json={"lead_id": no_phone})).status_code == 409


async def test_lead_that_asked_gets_a_ready_text(client, world):
    org, h = await setup(client)
    lead_id = await add_lead(org, "A1", stage="contacted", last_call_outcome="send_whatsapp", email=None)
    data = (await client.get(f"{API}/whatsapp", headers=h)).json()
    item = next(i for i in data["need_text"] if i["lead"]["id"] == lead_id)
    assert item["reason"] == "call" and "Eduvas" in item["text"] and item["to"] == "8801711000001"
    r = await client.post(f"{API}/leads/{lead_id}/whatsapp", headers=h, json={"text": item["text"]})
    assert r.status_code == 201, r.text
    assert r.json()["status"] == "sent" and r.json()["channel"] == "whatsapp"
    data = (await client.get(f"{API}/whatsapp", headers=h)).json()
    assert not any(i["lead"]["id"] == lead_id for i in data["need_text"])  # sent lately: not offered again
    cold = await add_lead(org, "A2", email=None)
    hu = await login(client, "u1@x.com")
    async with sessionmaker()() as db:
        from app.db.models import User

        user = (await db.execute(select(User).where(User.email == "u1@x.com"))).scalar_one()
        (await db.get(Lead, cold)).owner_id = user.id
        await db.commit()
    assert (await client.post(f"{API}/leads/{cold}/whatsapp", headers=hu, json={"text": "hi"})).status_code == 403
