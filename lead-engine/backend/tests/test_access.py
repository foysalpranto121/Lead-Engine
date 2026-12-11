"""Roles, owner protection and company (tenant) isolation."""

from tests.conftest import login, make_org, make_user

API = "/api/v1"


async def test_user_role_cannot_manage(client):
    org = await make_org()
    await make_user(org, "u@x.com")
    headers = await login(client, "u@x.com")
    assert (await client.get(f"{API}/users", headers=headers)).status_code == 403
    assert (await client.get(f"{API}/integrations", headers=headers)).status_code == 403
    assert (await client.patch(f"{API}/org", headers=headers, json={"name": "Hack"})).status_code == 403
    assert (await client.get(f"{API}/org", headers=headers)).status_code == 200


async def test_supervisor_sees_only_own_team(client):
    org = await make_org()
    sup = await make_user(org, "sup@x.com", "supervisor")
    await make_user(org, "mine@x.com", supervisor_id=sup)
    await make_user(org, "other@x.com")
    headers = await login(client, "sup@x.com")
    emails = sorted(u["email"] for u in (await client.get(f"{API}/users", headers=headers)).json())
    assert emails == ["mine@x.com", "sup@x.com"]
    r = await client.post(f"{API}/users/1/approve", headers=headers, json={"role": "user"})
    assert r.status_code == 403


async def test_owner_and_self_are_protected(client):
    org = await make_org()
    owner = await make_user(org, "owner@x.com", "admin", owner=True)
    admin = await make_user(org, "admin@x.com", "admin")
    headers = await login(client, "admin@x.com")
    r = await client.post(f"{API}/users/{owner}/deactivate", headers=headers)
    assert r.json()["detail"]["code"] == "owner_protected"
    r = await client.patch(f"{API}/users/{owner}", headers=headers, json={"role": "user"})
    assert r.json()["detail"]["code"] == "owner_protected"
    r = await client.patch(f"{API}/users/{admin}", headers=headers, json={"role": "user"})
    assert r.json()["detail"]["code"] == "cannot_change_self"


async def test_deactivated_user_is_signed_out(client):
    org = await make_org()
    await make_user(org, "admin@x.com", "admin")
    uid = await make_user(org, "u@x.com")
    user_headers = await login(client, "u@x.com")
    user_cookie = client.cookies.get("le_refresh")
    admin = await login(client, "admin@x.com")
    assert (await client.post(f"{API}/users/{uid}/deactivate", headers=admin)).status_code == 200
    # Their still-unexpired access token stops working at once, and so does their refresh cookie.
    assert (await client.get(f"{API}/me", headers=user_headers)).status_code == 401
    client.cookies.set("le_refresh", user_cookie, path="/api/v1/auth")
    assert (await client.post(f"{API}/auth/refresh")).status_code == 401


async def test_companies_cannot_see_each_other(client):
    a = await make_org("eduvas", "Eduvas")
    b = await make_org("other", "Other Co")
    await make_user(a, "admin-a@x.com", "admin")
    pending_a = await make_user(a, "pending@x.com", status="pending")
    await make_user(b, "admin-b@x.com", "admin")

    headers_b = await login(client, "admin-b@x.com")
    emails = [u["email"] for u in (await client.get(f"{API}/users", headers=headers_b)).json()]
    assert emails == ["admin-b@x.com"]
    r = await client.post(f"{API}/users/{pending_a}/approve", headers=headers_b, json={"role": "admin"})
    assert r.status_code == 404
    r = await client.post(f"{API}/users/{pending_a}/reset-link", headers=headers_b)
    assert r.status_code == 404

    headers_a = await login(client, "admin-a@x.com")
    await client.put(f"{API}/integrations/openrouter", headers=headers_a, json={"secret": "sk-or-v1-aaaaaaaaaaaa1234"})
    rows_b = (await client.get(f"{API}/integrations", headers=headers_b)).json()
    assert not any(r["configured"] for r in rows_b)
    audit_b = (await client.get(f"{API}/audit", headers=headers_b)).json()
    assert all(entry["user_name"] != "Admin-A" for entry in audit_b)


async def test_integration_secret_is_encrypted_and_masked(client):
    org = await make_org()
    await make_user(org, "admin@x.com", "admin")
    await make_user(org, "sup@x.com", "supervisor")
    admin = await login(client, "admin@x.com")
    secret = "sk-or-v1-0123456789abcdefXYZ9"
    r = await client.put(f"{API}/integrations/openrouter", headers=admin, json={"secret": secret})
    assert r.status_code == 200
    body = r.json()
    assert body["configured"] and body["secret_hint"] == "••••XYZ9" and secret not in r.text

    sup = await login(client, "sup@x.com")
    listing = await client.get(f"{API}/integrations", headers=sup)
    assert listing.status_code == 200 and secret not in listing.text
    assert (await client.put(f"{API}/integrations/openrouter", headers=sup, json={"secret": "x" * 20})).status_code == 403

    audit_rows = (await client.get(f"{API}/audit?action=integration", headers=admin)).text
    assert secret not in audit_rows

    from sqlalchemy import select

    from app.db.models import Integration
    from app.db.session import sessionmaker

    async with sessionmaker()() as db:
        row = await db.scalar(select(Integration))
        assert secret not in row.secret_enc


async def test_brevo_config_fields_are_filtered(client):
    org = await make_org()
    await make_user(org, "admin@x.com", "admin")
    admin = await login(client, "admin@x.com")
    r = await client.put(f"{API}/integrations/brevo", headers=admin, json={
        "secret": "xkeysib-0123456789abcdef", "config": {"sender_email": " a@b.com ", "evil": "x"}})
    assert r.json()["config"] == {"sender_email": "a@b.com"}
    assert (await client.put(f"{API}/integrations/gmail", headers=admin, json={"secret": "x" * 20})).status_code == 404
    r = await client.put(f"{API}/integrations/imap", headers=admin, json={
        "secret": "app-password-0123", "config": {"username": "sales@x.com", "host": "imap.x.com", "evil": "y"}})
    assert r.json()["config"] == {"username": "sales@x.com", "host": "imap.x.com"}
