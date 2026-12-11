"""Leads: who sees which, editing and its timeline, the Pipeline board, exports and the overview."""

import io
import zipfile

from app.services.excel_io import read_xlsx
from tests.conftest import login, make_org, make_user

API = "/api/v1"


async def setup_team(client):
    org = await make_org()
    await make_user(org, "owner@x.com", "admin", owner=True)
    sup = await make_user(org, "sup@x.com", "supervisor")
    u1 = await make_user(org, "u1@x.com", supervisor_id=sup)
    u2 = await make_user(org, "u2@x.com")
    return org, u1, u2, await login(client, "owner@x.com")


async def add_lead(client, headers, name: str, **more) -> dict:
    r = await client.post(f"{API}/leads", headers=headers, json={"institution_name": name, **more})
    assert r.status_code == 201, r.text
    return r.json()


async def test_users_see_only_their_own_leads(client):
    _org, u1, _u2, admin = await setup_team(client)
    mine = await add_lead(client, admin, "Alpha School", city="Dhaka", phone="01711000001")
    other = await add_lead(client, admin, "Beta College")
    assert mine["owner_id"] is None  # an Admin's new lead is nobody's yet
    r = await client.patch(f"{API}/leads/{mine['id']}", headers=admin, json={"owner_id": u1})
    assert r.status_code == 200 and r.json()["owner_id"] == u1

    h1 = await login(client, "u1@x.com")
    page = (await client.get(f"{API}/leads", headers=h1)).json()
    assert [ld["id"] for ld in page["items"]] == [mine["id"]]
    assert (await client.get(f"{API}/leads/{other['id']}", headers=h1)).status_code == 404
    assert (await client.patch(f"{API}/leads/{other['id']}", headers=h1, json={"stage": "lost"})).status_code == 404
    # A user may work their lead but not hand it to someone else.
    r = await client.patch(f"{API}/leads/{mine['id']}", headers=h1, json={"owner_id": None, "clear_owner": True})
    assert r.status_code == 403
    r = await client.post(f"{API}/leads/bulk", headers=h1, json={"ids": [mine["id"]], "action": "assign"})
    assert r.status_code == 403
    r = await client.post(f"{API}/leads/bulk", headers=h1, json={"ids": [mine["id"]], "action": "delete"})
    assert r.status_code == 403
    # What a user adds stays theirs.
    own = await add_lead(client, h1, "Gamma Madrasa")
    assert own["owner_id"] == u1

    h2 = await login(client, "u2@x.com")
    assert (await client.get(f"{API}/leads", headers=h2)).json()["total"] == 0
    facets = (await client.get(f"{API}/leads/facets", headers=h2)).json()
    assert facets["total"] == 0
    # Exports follow the same rule.
    csv_text = (await client.get(f"{API}/data/export/leads?format=csv", headers=h2)).content.decode("utf-8-sig")
    assert csv_text.count("\n") == 1

    sup = await login(client, "sup@x.com")
    assert (await client.get(f"{API}/leads", headers=sup)).json()["total"] == 3


async def test_companies_never_see_each_others_leads(client):
    a = await make_org("eduvas", "Eduvas")
    b = await make_org("other", "Other Co")
    await make_user(a, "admin-a@x.com", "admin")
    b_user = await make_user(b, "admin-b@x.com", "admin")
    ha = await login(client, "admin-a@x.com")
    lead = await add_lead(client, ha, "Alpha School")
    hb = await login(client, "admin-b@x.com")
    assert (await client.get(f"{API}/leads", headers=hb)).json()["total"] == 0
    assert (await client.get(f"{API}/leads/{lead['id']}", headers=hb)).status_code == 404
    assert (await client.patch(f"{API}/leads/{lead['id']}", headers=hb, json={"stage": "won"})).status_code == 404
    assert (await client.post(f"{API}/leads/{lead['id']}/notes", headers=hb, json={"text": "x"})).status_code == 404
    assert (await client.delete(f"{API}/leads/{lead['id']}", headers=hb)).status_code == 404
    r = await client.post(f"{API}/leads/bulk", headers=hb, json={"ids": [lead["id"]], "action": "stage", "stage": "won"})
    assert r.json()["changed"] == 0
    # Nor give a lead to someone of another company.
    r = await client.patch(f"{API}/leads/{lead['id']}", headers=ha, json={"owner_id": b_user})
    assert r.status_code == 422 and r.json()["detail"]["code"] == "invalid_owner"
    assert (await client.get(f"{API}/pipeline", headers=hb)).json()[0]["count"] == 0
    assert (await client.get(f"{API}/insights/overview", headers=hb)).json()["kpis"]["total"] == 0


async def test_edits_go_on_the_timeline(client):
    _org, u1, _u2, admin = await setup_team(client)
    lead = await add_lead(client, admin, "Alpha School", website="https://www.alpha.edu.bd/home")
    dup = await client.post(f"{API}/leads", headers=admin, json={"institution_name": "Alpha", "website": "alpha.edu.bd"})
    assert dup.status_code == 409 and dup.json()["detail"]["code"] == "duplicate_lead"
    assert dup.json()["detail"]["lead_id"] == lead["id"]

    r = await client.patch(f"{API}/leads/{lead['id']}", headers=admin, json={
        "stage": "qualified", "phone": "01711-000001", "city": "  Dhaka ", "owner_id": u1})
    body = r.json()
    assert (body["stage"], body["phone"], body["city"], body["owner_id"]) == ("qualified", "8801711000001", "Dhaka", u1)
    assert (await client.patch(f"{API}/leads/{lead['id']}", headers=admin, json={"stage": "nope"})).status_code == 422
    assert (await client.post(f"{API}/leads/{lead['id']}/notes", headers=admin, json={"text": " call back Sunday "})).status_code == 201

    detail = (await client.get(f"{API}/leads/{lead['id']}", headers=admin)).json()
    kinds = [e["kind"] for e in detail["events"]]
    assert kinds == ["note", "edited", "stage_changed", "assigned", "created"]
    assert detail["events"][0]["data"]["text"] == "call back Sunday"
    assert detail["events"][0]["user_name"] == "Owner"
    assert detail["owner_name"] == "U1"
    audit = (await client.get(f"{API}/audit?action=lead.", headers=admin)).json()
    assert {a["action"] for a in audit} == {"lead.create", "lead.update"}

    r = await client.post(f"{API}/leads/bulk", headers=admin, json={"ids": [lead["id"]], "action": "stage", "stage": "won"})
    assert r.json()["changed"] == 1
    r = await client.post(f"{API}/leads/bulk", headers=admin, json={"ids": [lead["id"]], "action": "delete"})
    assert r.json()["changed"] == 1
    assert (await client.get(f"{API}/leads/{lead['id']}", headers=admin)).status_code == 404


async def test_search_filters_and_pipeline(client):
    _org, u1, _u2, admin = await setup_team(client)
    a = await add_lead(client, admin, "Alpha School", city="Dhaka", phone="01711000001", institution_type="school")
    b = await add_lead(client, admin, "Beta College", city="Sylhet", email="info@beta.edu.bd")
    await add_lead(client, admin, "Gamma Madrasa", city="Dhaka")
    await client.patch(f"{API}/leads/{a['id']}", headers=admin, json={"stage": "qualified", "owner_id": u1})
    await client.patch(f"{API}/leads/{b['id']}", headers=admin, json={"stage": "lost"})

    async def names(query: str) -> list[str]:
        page = (await client.get(f"{API}/leads?{query}&sort=institution_name&dir=asc", headers=admin)).json()
        return [ld["institution_name"] for ld in page["items"]]

    assert await names("q=dhaka") == ["Alpha School", "Gamma Madrasa"]
    assert await names("q=1711000001") == ["Alpha School"]  # phone, without the country code
    assert await names("stage=qualified&stage=lost") == ["Alpha School", "Beta College"]
    assert await names("owner=none") == ["Beta College", "Gamma Madrasa"]
    assert await names(f"owner={u1}") == ["Alpha School"]
    assert await names("has=email") == ["Beta College"]
    assert await names("type=school") == ["Alpha School"]
    page = (await client.get(f"{API}/leads?page=2&page_size=2&sort=institution_name&dir=asc", headers=admin)).json()
    assert page["total"] == 3 and [ld["institution_name"] for ld in page["items"]] == ["Gamma Madrasa"]
    assert (await client.get(f"{API}/leads?sort=nonsense", headers=admin)).status_code == 200

    board = {c["stage"]: c for c in (await client.get(f"{API}/pipeline", headers=admin)).json()}
    assert list(board)[:3] == ["new", "needs_check", "qualified"]
    assert (board["new"]["count"], board["qualified"]["count"], board["lost"]["count"]) == (1, 1, 1)
    assert board["qualified"]["items"][0]["has_phone"] is True

    overview = (await client.get(f"{API}/insights/overview", headers=admin)).json()
    assert overview["kpis"]["total"] == 3 and overview["kpis"]["new_today"] == 3
    assert len(overview["trend"]) == 30 and overview["trend"][-1]["new"] == 3
    assert {s["stage"]: s["count"] for s in overview["stages"]}["qualified"] == 1
    assert overview["activity"][0]["kind"] in ("stage_changed", "assigned")


async def test_lead_export_is_safe_in_excel(client):
    _org, _u1, _u2, admin = await setup_team(client)
    await add_lead(client, admin, '=HYPERLINK("http://evil.test","x")', phone="01711000001", notes="@SUM(A1)")
    r = await client.get(f"{API}/data/export/leads", headers=admin)
    assert r.status_code == 200 and "attachment" in r.headers["content-disposition"]
    with zipfile.ZipFile(io.BytesIO(r.content)) as z:
        xml = "".join(z.read(n).decode() for n in z.namelist() if n.startswith("xl/worksheets/"))
    assert "<f>" not in xml and "<f " not in xml
    rows = read_xlsx(r.content)["leads"]
    assert rows[0][-1] == "owner" and rows[1][rows[0].index("phone")] == "8801711000001"
    csv_text = (await client.get(f"{API}/data/export/leads?format=csv", headers=admin)).content.decode("utf-8-sig")
    assert "'=HYPERLINK" in csv_text and "'@SUM(A1)" in csv_text
    audit = (await client.get(f"{API}/audit?action=data.export", headers=admin)).json()
    assert len(audit) == 2 and audit[0]["after"]["rows"] == 1


async def test_products(client):
    _org, _u1, _u2, admin = await setup_team(client)
    r = await client.post(f"{API}/products", headers=admin, json={"name": "  ", "active": True})
    assert r.status_code == 422
    r = await client.post(f"{API}/products", headers=admin, json={"name": "Eduvas ERP", "one_liner_en": " School ERP "})
    assert r.status_code == 201
    p = r.json()
    assert (p["ref"], p["active"], p["one_liner_en"]) == ("P1", True, "School ERP")
    r = await client.patch(f"{API}/products/{p['id']}", headers=admin, json={"active": False, "pitch_bn": "পরিচয়"})
    assert (r.json()["active"], r.json()["pitch_bn"]) == (False, "পরিচয়")
    h1 = await login(client, "u1@x.com")
    assert [x["name"] for x in (await client.get(f"{API}/products", headers=h1)).json()] == ["Eduvas ERP"]
    assert (await client.patch(f"{API}/products/{p['id']}", headers=h1, json={"active": True})).status_code == 403
    assert (await client.post(f"{API}/products", headers=h1, json={"name": "X"})).status_code == 403
