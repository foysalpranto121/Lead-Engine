"""Recovery commands run on the server when nobody can sign in (lost phone, forgotten password)."""

import re

import pytest
from sqlalchemy import select

from app.cli import reset_2fa, reset_password
from app.db.models import AuditLog
from app.db.session import sessionmaker
from tests.conftest import PASSWORD, login, make_org, make_user

API = "/api/v1"


async def test_reset_2fa_for_a_lost_phone(client, capsys):
    org = await make_org()
    await make_user(org, "boss@x.com", "admin", owner=True)  # has 2FA
    old = await login(client, "boss@x.com")

    await reset_2fa("Boss@x.com")
    assert "2FA is off" in capsys.readouterr().out

    # Every device is signed out, the lost phone's session included.
    assert (await client.get(f"{API}/me", headers=old)).status_code == 401

    # The password alone gets in now, straight to setting 2FA up again.
    r = await client.post(f"{API}/auth/login", json={"email": "boss@x.com", "password": PASSWORD})
    assert r.json()["mfa_required"] is False
    auth = {"Authorization": f"Bearer {r.json()['access_token']}"}
    me = (await client.get(f"{API}/me", headers=auth)).json()
    assert me["needs_2fa_setup"] is True
    assert (await client.get(f"{API}/users", headers=auth)).status_code == 403  # nothing else until then

    async with sessionmaker()() as db:
        row = await db.scalar(select(AuditLog).where(AuditLog.action == "user.cli_reset_2fa"))
    assert row.user_id is None and row.after["signed_out"] == 1  # done by the system, not by the user


async def test_reset_password_signs_out_and_forces_a_new_password(client, capsys):
    org = await make_org()
    await make_user(org, "u@x.com")
    old = await login(client, "u@x.com")

    await reset_password("u@x.com")
    temp = re.search(r"temporary password for u@x.com: (\S+)", capsys.readouterr().out).group(1)

    assert (await client.get(f"{API}/me", headers=old)).status_code == 401
    auth = await login(client, "u@x.com", temp)
    assert (await client.get(f"{API}/me", headers=auth)).json()["needs_password_change"] is True


async def test_reset_unknown_email_stops_with_a_message():
    with pytest.raises(SystemExit, match="no user"):
        await reset_2fa("nobody@x.com")
