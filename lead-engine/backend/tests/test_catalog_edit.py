"""Sources, pipeline rules and decision-maker roles can be edited (by those who configure the agents), safely."""

from sqlalchemy import select

from app.db.models import DmRole, Setting, Source
from app.db.session import sessionmaker
from tests.conftest import login
from tests.test_outreach import one, setup

API = "/api/v1"


async def test_sources_rules_and_roles(client):
    org, h = await setup(client, settings={"need_min": "25", "hunter_enabled": "yes", "company_info": "Eduvas, Dhaka",
                                           "openrouter_api_key": "sk-should-never-be-edited"})
    r = await client.post(f"{API}/sources", headers=h, json={"type": "maps_query", "value": "  school in   Khulna "})
    assert r.status_code == 201 and r.json()["value"] == "school in Khulna"
    sid = r.json()["id"]
    assert (await client.post(f"{API}/sources", headers=h, json={"type": "maps_query", "value": "school in Khulna"})).status_code == 409
    assert (await client.post(f"{API}/sources", headers=h, json={"type": "evil", "value": "x"})).status_code == 422
    r = await client.patch(f"{API}/sources/{sid}", headers=h, json={"active": False})
    assert r.status_code == 200 and r.json()["active"] is False
    assert (await client.delete(f"{API}/sources/{sid}", headers=h)).status_code == 204
    assert await one(select(Source)) == []

    r = await client.put(f"{API}/rules/settings", headers=h, json={"settings": {"need_min": "30", "hunter_enabled": "no"}})
    assert r.status_code == 200, r.text
    vals = {s.key: s.value for s in await one(select(Setting))}
    assert vals["need_min"] == "30" and vals["hunter_enabled"] == "no"
    for bad in ({"need_min": "lots"}, {"hunter_enabled": "maybe"}, {"openrouter_api_key": "x"}, {"nope": "1"}):
        assert (await client.put(f"{API}/rules/settings", headers=h, json={"settings": bad})).status_code == 422, bad

    r = await client.post(f"{API}/rules/roles", headers=h, json={"role": "Head Teacher", "priority": "P1", "keywords": "headmaster"})
    assert r.status_code == 201
    rid = r.json()["id"]
    assert (await client.post(f"{API}/rules/roles", headers=h, json={"role": "X", "priority": "P9"})).status_code == 422
    r = await client.put(f"{API}/rules/roles/{rid}", headers=h, json={"role": "Head Teacher", "priority": "P2"})
    assert r.json()["priority"] == "P2"
    assert (await client.delete(f"{API}/rules/roles/{rid}", headers=h)).status_code == 204
    async with sessionmaker()() as db:
        assert not list(await db.scalars(select(DmRole)))
    hu = await login(client, "u1@x.com")
    assert (await client.post(f"{API}/sources", headers=hu, json={"type": "maps_query", "value": "x"})).status_code == 403
