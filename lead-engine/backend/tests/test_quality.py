"""Quality: the inbox score of every email, Rumi's review (and one rewrite of a weak draft), verified addresses,
and the sender's warm-up."""

import json

import httpx
import pytest
from sqlalchemy import select

from app.agents import runner
from app.core.security import encrypt_secret
from app.db.models import AgentRun, Integration, Lead, Message
from app.db.session import sessionmaker
from app.services import deliverability, outreach
from tests.test_outreach import GOOD, World, add_lead, setup

API = "/api/v1"


class QualityWorld(World):
    """The outreach world, plus Hunter's Email Verifier."""

    def __init__(self):
        super().__init__()
        self.verdicts: dict[str, str] = {}
        self.max_tokens: list[int] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        if request.url.host == "api.hunter.io" and request.url.path.endswith("/email-verifier"):
            self.calls.append("GET hunter verify")
            email = request.url.params["email"]
            return httpx.Response(200, json={"data": {"status": self.verdicts.get(email, "valid"), "score": 90}})
        if request.url.host == "openrouter.ai":
            self.max_tokens.append(json.loads(request.content)["max_tokens"])
            if self.ai_answers and self.ai_answers[0] == "CUT":  # the model ran out of room mid-answer
                self.ai_answers.pop(0)
                return httpx.Response(200, json={"model": "anthropic/claude-haiku-5.5", "choices": [
                    {"message": {"content": '{"score": 66, "grounded": false, "unsupported": ["the new'},
                     "finish_reason": "length"}], "usage": {"prompt_tokens": 1100, "completion_tokens": 1400}})
        return super().__call__(request)


@pytest.fixture
def world(monkeypatch):
    w = QualityWorld()
    monkeypatch.setattr(runner, "TRANSPORT", httpx.MockTransport(w))
    monkeypatch.setattr(outreach, "in_send_window", lambda rules, now=None, country=None: True)
    return w


def test_inbox_score_explains_every_point_lost():
    clean = deliverability.score("Result cards at Sunrise School",
                                 "Dear Principal,\n\n" + "Your results are posted as PDF notices, so parents phone the office. " * 4
                                 + "\n\nWould a 15-minute call next week help?\n\nBest regards,\nRahim")
    assert clean["score"] == 100 and clean["issues"] == []
    spammy = deliverability.score("FREE OFFER!!! ACT NOW", "Click here!!! 100% guaranteed. https://bit.ly/x https://a.example https://b.example https://c.example")
    assert spammy["score"] < 40
    joined = " ".join(spammy["issues"])
    assert "Sales words" in joined and "exclamation" in joined and "shortened link" in joined and "Subject in capitals" in joined


async def _draft(client, world, org) -> int:
    await add_lead(org)
    world.ai_answers.append(GOOD)
    await runner.run_agent(org, "sadia", trigger="manual", mode="live")
    async with sessionmaker()() as db:
        return (await db.scalars(select(Message.id).where(Message.org_id == org, Message.channel == "email"))).one()


async def test_rumi_reviews_and_sends_a_weak_draft_back_once(client, world):
    org, h = await setup(client)
    first = await _draft(client, world, org)
    # the approvals list shows the inbox score of every waiting email
    items = (await client.get(f"{API}/approvals", headers=h)).json()["items"]
    email = next(d for i in items for d in i["drafts"] if d["channel"] == "email")
    assert 0 <= email["meta"]["deliverability"]["score"] <= 100

    world.ai_answers.append({"score": 52, "grounded": False, "unsupported": ["they use Excel for fees"],
                             "issues": ["Name one fact about them", "Shorter ask"], "strengths": [], "summary": "Vague."})
    world.ai_answers.append(GOOD)  # Sadia's rewrite with Rumi's notes
    await runner.run_agent(org, "rumi", trigger="manual", mode="live")
    async with sessionmaker()() as db:
        msgs = list(await db.scalars(select(Message).where(Message.channel == "email").order_by(Message.id)))
    old, new = msgs[0], msgs[-1]
    assert old.id == first and old.status == "cancelled" and old.meta["review"]["score"] == 52
    assert new.status == "draft" and new.meta["review_round"] == 1 and new.meta["previous_review"] == 52

    # the rewrite is reviewed too; still weak, it is not sent back a second time
    world.ai_answers.append({"score": 60, "grounded": True, "issues": ["Could be shorter"], "summary": "Better."})
    await runner.run_agent(org, "rumi", trigger="manual", mode="live")
    async with sessionmaker()() as db:
        msgs = list(await db.scalars(select(Message).where(Message.channel == "email", Message.status == "draft")))
    assert len(msgs) == 1 and msgs[0].meta["review"]["score"] == 60 and world.ai_answers == []
    r = await client.get(f"{API}/approvals", headers=h)
    shown = next(d for i in r.json()["items"] for d in i["drafts"] if d["channel"] == "email")
    assert shown["meta"]["review"]["score"] == 60


async def test_kabir_verifies_addresses_and_imran_skips_the_dead_ones(client, world):
    org, h = await setup(client)
    async with sessionmaker()() as db:
        db.add(Integration(org_id=org, kind="hunter", secret_enc=encrypt_secret("hunter-secret-1234567890"),
                           secret_hint="••••7890", status="ok", config={}))
        await db.commit()
    msg_id = await _draft(client, world, org)
    r = await client.post(f"{API}/approvals/{(await _lead_of(msg_id))}/approve", headers=h, json={})
    assert r.status_code == 200
    world.verdicts["head@sunrise.edu.bd"] = "invalid"
    await runner.run_agent(org, "kabir", trigger="manual", mode="live")
    async with sessionmaker()() as db:
        m = await db.get(Message, msg_id)
        lead = await db.get(Lead, m.lead_id)
    assert m.meta["verify"] == "invalid" and lead.email_status == "invalid"
    await runner.run_agent(org, "imran", trigger="manual", mode="live")
    async with sessionmaker()() as db:
        m = await db.get(Message, msg_id)
    assert m.status == "cancelled" and "does not exist" in m.meta["cancelled"] and world.emails == []


async def _lead_of(msg_id: int) -> int:
    async with sessionmaker()() as db:
        return (await db.get(Message, msg_id)).lead_id


async def test_a_new_sender_warms_up(client, world):
    org, h = await setup(client)
    await runner.run_agent(org, "imran", trigger="manual", mode="dry_run")
    async with sessionmaker()() as db:
        run = (await db.scalars(select(AgentRun).where(AgentRun.agent == "imran").order_by(AgentRun.id.desc()))).first()
    assert run.plan["cap"] == 10  # day one: 10 emails, then 5 more for every day it has sent


async def test_a_cut_off_review_is_asked_again_with_more_room(client, world):
    org, h = await setup(client)
    msg_id = await _draft(client, world, org)
    world.ai_answers += ["CUT", {"score": 88, "grounded": True, "issues": [], "summary": "Clear and specific."}]
    await runner.run_agent(org, "rumi", trigger="manual", mode="live")
    async with sessionmaker()() as db:
        m = await db.get(Message, msg_id)
    assert m.status == "draft" and m.meta["review"]["score"] == 88 and m.meta["review"]["summary"]
    assert world.max_tokens[-2:] == [1400, 2800]
