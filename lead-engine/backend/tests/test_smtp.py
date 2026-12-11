"""Sending from the company's own mailbox (SMTP, a Gmail app password) instead of Brevo."""

import smtplib

import httpx
import pytest
from sqlalchemy import select

from app.agents import runner
from app.core.security import encrypt_secret
from app.db.models import AgentRun, Integration, Message
from app.db.session import sessionmaker
from app.services import outreach, smtp_send
from tests.test_outreach import GOOD, World, add_lead, setup

API = "/api/v1"


class FakeSmtp:
    sent: list = []
    logins: list = []
    refuse_login = False

    def __init__(self, host, port, timeout=None, context=None):
        self.host, self.port = host, port

    def login(self, user, password):
        if FakeSmtp.refuse_login:
            raise smtplib.SMTPAuthenticationError(535, b"5.7.8 Username and Password not accepted")
        FakeSmtp.logins.append((self.host, self.port, user, password))

    def send_message(self, msg):
        FakeSmtp.sent.append(msg)

    def noop(self):
        return (250, b"OK")

    def quit(self):
        pass


@pytest.fixture
def world(monkeypatch):
    w = World()
    monkeypatch.setattr(runner, "TRANSPORT", httpx.MockTransport(w))
    monkeypatch.setattr(outreach, "in_send_window", lambda rules, now=None, country=None: True)
    monkeypatch.setattr(smtp_send, "SMTP_SSL_CLASS", FakeSmtp)
    FakeSmtp.sent, FakeSmtp.logins, FakeSmtp.refuse_login = [], [], False
    return w


async def _own_mailbox(org: int) -> None:
    async with sessionmaker()() as db:
        db.add(Integration(org_id=org, kind="smtp", secret_enc=encrypt_secret("abcd efgh ijkl mnop"),
                           secret_hint="••••mnop", status="ok",
                           config={"username": "Foysal@Daffodil.example", "sender_name": "Foysal from Eduvas",
                                   "reply_to": "replies@daffodil.example"}))
        await db.commit()


async def _approved_email(client, world, org, h) -> int:
    lead_id = await add_lead(org)
    world.ai_answers.append(GOOD)
    await runner.run_agent(org, "sadia", trigger="manual", mode="live")
    r = await client.post(f"{API}/approvals/{lead_id}/approve", headers=h, json={})
    assert r.status_code == 200, r.text
    async with sessionmaker()() as db:
        return (await db.scalars(select(Message.id).where(Message.org_id == org, Message.channel == "email"))).one()


async def test_imran_sends_from_the_own_mailbox_not_brevo(client, world):
    org, h = await setup(client)  # Brevo is set up too: the own mailbox wins
    await _own_mailbox(org)
    seq = (await client.get(f"{API}/sequences", headers=h)).json()
    assert seq["sender"]["source"] == "smtp" and seq["sender"]["name"] == "Foysal from Eduvas"
    msg_id = await _approved_email(client, world, org, h)
    await runner.run_agent(org, "imran", trigger="manual", mode="live")

    assert world.emails == []  # nothing went through Brevo
    assert FakeSmtp.logins == [("smtp.gmail.com", 465, "foysal@daffodil.example", "abcdefghijklmnop")]
    (mail,) = FakeSmtp.sent
    assert mail["From"] == "Foysal from Eduvas <foysal@daffodil.example>"
    assert mail["To"].endswith("<head@sunrise.edu.bd>") and mail["Reply-To"] == "replies@daffodil.example"
    assert "unsubscribe" in mail["List-Unsubscribe"]
    assert mail.get_body(("plain",)) is not None and mail.get_body(("html",)) is not None
    async with sessionmaker()() as db:
        m = await db.get(Message, msg_id)
    assert m.status == "sent" and m.provider_id == mail["Message-ID"]


async def test_a_refused_app_password_stops_the_run_and_keeps_the_email(client, world):
    org, h = await setup(client)
    await _own_mailbox(org)
    msg_id = await _approved_email(client, world, org, h)
    FakeSmtp.refuse_login = True
    await runner.run_agent(org, "imran", trigger="manual", mode="live")
    async with sessionmaker()() as db:
        m = await db.get(Message, msg_id)
        run = (await db.scalars(select(AgentRun).where(AgentRun.agent == "imran").order_by(AgentRun.id.desc()))).first()
    assert m.status == "approved" and "app password" in run.error  # it waits; nothing is marked failed


async def test_the_key_test_signs_in_and_sends_nothing(client, world):
    org, h = await setup(client)
    r = await client.put(f"{API}/integrations/smtp", headers=h, json={
        "secret": "abcd efgh ijkl mnop", "config": {"username": "foysal@daffodil.example", "sender_name": "Foysal"}})
    assert r.status_code == 200, r.text
    r = await client.post(f"{API}/integrations/smtp/test", headers=h)
    assert r.status_code == 200 and r.json()["status"] == "ok", r.text
    assert FakeSmtp.sent == [] and FakeSmtp.logins[-1][2] == "foysal@daffodil.example"
    FakeSmtp.refuse_login = True
    r = await client.post(f"{API}/integrations/smtp/test", headers=h)
    assert r.json()["status"] == "error" and "abcdefghijklmnop" not in r.text
