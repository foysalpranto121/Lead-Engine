"""Devices (sessions): the refresh cookie only travels to /api/v1/auth, so the current device
is known from the access token's session id, never from the cookie."""

import httpx

from app.main import app
from tests.conftest import PASSWORD, login, make_org, make_user

API = "/api/v1"


def other_device() -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")


async def test_password_change_keeps_this_device_and_signs_out_others(client):
    org = await make_org()
    await make_user(org, "u@x.com")
    async with other_device() as phone:
        phone_auth = await login(phone, "u@x.com")
        laptop_auth = await login(client, "u@x.com")

        r = await client.post(
            f"{API}/me/password",
            json={"current_password": PASSWORD, "new_password": "Brand-new-pass-9"},
            headers=laptop_auth,
        )
        assert r.status_code == 200, r.text

        # This device stays signed in, now and after a page reload (refresh).
        assert (await client.get(f"{API}/me", headers=laptop_auth)).status_code == 200
        assert (await client.post(f"{API}/auth/refresh")).status_code == 200

        # The other device is out at once: its access token and its refresh cookie both stop working.
        assert (await phone.get(f"{API}/me", headers=phone_auth)).status_code == 401
        assert (await phone.post(f"{API}/auth/refresh")).status_code == 401


async def test_sessions_list_marks_this_device_and_revoke_others(client):
    org = await make_org()
    await make_user(org, "u@x.com")
    async with other_device() as phone:
        phone_auth = await login(phone, "u@x.com")
        auth = await login(client, "u@x.com")

        rows = (await client.get(f"{API}/me/sessions", headers=auth)).json()
        assert len(rows) == 2
        assert [r["current"] for r in rows].count(True) == 1

        r = await client.post(f"{API}/me/sessions/revoke-others", headers=auth)
        assert r.json() == {"revoked": 1}
        assert (await phone.get(f"{API}/me", headers=phone_auth)).status_code == 401
        assert (await client.get(f"{API}/me", headers=auth)).status_code == 200


async def test_signing_one_device_out_cuts_its_access_token(client):
    org = await make_org()
    await make_user(org, "u@x.com")
    async with other_device() as phone:
        phone_auth = await login(phone, "u@x.com")
        auth = await login(client, "u@x.com")
        phone_row = next(r for r in (await client.get(f"{API}/me/sessions", headers=auth)).json() if not r["current"])

        assert (await client.delete(f"{API}/me/sessions/{phone_row['id']}", headers=auth)).status_code == 204
        assert (await phone.get(f"{API}/me", headers=phone_auth)).status_code == 401


async def test_logout_cuts_the_access_token_too(client):
    org = await make_org()
    await make_user(org, "u@x.com")
    auth = await login(client, "u@x.com")
    assert (await client.post(f"{API}/auth/logout")).status_code == 204
    assert (await client.get(f"{API}/me", headers=auth)).status_code == 401
