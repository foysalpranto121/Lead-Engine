"""Phase 3, with every outside service faked: Sadia writes (and reuses n8n's drafts), people approve, Imran sends
only what was approved (cap, window, do-not-contact list, follow-ups), Nusrat reads replies (pasted or from the
mailbox) and the lead follows; unsubscribe links and the do-not-contact list stop everything."""

import json
from datetime import UTC, datetime, timedelta
from urllib.parse import quote

import httpx
import pytest
from sqlalchemy import func, select

from app.agents import runner
from app.agents.write_logic import check, context_block, system_prompt
from app.services.profile import EDUCATION
from app.core.security import encrypt_secret
from app.core.timeutil import utcnow
from app.db.models import (
    AgentRun,
    AiCall,
    Integration,
    Lead,
    LeadEvent,
    LeadGuide,
    Message,
    Notification,
    Organization,
    Reply,
    Setting,
    Suppression,
    Template,
)
from app.db.session import sessionmaker
from app.services import mailbox, outreach
from app.services.rules import Rules
from tests.conftest import login, make_org, make_user

API = "/api/v1"

GOOD = {
    "subject": "Result cards at Sunrise School",
    "personal_line": "Your results are still posted as PDF notices, so parents keep phoning the office about marks.",
    "whatsapp_text": "Assalamu alaikum. This is Eduvas, school software from Dhaka. Results at Sunrise School are "
                     "shared as PDF notices, which means many calls from parents. Could we show you a 15-minute "
                     "online demo?",
    "call_line": "রেজাল্ট কার্ড তৈরি করতে এখনো কয়েক দিন লাগে কি?",
}
BAD = {**GOOD, "personal_line": "I hope you are well. Eduvas can fix your results, as we saw on Google Maps."}


class World:
    """OpenRouter, Brevo and Telegram, faked; remembers every request."""

    def __init__(self):
        self.calls: list[str] = []
        self.ai_answers: list[dict] = []
        self.emails: list[dict] = []
        self.brevo_status = 201
        self.telegram: list[str] = []
        self.prompts: list[str] = []  # the system prompt of every AI call

    def __call__(self, request: httpx.Request) -> httpx.Response:
        host, path = request.url.host, request.url.path
        self.calls.append(f"{request.method} {host}{path}")
        if host == "openrouter.ai" and path.endswith("/chat/completions"):
            sent = json.loads(request.content)
            self.prompts.append(" ".join(str(m.get("content")) for m in sent.get("messages", []) if m.get("role") == "system"))
            content = self.ai_answers.pop(0)
            return httpx.Response(200, json={"model": "anthropic/claude-haiku-5.5",
                                             "choices": [{"message": {"content": json.dumps(content)}}],
                                             "usage": {"prompt_tokens": 1200, "completion_tokens": 200, "cost": 0.0004}})
        if host == "api.brevo.com" and path == "/v3/smtp/email":
            body = json.loads(request.content)
            if self.brevo_status != 201:
                return httpx.Response(self.brevo_status, json={"code": "x", "message": "refused"})
            self.emails.append({"headers": dict(request.headers), "body": body})
            return httpx.Response(201, json={"messageId": f"<m{len(self.emails)}@brevo>"})
        if host == "api.telegram.org":
            self.telegram.append(json.loads(request.content)["text"])
            return httpx.Response(200, json={"ok": True})
        return httpx.Response(404, text="no fake")

    @property
    def ai_calls(self) -> int:
        return sum("chat/completions" in c for c in self.calls)


@pytest.fixture
def world(monkeypatch):
    w = World()
    monkeypatch.setattr(runner, "TRANSPORT", httpx.MockTransport(w))
    monkeypatch.setattr(outreach, "in_send_window", lambda rules, now=None, country=None: True)
    return w


EMAIL_EN = ("Dear {{name}},\n\n{{personal_line}}\n\n{{product_pitch}}\n\n{{season_line}}{{demo_ask}}\n\n"
            "Best regards,\n{{sender_name}}\n{{sender_title}}\n{{product_name}} | {{product_site}}")


async def setup(client, *, sender: bool = True, settings: dict | None = None):
    org = await make_org()
    await make_user(org, "owner@x.com", "admin", owner=True)
    await make_user(org, "sup@x.com", "supervisor")
    await make_user(org, "u1@x.com")
    async with sessionmaker()() as db:
        db.add(Integration(org_id=org, kind="openrouter", secret_enc=encrypt_secret("or-secret-1234567890"),
                           secret_hint="••••7890", config={}))
        db.add(Integration(org_id=org, kind="brevo", secret_enc=encrypt_secret("brevo-secret-1234567890"),
                           secret_hint="••••7890", status="ok",
                           config={"sender_email": "sales@eduvas.com", "sender_name": "Rahim"} if sender else {}))
        db.add(Integration(org_id=org, kind="telegram", secret_enc=encrypt_secret("tg-secret-1234567890"),
                           secret_hint="••••7890", config={"chat_id": "42"}))
        db.add(Template(org_id=org, ref="email_en_1", channel="email", language="en", body=EMAIL_EN))
        db.add(Template(org_id=org, ref="followup_1", channel="email", language="en",
                        subject="Re: {{product_name}} for {{institution}}",
                        body="Dear {{name}},\n\nFollowing up on {{product_name}} for {{institution}}.\n\n{{demo_ask}}"))
        db.add(Template(org_id=org, ref="followup_2", channel="email", language="en",
                        subject="Closing the loop: {{institution}}", body="Dear {{name}},\n\nMy last note."))
        for k, v in {"sender_title": "Sales Manager", "language_bd": "en", **(settings or {})}.items():
            db.add(Setting(org_id=org, key=k, value=v))
        await db.commit()
    return org, await login(client, "owner@x.com")


async def add_lead(org: int, ref: str = "L1", **kw) -> int:
    values = dict(institution_name="Sunrise School", institution_type="school", city="Dhaka", country="BD",
                  stage="qualified", email="head@sunrise.edu.bd", email_status="mx_ok", whatsapp="8801711000001",
                  phone="8801711000001", top_contact_name="Karim Uddin", top_contact_role="Principal",
                  intent_score=72, intent_label="Hot", signal_type="listing",
                  notes="Noticed: results are posted as PDF notices; admission forms at the office",
                  pain_summary="Results and admission are handled on paper.")
    values.update(kw)
    async with sessionmaker()() as db:
        lead = Lead(org_id=org, ref=ref, dedupe_key=ref, **values)
        db.add(lead)
        await db.commit()
        return lead.id


async def one(stmt):
    async with sessionmaker()() as db:
        return (await db.execute(stmt)).scalars().all()


async def get(model, ident):
    async with sessionmaker()() as db:
        return await db.get(model, ident)


async def dry(org: int, code: str) -> AgentRun:
    """A dry run that must finish without an error."""
    run = await get(AgentRun, await runner.run_agent(org, code, trigger="manual", mode="dry_run"))
    assert run.status == "ok", (code, run.error, run.log[-1:] if run.log else None)
    return run


# ---------- the writing rules ----------

def test_template_fill_and_timing_line():
    rules = Rules({"booking_link": "https://cal.example/demo"})
    assert outreach.fill("Hi {{ name }},\n\n\n\n{{missing}}  \nBye", {"name": "Karim"}) == "Hi Karim,\n\nBye"
    jan = datetime(2027, 1, 10, tzinfo=UTC)
    assert outreach.season_line(rules, "en", jan, EDUCATION).startswith("Early in the new session")
    assert outreach.season_line(rules, "en", jan) == ""  # a company that does not sell to schools
    assert outreach.season_line(Rules({"campaign_note": "off"}), "en", jan) == ""
    assert outreach.season_line(Rules({"campaign_note": "Admission week!"}), "bn", jan) == "Admission week!"
    assert "https://cal.example/demo" in outreach.demo_ask(rules, {"demo_link": ""}, "en")
    assert outreach.demo_ask(Rules({}), {}, "bn").startswith("আগামী সপ্তাহে")
    assert outreach.lead_language("BD", Rules({"language_bd": "bn"})) == "bn"
    assert outreach.lead_language("IN", Rules({"language_bd": "bn"})) == "en"
    assert outreach.followup_steps(Rules({"followup_days": "10, 5,x", "max_followups": "1"})) == [5]


def test_html_is_escaped_and_whatsapp_link():
    assert outreach.to_html("a < b & c\nnext") == "a &lt; b &amp; c<br>next"
    link = outreach.wa_link("01711000001", "Hello & welcome")
    assert link == f"https://wa.me/8801711000001?text={quote('Hello & welcome', safe='')}"
    number, text = outreach.wa_from_notes(f"x | WhatsApp 1-click: {link} | y")
    assert (number, text) == ("8801711000001", "Hello & welcome")


def test_send_window():
    rules = Rules({"send_hours": "9-18", "send_days": "sat,sun,mon,tue,wed,thu"})
    friday_noon = datetime(2026, 12, 4, 6, 0, tzinfo=UTC)  # 12:00 in Dhaka, a Friday
    saturday_noon = friday_noon + timedelta(days=1)
    assert not outreach.in_send_window(rules, friday_noon)
    assert outreach.in_send_window(rules, saturday_noon)
    assert not outreach.in_send_window(rules, saturday_noon + timedelta(hours=7))  # 19:00


def test_rule_check_finds_problems():
    ok = check(GOOD, lang="en", product_name="Eduvas", link="", needs_whatsapp=True)
    assert ok == []
    bad = check(BAD, lang="en", product_name="Eduvas", link="", needs_whatsapp=True)
    assert any("names Eduvas" in p for p in bad)
    assert any("I hope" in p for p in bad)
    assert any("where the information came from" in p for p in bad)
    price = check({**GOOD, "whatsapp_text": GOOD["whatsapp_text"] + " Only 5000 taka a month."}, lang="en",
                  product_name="Eduvas", link="", needs_whatsapp=True)
    assert any("price" in p for p in price)
    bn = check(GOOD, lang="bn", product_name="Eduvas", link="", needs_whatsapp=True)
    assert any("must be in Bengali" in p for p in bn)
    no_call = check({**GOOD, "call_line": "Do results take days?"}, lang="en", product_name="Eduvas", link="",
                    needs_whatsapp=False)
    assert any('"call_line" must be in Bengali' in p for p in no_call)


def test_prompt_is_the_n8n_prompt():
    lead = Lead(institution_name="Sunrise School", institution_type="school", city="Dhaka", country="BD",
                top_contact_name=None, signal_type="listing", notes="Noticed: a; b", post_text="ignored")
    product = {"name": "Eduvas", "website": "eduvas.com", "one_liner_en": "One system."}
    p = system_prompt(product, lead, "en", "Rahim", "", EDUCATION)
    assert p.startswith("You write for Eduvas (eduvas.com) from Dhaka, Bangladesh: One system.")
    assert "to a school." in p and "Sign as Rahim, Eduvas." in p and "{" not in p.split("Return ONLY JSON")[0]
    ctx = context_block(lead, EDUCATION)
    assert "Recipient: the Principal (no name known)" in ctx and "What we noticed: a; b" in ctx
    assert "Their post" not in ctx  # a listing has no post


# ---------- Sadia ----------

async def test_sadia_dry_run_changes_nothing(client, world):
    org, _ = await setup(client)
    lead_id = await add_lead(org)
    run_id = await runner.run_agent(org, "sadia", trigger="manual", mode="dry_run")
    assert world.ai_calls == 0
    lead = await get(Lead, lead_id)
    assert lead.stage == "qualified"
    assert await one(select(Message)) == []
    run = await get(AgentRun, run_id)
    assert run.status == "ok" and run.plan["leads"][0]["how"] == "ai" and run.plan["estimate_usd"] > 0


async def test_sadia_writes_checks_and_fixes(client, world):
    org, _ = await setup(client)
    lead_id = await add_lead(org)
    world.ai_answers = [BAD, GOOD]  # the first draft breaks rules and is sent back once
    await runner.run_agent(org, "sadia", trigger="manual", mode="live")
    assert world.ai_calls == 2
    msgs = await one(select(Message).order_by(Message.channel))
    assert [m.channel for m in msgs] == ["email", "whatsapp"]
    email, wa = msgs
    assert email.status == "draft" and email.to_addr == "head@sunrise.edu.bd"
    assert email.subject == GOOD["subject"] and "Dear Karim Uddin," in email.body
    assert GOOD["personal_line"] in email.body and "Rahim\nSales Manager" in email.body
    assert email.meta["fixes"] == 1 and email.meta["problems"] == []
    assert wa.body == GOOD["whatsapp_text"] and wa.to_addr == "8801711000001"
    lead = await get(Lead, lead_id)
    assert lead.stage == "approval" and lead.call_line == GOOD["call_line"]
    assert lead.message_subject == GOOD["subject"] and lead.channel == "email+whatsapp+call"
    kinds = [e.kind for e in await one(select(LeadEvent).where(LeadEvent.lead_id == lead_id))]
    assert "drafted" in kinds and "stage_changed" in kinds
    notes = await one(select(Notification).where(Notification.kind == "approvals.ready"))
    assert notes and notes[0].data["count"] == 1  # the cold lead's WhatsApp text is held, not for approval
    assert wa.status == "held"
    # nothing more to do on the next run
    await runner.run_agent(org, "sadia", trigger="manual", mode="live")
    assert world.ai_calls == 2


async def test_sadia_reuses_n8n_drafts_for_free(client, world):
    org, _ = await setup(client)
    wa = outreach.wa_link("8801711000001", "Salam from n8n")
    lead_id = await add_lead(org, message_subject="Old subject", message_text="Old body from n8n",
                             call_line="পুরোনো প্রশ্ন?", notes=f"WhatsApp 1-click: {wa}")
    await runner.run_agent(org, "sadia", trigger="manual", mode="live")
    assert world.ai_calls == 0
    msgs = await one(select(Message).order_by(Message.channel))
    assert [(m.channel, m.body) for m in msgs] == [("email", "Old body from n8n"), ("whatsapp", "Salam from n8n")]
    assert msgs[0].subject == "Old subject" and msgs[0].meta["source"] == "n8n"
    assert (await get(Lead, lead_id)).stage == "approval"


async def test_sadia_phone_only_and_blocked_leads(client, world):
    org, _ = await setup(client)
    phone_only = await add_lead(org, "L2", email=None, whatsapp=None, phone="029123456")
    blocked = await add_lead(org, "L3", email="no@block.edu.bd", whatsapp=None, phone=None)
    async with sessionmaker()() as db:
        await outreach.suppress(db, org, "email", "no@block.edu.bd", reason="unsubscribe")
        await db.commit()
    world.ai_answers = [GOOD]
    await runner.run_agent(org, "sadia", trigger="manual", mode="live")
    assert world.ai_calls == 1  # only the phone-only lead, for its call question
    lead = await get(Lead, phone_only)
    assert lead.stage == "qualified" and lead.call_line == GOOD["call_line"]
    assert (await get(Lead, blocked)).stage == "lost"
    assert await one(select(Message)) == []
    await runner.run_agent(org, "sadia", trigger="manual", mode="live")  # never written twice
    assert world.ai_calls == 1


async def test_sadia_counts_ai_failures(client, world, monkeypatch):
    org, _ = await setup(client)
    lead_id = await add_lead(org)
    from app.services import ai

    async def broken(*a, **k):
        raise ai.AiError("http", "HTTP 500")

    monkeypatch.setattr(ai, "complete_json", broken)
    for _ in range(3):
        await runner.run_agent(org, "sadia", trigger="manual", mode="live")
    lead = await get(Lead, lead_id)
    assert lead.stage == "needs_check" and "could not be written" in lead.gate_fail_reason


# ---------- Approvals ----------

async def test_approvals_approve_edit_skip_and_regenerate(client, world):
    org, h = await setup(client)
    a = await add_lead(org, "L1")
    b = await add_lead(org, "L2", institution_name="Moon College", email="p@moon.edu.bd", intent_score=50)
    world.ai_answers = [GOOD, GOOD]
    await runner.run_agent(org, "sadia", trigger="manual", mode="live")

    r = await client.get(f"{API}/approvals", headers=h)
    assert r.status_code == 200
    data = r.json()
    assert data["total"] == 2 and data["items"][0]["lead"]["id"] == a  # the hotter lead first
    assert data["sender"]["email_set"] is True
    email = next(d for d in data["items"][0]["drafts"] if d["channel"] == "email")

    r = await client.post(f"{API}/approvals/{a}/approve", headers=h,
                          json={"edits": [{"id": email["id"], "subject": "Edited subject"}]})
    assert r.status_code == 200, r.text
    m = await get(Message, email["id"])
    assert m.status == "approved" and m.subject == "Edited subject" and m.meta["edited"]
    assert (await get(Lead, a)).approved == "yes"

    world.ai_answers = [{**GOOD, "subject": "A better subject"}]
    r = await client.post(f"{API}/approvals/{b}/regenerate", headers=h, json={"feedback": "shorter please"})
    assert r.status_code == 200, r.text
    assert r.json()["drafts"][0]["subject"] == "A better subject"
    old = await one(select(Message).where(Message.lead_id == b, Message.status == "cancelled"))
    assert len(old) == 2
    calls = await one(select(AiCall).where(AiCall.lead_id == b))
    assert len(calls) == 2

    r = await client.post(f"{API}/approvals/{b}/skip", headers=h, json={"reason": "already a customer"})
    assert r.status_code == 200
    assert (await get(Lead, b)).stage == "lost"
    assert (await client.get(f"{API}/approvals", headers=h)).json()["total"] == 0
    # a user without outreach.approve cannot see the queue
    hu = await login(client, "u1@x.com")
    assert (await client.get(f"{API}/approvals", headers=hu)).status_code == 403


async def test_whatsapp_sent_by_hand(client, world):
    org, h = await setup(client)
    lead_id = await add_lead(org, email=None)
    world.ai_answers = [GOOD]
    await runner.run_agent(org, "sadia", trigger="manual", mode="live")
    wa = (await one(select(Message)))[0]
    assert wa.channel == "whatsapp"
    r = await client.post(f"{API}/messages/{wa.id}/sent", headers=h)
    assert r.status_code == 200, r.text
    lead = await get(Lead, lead_id)
    assert lead.stage == "contacted" and lead.delivery_status == "whatsapp sent (by hand)"
    assert (await get(Message, wa.id)).status == "sent"
    assert world.emails == []


# ---------- Imran ----------

async def _approved_lead(client, world, org, h, **kw) -> tuple[int, int]:
    lead_id = await add_lead(org, **kw)
    world.ai_answers.append(GOOD)
    await runner.run_agent(org, "sadia", trigger="manual", mode="live")
    r = await client.post(f"{API}/approvals/{lead_id}/approve", headers=h, json={})
    assert r.status_code == 200, r.text
    email = next(m for m in r.json()["approved"] if m["channel"] == "email")
    return lead_id, email["id"]


async def test_imran_dry_run_and_no_sender(client, world):
    org, h = await setup(client, sender=False)
    lead_id, msg_id = await _approved_lead(client, world, org, h)
    assert "No sender email" in (await dry(org, "imran")).summary
    await runner.run_agent(org, "imran", trigger="manual", mode="live")
    assert world.emails == []
    assert (await get(Message, msg_id)).status == "approved"
    agent_run = (await one(select(AgentRun).order_by(AgentRun.id.desc())))[0]
    assert agent_run.status == "error" and "no sender" in agent_run.error


async def test_imran_sends_approved_email_only(client, world):
    org, h = await setup(client)
    lead_id, msg_id = await _approved_lead(client, world, org, h)
    other = await add_lead(org, "L9", institution_name="Draft Only School", email="d@draft.edu.bd")
    world.ai_answers.append(GOOD)
    await runner.run_agent(org, "sadia", trigger="manual", mode="live")  # a draft nobody approved
    await runner.run_agent(org, "imran", trigger="manual", mode="live")
    assert len(world.emails) == 1
    sent = world.emails[0]["body"]
    assert sent["to"][0]["email"] == "head@sunrise.edu.bd" and sent["sender"]["email"] == "sales@eduvas.com"
    assert "List-Unsubscribe" in sent["headers"] and "unsubscribe" in sent["textContent"]
    assert "<br>" in sent["htmlContent"]
    msg = await get(Message, msg_id)
    assert msg.status == "sent" and msg.provider_id == "<m1@brevo>"
    lead = await get(Lead, lead_id)
    assert lead.stage == "contacted" and lead.sent_at is not None and lead.followup_count == 0
    assert (await get(Lead, other)).stage == "approval"  # its draft was not sent


async def test_imran_daily_cap_and_suppression(client, world):
    org, h = await setup(client, settings={"daily_email_cap": "1"})
    a, ma = await _approved_lead(client, world, org, h)
    b, mb = await _approved_lead(client, world, org, h, ref="L2", institution_name="Two", email="two@x.edu.bd")
    c, mc = await _approved_lead(client, world, org, h, ref="L3", institution_name="Three", email="three@y.edu.bd")
    r = await client.post(f"{API}/suppressions", headers=h, json={"kind": "domain", "value": "y.edu.bd"})
    assert r.status_code == 201
    assert (await get(Message, mc)).status == "cancelled" and (await get(Lead, c)).stage == "lost"
    await runner.run_agent(org, "imran", trigger="manual", mode="live")
    assert len(world.emails) == 1
    await runner.run_agent(org, "imran", trigger="manual", mode="live")
    assert len(world.emails) == 1  # the cap of 1 a day holds
    assert {(await get(Message, ma)).status, (await get(Message, mb)).status} == {"sent", "approved"}


async def test_imran_stops_on_bad_key(client, world):
    org, h = await setup(client)
    _lead_id, msg_id = await _approved_lead(client, world, org, h)
    world.brevo_status = 401
    await runner.run_agent(org, "imran", trigger="manual", mode="live")
    assert (await get(Message, msg_id)).status == "approved"  # kept for the next run


async def test_followups_wait_for_approval_and_stop_on_reply(client, world):
    org, h = await setup(client)
    lead_id, _ = await _approved_lead(client, world, org, h)
    await runner.run_agent(org, "imran", trigger="manual", mode="live")
    assert len(world.emails) == 1
    async with sessionmaker()() as db:  # five days pass
        lead = await db.get(Lead, lead_id)
        lead.sent_at = utcnow() - timedelta(days=5, minutes=1)
        await db.commit()
    await runner.run_agent(org, "imran", trigger="manual", mode="live")
    fu = await one(select(Message).where(Message.kind == "followup"))
    assert len(fu) == 1 and fu[0].status == "draft" and fu[0].step == 1
    assert fu[0].subject == "Re: Eduvas for Sunrise School" and len(world.emails) == 1
    r = await client.get(f"{API}/approvals", headers=h)
    assert r.json()["items"][0]["kind"] == "followup"
    await client.post(f"{API}/approvals/{lead_id}/approve", headers=h, json={})
    await runner.run_agent(org, "imran", trigger="manual", mode="live")
    assert len(world.emails) == 2
    assert (await get(Lead, lead_id)).followup_count == 1
    # follow-up 2 is due five days later, but the lead replies first: it is never prepared
    async with sessionmaker()() as db:
        lead = await db.get(Lead, lead_id)
        lead.sent_at = utcnow() - timedelta(days=6)
        await db.commit()
    world.ai_answers.append({"category": "Not now", "summary": "Maybe next year.", "answer": "", "confidence": 0.9})
    r = await client.post(f"{API}/replies", headers=h, json={"lead_id": lead_id, "channel": "whatsapp",
                                                            "text": "Not this year, thanks"})
    assert r.status_code == 201, r.text
    assert (await get(Lead, lead_id)).stage == "nurture"
    await runner.run_agent(org, "imran", trigger="manual", mode="live")
    assert len(await one(select(Message).where(Message.kind == "followup"))) == 1
    assert len(world.emails) == 2


async def test_followup_auto_sends_without_approval(client, world):
    org, h = await setup(client, settings={"followup_auto": "yes"})
    lead_id, _ = await _approved_lead(client, world, org, h)
    await runner.run_agent(org, "imran", trigger="manual", mode="live")
    async with sessionmaker()() as db:
        (await db.get(Lead, lead_id)).sent_at = utcnow() - timedelta(days=5, minutes=1)
        await db.commit()
    await runner.run_agent(org, "imran", trigger="manual", mode="live")
    assert len(world.emails) == 2 and world.emails[1]["body"]["subject"] == "Re: Eduvas for Sunrise School"


async def test_kill_switch_stops_imran(client, world):
    org, h = await setup(client)
    _lead_id, msg_id = await _approved_lead(client, world, org, h)
    r = await client.post(f"{API}/agents/halt", headers=h, json={"halted": True})
    assert r.status_code == 200
    await runner.run_agent(org, "imran", trigger="manual", mode="live")
    assert world.emails == [] and (await get(Message, msg_id)).status == "approved"


# ---------- Nusrat and the Inbox ----------

async def test_pasted_reply_hot_and_answer(client, world):
    org, h = await setup(client)
    lead_id, _ = await _approved_lead(client, world, org, h)
    await runner.run_agent(org, "imran", trigger="manual", mode="live")
    world.ai_answers.append({"category": "question", "summary": "Asks if it works offline.", "answer":
                             "Yes, attendance works offline. Shall we show you in a 20-minute demo?",
                             "confidence": 0.95, "student_count": "900"})
    r = await client.post(f"{API}/replies", headers=h, json={"lead_id": lead_id, "channel": "whatsapp",
                                                            "text": "Does it work without internet?"})
    assert r.status_code == 201, r.text
    reply = r.json()
    assert reply["category"] == "Question" and reply["hot"] is True and reply["status"] == "read"
    lead = await get(Lead, lead_id)
    assert lead.stage == "replied" and lead.handoff == "yes" and lead.intent_score == 82
    assert lead.student_count == 900
    assert await one(select(Notification).where(Notification.kind == "reply.hot"))
    counts = (await client.get(f"{API}/inbox/counts", headers=h)).json()
    assert counts["open"] == 1 and counts["hot"] == 1

    r = await client.post(f"{API}/replies/{reply['id']}/answer", headers=h,
                          json={"channel": "whatsapp", "text": reply["answer"]})
    assert r.status_code == 200, r.text
    assert r.json()["reply"]["status"] == "handled"
    r = await client.post(f"{API}/replies/{reply['id']}/answer", headers=h,
                          json={"channel": "email", "text": "More details by email."})
    assert r.status_code == 200, r.text
    assert world.emails[-1]["body"]["to"][0]["email"] == "head@sunrise.edu.bd"
    assert (await client.get(f"{API}/inbox/counts", headers=h)).json()["open"] == 0


async def test_unsubscribe_reply_and_manual_category(client, world):
    org, h = await setup(client)
    lead_id = await add_lead(org, stage="contacted")
    world.ai_answers.append({"category": "Interested", "summary": "Wants a demo.", "answer": "", "confidence": 0.9})
    r = await client.post(f"{API}/replies", headers=h, json={"lead_id": lead_id, "text": "Please stop messaging me"})
    rid = r.json()["id"]
    assert (await get(Lead, lead_id)).stage == "replied"
    r = await client.patch(f"{API}/replies/{rid}", headers=h, json={"category": "Unsubscribe"})
    assert r.status_code == 200 and r.json()["category"] == "Unsubscribe"
    lead = await get(Lead, lead_id)
    assert lead.stage == "lost"
    blocked = {(s.kind, s.value) for s in await one(select(Suppression))}
    assert ("email", "head@sunrise.edu.bd") in blocked and ("phone", "8801711000001") in blocked
    assert world.ai_calls == 1  # the correction needed no AI


async def test_mailbox_replies_are_read_without_marking(client, world, monkeypatch):
    org, h = await setup(client)
    lead_id, _ = await _approved_lead(client, world, org, h)
    await runner.run_agent(org, "imran", trigger="manual", mode="live")
    async with sessionmaker()() as db:
        db.add(Integration(org_id=org, kind="imap", secret_enc=encrypt_secret("app-password-123456"),
                           secret_hint="••••3456", config={"username": "sales@eduvas.com"}))
        await db.commit()

    from_lead = (b"From: Karim <head@sunrise.edu.bd>\r\nMessage-ID: <r1@sunrise>\r\nSubject: Re: Result cards\r\n"
                 b"Date: Fri, 04 Dec 2026 10:00:00 +0600\r\nContent-Type: text/plain; charset=utf-8\r\n\r\n"
                 b"Yes, we are interested. Call me.\r\n\r\nOn Thu, Dec 3, 2026 Rahim wrote:\r\n> old text\r\n")
    stranger = b"From: someone@else.com\r\nMessage-ID: <x1@else>\r\nSubject: Hi\r\n\r\nPrivate mail\r\n"
    seen_cmds: list[str] = []

    class FakeImap:
        def __init__(self, host, port, timeout=None):
            assert host == "imap.gmail.com" and port == 993

        def login(self, user, password):
            assert password == "app-password-123456"

        def select(self, box, readonly=False):
            assert readonly is True
            return "OK", [b"2"]

        def uid(self, cmd, *args):
            seen_cmds.append(" ".join(str(a) for a in (cmd, *args)))
            if cmd == "search":
                return "OK", [b"1 2"]
            if "HEADER.FIELDS" in args[-1]:
                return "OK", [(b"1 (UID 1 BODY[HEADER.FIELDS (FROM MESSAGE-ID)] {60}", from_lead.split(b"Subject")[0]),
                              b")", (b"2 (UID 2 BODY[HEADER.FIELDS (FROM MESSAGE-ID)] {40}", stranger.split(b"Subject")[0]),
                              b")"]
            assert args[0] == b"1" and args[1] == "(BODY.PEEK[])"  # only the lead's mail is opened
            return "OK", [(b"1 (UID 1 BODY[] {200}", from_lead), b")"]

        def logout(self):
            pass

    monkeypatch.setattr(mailbox, "IMAP_CLASS", FakeImap)
    world.ai_answers.append({"category": "Interested", "summary": "Wants a call.", "answer": "", "confidence": 0.9})
    await runner.run_agent(org, "nusrat", trigger="manual", mode="live")
    replies = await one(select(Reply))
    assert len(replies) == 1 and replies[0].text == "Yes, we are interested. Call me."
    assert replies[0].category == "Interested" and replies[0].external_id == "<r1@sunrise>"
    assert all("PEEK" in c for c in seen_cmds if c.startswith("fetch"))
    assert world.telegram and "Sunrise School" in world.telegram[0]
    await runner.run_agent(org, "nusrat", trigger="manual", mode="live")  # the same mail is not read twice
    assert len(await one(select(Reply))) == 1


async def test_nusrat_dry_run(client, world):
    org, _ = await setup(client)
    lead_id = await add_lead(org, stage="contacted")
    async with sessionmaker()() as db:
        db.add(Reply(org_id=org, lead_id=lead_id, channel="whatsapp", text="ok", status="new"))
        await db.commit()
    run = await dry(org, "nusrat")
    assert world.ai_calls == 0 and run.plan["replies"][0]["name"] == "Sunrise School"
    assert (await one(select(Reply)))[0].status == "new"


# ---------- Arif ----------

GUIDE = {"summary": "A mid-size school, results on paper.", "angle": "Result cards in one click",
         "best_channel": "WhatsApp", "channel_reason": "They answer WhatsApp.", "talking_points": ["a", "b", "c"],
         "questions": ["How long do result cards take?"], "objections": [{"objection": "Too costly", "answer": "x"}],
         "next_step": "Send the WhatsApp message.", "avoid": ["Talking price first"]}


async def test_arif_guides(client, world):
    org, h = await setup(client)
    lead_id = await add_lead(org)
    await add_lead(org, "L2", stage="cold")
    run = await dry(org, "arif")
    assert world.ai_calls == 0 and run.plan["estimate_usd"] > 0 and len(run.plan["leads"]) == 1
    world.ai_answers.append(GUIDE)
    await runner.run_agent(org, "arif", trigger="manual", mode="live")
    guides = await one(select(LeadGuide))
    assert len(guides) == 1 and guides[0].lead_id == lead_id and guides[0].content["best_channel"] == "whatsapp"
    world.ai_answers.append({**GUIDE, "angle": "Fees"})
    r = await client.post(f"{API}/leads/{lead_id}/guide", headers=h)
    assert r.status_code == 200 and r.json()["content"]["angle"] == "Fees"
    r = await client.get(f"{API}/leads/{lead_id}/outreach", headers=h)
    assert r.status_code == 200 and r.json()["guide"]["content"]["angle"] == "Fees"


# ---------- Sequences, templates, the do-not-contact list ----------

async def test_sequences_settings_and_templates(client, world):
    org, h = await setup(client)
    r = await client.get(f"{API}/sequences", headers=h)
    assert r.status_code == 200
    data = r.json()
    assert [s["day"] for s in data["steps"]] == [0, 5, 10] and data["sender"]["email_set"] is True
    r = await client.put(f"{API}/sequences", headers=h, json={"settings": {"followup_days": "3, 7, 14",
                                                                          "max_followups": "3", "daily_email_cap": "20"}})
    assert r.status_code == 200, r.text
    assert [s["day"] for s in r.json()["steps"]] == [0, 3, 7, 14]  # step 3 has no template of its own: n8n used any follow-up
    for bad in ({"followup_days": "7,3"}, {"send_hours": "18-9"}, {"auto_send": "maybe"}, {"secret_key": "x"}):
        assert (await client.put(f"{API}/sequences", headers=h, json={"settings": bad})).status_code == 422
    t = data["templates"][1]
    r = await client.put(f"{API}/templates/{t['id']}", headers=h, json={"body": "New body {{name}}"})
    assert r.status_code == 200 and r.json()["version"] == 2
    hs = await login(client, "sup@x.com")
    assert (await client.get(f"{API}/sequences", headers=hs)).status_code == 200
    hu = await login(client, "u1@x.com")
    assert (await client.put(f"{API}/sequences", headers=hu, json={"settings": {}})).status_code == 403


async def test_unsubscribe_link(client, world):
    org, h = await setup(client)
    lead_id = await add_lead(org, stage="approval")
    async with sessionmaker()() as db:
        db.add(Message(org_id=org, lead_id=lead_id, channel="email", status="approved", to_addr="head@sunrise.edu.bd",
                       subject="s", body="b", approved_at=utcnow()))
        await db.commit()
    token = outreach.unsubscribe_token(org, "head@sunrise.edu.bd")
    r = await client.get(f"{API}/u/{token}")
    assert r.status_code == 200 and "Unsubscribe" in r.text
    assert await one(select(Suppression)) == []  # opening the link only asks
    r = await client.post(f"{API}/u/{token}")
    assert r.status_code == 200 and "will not get emails" in r.text
    assert (await one(select(Suppression)))[0].reason == "unsubscribe"
    assert (await one(select(Message)))[0].status == "cancelled"
    assert (await get(Lead, lead_id)).stage == "lost"
    assert "not valid" in (await client.post(f"{API}/u/{token[:-2]}xx")).text


async def test_other_company_cannot_touch(client, world):
    org, h = await setup(client)
    lead_id = await add_lead(org)
    other = await make_org("other", "Other")
    await make_user(other, "boss@other.com", "admin", owner=False)
    ho = await login(client, "boss@other.com")
    for method, url, body in (("post", f"/approvals/{lead_id}/approve", {}), ("get", f"/leads/{lead_id}/outreach", None),
                              ("post", "/replies", {"lead_id": lead_id, "text": "x"}),
                              ("post", f"/leads/{lead_id}/guide", None)):
        r = await client.request(method.upper(), f"{API}{url}", headers=ho, json=body)
        assert r.status_code == 404, (url, r.status_code)
    async with sessionmaker()() as db:
        assert await db.scalar(select(func.count()).select_from(Organization)) == 2
