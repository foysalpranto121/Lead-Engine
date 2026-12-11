"""Phase 6 security checks: every route needs a login except a short public list; another company's ids look like
nothing; a plain user cannot approve, configure, run the lab or read proposals; public pages leak nothing."""

import httpx
import pytest
from fastapi.routing import APIRoute
from sqlalchemy import select

from app.agents import runner
from app.core.timeutil import utcnow
from app.db.models import Call, Message, Proposal, Reply, Report, Suppression
from app.db.session import sessionmaker
from app.main import app
from app.services import outreach
from tests.conftest import login, make_org, make_user
from tests.test_outreach import World, add_lead, one, setup

API = "/api/v1"
PUBLIC = {
    "GET /auth/reset/{token}", "GET /health", "GET /meta", "GET /u/{token}", "POST /auth/forgot", "POST /auth/login",
    "POST /auth/login/mfa", "POST /auth/logout", "POST /auth/refresh", "POST /auth/register", "POST /auth/reset",
    "POST /u/{token}", "POST /webhooks/form/{org_slug}",
}


@pytest.fixture
def world(monkeypatch):
    w = World()
    monkeypatch.setattr(runner, "TRANSPORT", httpx.MockTransport(w))
    monkeypatch.setattr(outreach, "in_send_window", lambda rules, now=None, country=None: True)
    return w


def _routes():
    for r in app.routes:
        router = getattr(r, "original_router", None)
        for rt in (router.routes if router is not None else [r]):
            if isinstance(rt, APIRoute):
                yield rt


def _deps(dep, out):
    for d in dep.dependencies:
        out.add(getattr(d.call, "__qualname__", str(d.call)))
        _deps(d, out)
    return out


def test_only_known_routes_are_public():
    public = set()
    for rt in _routes():
        names = _deps(rt.dependant, set())
        if not any("get_current_user" in n or "get_active_user" in n for n in names):
            public |= {f"{m} {rt.path}" for m in rt.methods}
    assert public == PUBLIC


async def _two_companies(client):
    org, h = await setup(client)
    lead_id = await add_lead(org)
    async with sessionmaker()() as db:
        msg = Message(org_id=org, lead_id=lead_id, channel="whatsapp", status="held", to_addr="8801711000001", body="x")
        reply = Reply(org_id=org, lead_id=lead_id, channel="whatsapp", text="hello", status="read")
        call = Call(org_id=org, ref="L1-x", lead_id=lead_id, phone="8801711000001")
        prop = Proposal(org_id=org, agent="nadia", kind="source_add", title="t",
                        payload={"type": "maps_query", "value": "school in Bogura"})
        rep = Report(org_id=org, period_start=utcnow(), period_end=utcnow())
        sup = Suppression(org_id=org, kind="email", value="x@y.com")
        db.add_all([msg, reply, call, prop, rep, sup])
        await db.commit()
        ids = {"lead": lead_id, "msg": msg.id, "reply": reply.id, "call": call.id, "prop": prop.id, "report": rep.id,
               "sup": sup.id}
    other = await make_org("other", "Other")
    await make_user(other, "boss@other.com", "admin")
    return org, h, ids, await login(client, "boss@other.com")


async def test_another_company_sees_nothing(client, world):
    _org, _h, ids, ho = await _two_companies(client)
    checks = [
        ("GET", f"/leads/{ids['lead']}/outreach", None), ("POST", f"/leads/{ids['lead']}/guide", None),
        ("POST", f"/leads/{ids['lead']}/write", {}), ("POST", f"/leads/{ids['lead']}/whatsapp", {"text": "x"}),
        ("POST", f"/approvals/{ids['lead']}/approve", {}), ("POST", f"/approvals/{ids['lead']}/skip", {}),
        ("PATCH", f"/messages/{ids['msg']}", {"body": "x"}), ("POST", f"/messages/{ids['msg']}/sent", None),
        ("POST", f"/messages/{ids['msg']}/opened", None), ("POST", f"/messages/{ids['msg']}/cancel", None),
        ("POST", f"/replies/{ids['reply']}/read", None), ("PATCH", f"/replies/{ids['reply']}", {"answer": "x"}),
        ("POST", f"/replies/{ids['reply']}/handled", {"handled": True}),
        ("POST", f"/replies/{ids['reply']}/answer", {"channel": "whatsapp", "text": "x"}),
        ("POST", "/replies", {"lead_id": ids["lead"], "text": "x"}),
        ("PATCH", f"/calls/{ids['call']}", {"outcome": "no_answer"}), ("POST", "/calls", {"lead_id": ids["lead"]}),
        ("POST", f"/proposals/{ids['prop']}/approve", None), ("POST", f"/proposals/{ids['prop']}/dismiss", None),
        ("GET", f"/reports/{ids['report']}", None), ("DELETE", f"/suppressions/{ids['sup']}", None),
        ("POST", "/lab/run", {"task": "write", "lead_id": ids["lead"], "models": ["x/y"]}),
    ]
    for method, url, body in checks:
        r = await client.request(method, f"{API}{url}", headers=ho, json=body)
        assert r.status_code == 404, (method, url, r.status_code, r.text[:100])
    for url in ("/approvals", "/inbox", "/whatsapp", "/calls/today", "/proposals", "/reports", "/suppressions"):
        r = await client.get(f"{API}{url}", headers=ho)
        assert r.status_code == 200, url
        data = r.json()
        rows = data.get("items", data.get("calls", data.get("ready"))) if isinstance(data, dict) else data
        assert not rows, (url, rows)
    async with sessionmaker()() as db:  # nothing of the first company changed
        assert (await db.get(Message, ids["msg"])).status == "held"
        assert (await db.get(Proposal, ids["prop"])).status == "open"


async def test_a_plain_user_cannot_steer(client, world):
    org, h, ids, _ho = await _two_companies(client)
    hu = await login(client, "u1@x.com")
    for method, url, body in (
        ("GET", "/approvals", None), ("POST", f"/approvals/{ids['lead']}/approve", {}),
        ("PUT", "/sequences", {"settings": {}}), ("POST", "/suppressions", {"kind": "email", "value": "a@b.com"}),
        ("DELETE", f"/suppressions/{ids['sup']}", None), ("GET", "/proposals", None),
        ("POST", f"/proposals/{ids['prop']}/approve", None),
        ("POST", "/lab/run", {"task": "write", "lead_id": ids["lead"], "models": ["x/y"]}),
        ("POST", "/agents/sadia/run", {"mode": "live"}), ("PATCH", "/agents/imran", {"mode": "live"}),
        ("POST", "/agents/halt", {"halted": True}), ("PUT", "/models", {"profile": "quality"}),
    ):
        r = await client.request(method, f"{API}{url}", headers=hu, json=body)
        assert r.status_code == 403, (method, url, r.status_code)
    # a plain user sees only their own leads: someone else's lead looks like nothing
    assert (await client.get(f"{API}/leads/{ids['lead']}/outreach", headers=hu)).status_code == 404


async def test_public_pages_leak_nothing(client, world):
    org, h = await setup(client)
    token = outreach.unsubscribe_token(org, "a@b.com")
    forged = outreach.unsubscribe_token(org + 1, "a@b.com").split(".")[0] + "." + token.split(".")[1]
    r = await client.post(f"{API}/u/{forged}")
    assert "not valid" in r.text
    assert await one(select(Suppression)) == []
    page = await client.get(f"{API}/u/{token}")
    assert "<script" not in page.text and page.headers["x-frame-options"] == "DENY"
    evil = outreach.unsubscribe_token(org, "<script>alert(1)</script>@x.com")
    assert "<script>alert" not in (await client.get(f"{API}/u/{evil}")).text


async def test_email_html_is_escaped():
    html = outreach.email_html("<img src=x onerror=alert(1)>\nHi", "en", None)
    assert "<img" not in html and "&lt;img" in html
