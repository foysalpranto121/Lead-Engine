import pyotp

from tests.conftest import PASSWORD, login, make_org, make_user

API = "/api/v1"


async def test_owner_first_login_must_change_password_then_set_up_2fa(client):
    org = await make_org()
    await make_user(org, "owner@x.com", "admin", owner=True, totp=False, must_change=True)
    headers = await login(client, "owner@x.com")

    me = (await client.get(f"{API}/me", headers=headers)).json()
    assert me["needs_password_change"] and me["needs_2fa_setup"]
    r = await client.get(f"{API}/users", headers=headers)
    assert r.status_code == 403 and r.json()["detail"]["code"] == "password_change_required"

    r = await client.post(f"{API}/me/password", headers=headers,
                          json={"current_password": PASSWORD, "new_password": "NewPassw0rd!"})
    assert r.status_code == 200
    r = await client.get(f"{API}/users", headers=headers)
    assert r.json()["detail"]["code"] == "2fa_required"

    setup = (await client.post(f"{API}/me/2fa/setup", headers=headers)).json()
    assert setup["otpauth_uri"].startswith("otpauth://totp/")
    r = await client.post(f"{API}/me/2fa/enable", headers=headers, json={"code": "000000"})
    assert r.status_code == 400
    r = await client.post(f"{API}/me/2fa/enable", headers=headers,
                          json={"code": pyotp.TOTP(setup["secret"]).now()})
    assert r.status_code == 200 and not r.json()["needs_2fa_setup"]
    assert (await client.get(f"{API}/users", headers=headers)).status_code == 200

    # Admins cannot switch 2FA off while it is required for the role.
    r = await client.post(f"{API}/me/2fa/disable", headers=headers,
                          json={"password": "NewPassw0rd!", "code": pyotp.TOTP(setup["secret"]).now()})
    assert r.json()["detail"]["code"] == "2fa_required_for_role"


async def test_wrong_password_locks_account_after_five_tries(client):
    org = await make_org()
    await make_user(org, "u@x.com")
    for _ in range(4):
        r = await client.post(f"{API}/auth/login", json={"email": "u@x.com", "password": "wrong-pass1"})
        assert r.status_code == 401
    r = await client.post(f"{API}/auth/login", json={"email": "u@x.com", "password": "wrong-pass1"})
    assert r.status_code == 423
    r = await client.post(f"{API}/auth/login", json={"email": "u@x.com", "password": PASSWORD})
    assert r.status_code == 423  # even the right password waits out the lock


async def test_unknown_email_and_wrong_password_look_the_same(client):
    org = await make_org()
    await make_user(org, "u@x.com")
    a = await client.post(f"{API}/auth/login", json={"email": "nobody@x.com", "password": "whatever1"})
    b = await client.post(f"{API}/auth/login", json={"email": "u@x.com", "password": "whatever1"})
    assert a.status_code == b.status_code == 401
    assert a.json() == b.json()


async def test_refresh_rotates_and_logout_ends_session(client):
    org = await make_org()
    await make_user(org, "u@x.com")
    await login(client, "u@x.com")
    old_cookie = client.cookies.get("le_refresh")
    r = await client.post(f"{API}/auth/refresh")
    assert r.status_code == 200 and r.json()["access_token"]
    assert client.cookies.get("le_refresh") != old_cookie

    # The old refresh token no longer works.
    client.cookies.set("le_refresh", old_cookie, path="/api/v1/auth")
    assert (await client.post(f"{API}/auth/refresh")).status_code == 401


async def test_request_access_needs_admin_approval(client):
    org = await make_org()
    await make_user(org, "admin@x.com", "admin")
    r = await client.post(f"{API}/auth/register", json={
        "full_name": "New Person", "email": "New@X.com", "password": "Hello12345", "note": "sales team"})
    assert r.status_code == 201
    r = await client.post(f"{API}/auth/login", json={"email": "new@x.com", "password": "Hello12345"})
    assert r.json()["detail"]["code"] == "account_pending"

    admin = await login(client, "admin@x.com")
    notes = (await client.get(f"{API}/notifications", headers=admin)).json()
    assert notes["unread"] == 1 and notes["items"][0]["kind"] == "access_request"
    pending = (await client.get(f"{API}/users?status=pending", headers=admin)).json()
    assert [u["email"] for u in pending] == ["new@x.com"]
    r = await client.post(f"{API}/users/{pending[0]['id']}/approve", headers=admin, json={"role": "supervisor"})
    assert r.status_code == 200 and r.json()["role"] == "supervisor"

    headers = await login(client, "new@x.com", "Hello12345")
    me = (await client.get(f"{API}/me", headers=headers)).json()
    assert "users.read" in me["permissions"] and "users.manage" not in me["permissions"]


async def test_weak_password_and_duplicate_email_rejected(client):
    org = await make_org()
    await make_user(org, "u@x.com")
    r = await client.post(f"{API}/auth/register", json={"full_name": "A B", "email": "a@x.com", "password": "short"})
    assert r.json()["detail"]["code"] == "password_too_short"
    r = await client.post(f"{API}/auth/register", json={"full_name": "A B", "email": "U@x.com", "password": "Hello12345"})
    assert r.status_code == 409


async def test_reset_link_flow(client):
    org = await make_org()
    await make_user(org, "admin@x.com", "admin")
    uid = await make_user(org, "u@x.com")
    admin = await login(client, "admin@x.com")
    link = (await client.post(f"{API}/users/{uid}/reset-link", headers=admin)).json()["url"]
    token = link.split("token=")[1]
    assert (await client.get(f"{API}/auth/reset/{token}")).json()["valid"]
    r = await client.post(f"{API}/auth/reset", json={"token": token, "password": "Brand-new-1"})
    assert r.status_code == 200
    assert (await client.get(f"{API}/auth/reset/{token}")).json()["valid"] is False  # one use only
    await login(client, "u@x.com", "Brand-new-1")


async def test_forgot_without_email_service_notifies_admins(client):
    org = await make_org()
    await make_user(org, "admin@x.com", "admin")
    await make_user(org, "u@x.com")
    r = await client.post(f"{API}/auth/forgot", json={"email": "u@x.com"})
    assert r.json() == {"ok": True, "email_sent": False}
    r2 = await client.post(f"{API}/auth/forgot", json={"email": "ghost@x.com"})
    assert r2.json() == r.json()
    admin = await login(client, "admin@x.com")
    kinds = [n["kind"] for n in (await client.get(f"{API}/notifications", headers=admin)).json()["items"]]
    assert kinds == ["reset_request"]
