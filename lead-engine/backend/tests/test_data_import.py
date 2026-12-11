"""Import (the old Sheet's snapshot, Excel, CSV), export, and the round trip between them."""

import io
import json
import zipfile

import openpyxl
import pytest

from app.core.config import get_settings
from app.services.excel_io import read_csv, read_xlsx, write_csv, write_xlsx
from app.services.leads import STAGES, STATUS_LABEL, stage_from_status
from app.services.phone import normalize_phone
from app.services.tables import (
    CALL_COLUMNS,
    CONTACT_COLUMNS,
    LEAD_COLUMNS,
    PRODUCT_COLUMNS,
    TEMPLATE_COLUMNS,
)
from tests.conftest import login, make_org, make_user

API = "/api/v1"
SNAP = "sheet_snapshot_2026-12-04.json"
SECRET = "sk-or-v1-" + "a1b2c3d4" * 5


def _row(columns, **v) -> list[str]:
    return [str(v.get(c, "")) for c in columns]


def snapshot() -> dict:
    """A small copy of the old Sheet with the quirks the real one has."""
    return {
        "taken_at": "2026-12-04T11:00:00Z",
        "tabs": {
            "leads": [
                list(LEAD_COLUMNS),
                _row(LEAD_COLUMNS, lead_id="LAAA1", dedupe_key="alpha.edu.bd", status="Qualified",
                     source="facebook_post", institution_name="Alpha School", institution_type="school", city="Dhaka",
                     website="https://alpha.edu.bd", email="Info@Alpha.edu.bd", phone="01711000001",
                     intent_score="82", intent_label="hot", captured_at="2026-12-01T10:00:00.000Z",
                     qualified_at="2026-12-01T10:05:00.000Z", updated_at="2026-12-01T10:05:00.000Z"),
                _row(LEAD_COLUMNS, lead_id="LAAA2", status="sent", source="maps", institution_name="Beta College",
                     city="Chattogram", phone="1534833921", channel="email", captured_at="2026-12-02T09:00:00.000Z",
                     sent_at="2026-12-02T12:00:00.000Z", updated_at="2026-12-02T12:00:00.000Z"),
                _row(LEAD_COLUMNS, lead_id="LAAA3", status="weird status", source="maps",
                     institution_name="Gamma Madrasa", city="Sylhet", phone="8.80171E+12",
                     captured_at="2026-12-03T08:00:00.000Z", updated_at="2026-12-03T08:00:00.000Z"),
                _row(LEAD_COLUMNS, city="Khulna"),  # no name: can't go in
                [],  # an empty row in the middle
            ],
            "contacts": [
                list(CONTACT_COLUMNS),
                _row(CONTACT_COLUMNS, contact_id="LAAA1-C1", lead_id="LAAA1", full_name="Rahim Uddin", role="Principal",
                     priority="P1", phone="01711000002", is_signal_author="TRUE", contacted="no",
                     captured_at="2026-12-01T10:01:00.000Z"),
                # The real Sheet has this: one id used for two people.
                _row(CONTACT_COLUMNS, contact_id="LAAA1-C1", lead_id="LAAA1", full_name="Karim Ali", role="Director",
                     priority="P2", captured_at="2026-12-01T10:01:00.000Z"),
                _row(CONTACT_COLUMNS, contact_id="LAAA2-C1", lead_id="LAAA2", full_name="Salma Khatun",
                     email="salma@beta.edu.bd", captured_at="2026-12-02T09:01:00.000Z"),
                _row(CONTACT_COLUMNS, contact_id="LAAA2-C1", lead_id="LAAA2", full_name="Salma Khatun",
                     email="salma@beta.edu.bd", captured_at="2026-12-02T09:01:00.000Z"),  # an exact copy
                _row(CONTACT_COLUMNS, contact_id="LZZZ9-C1", lead_id="LZZZ9", full_name="Orphan Person",
                     captured_at="2026-12-02T09:02:00.000Z"),  # its lead is not in the file
            ],
            "roles": [["role", "priority", "keywords"], ["Principal", "P1", "principal, head"],
                      ["Director", "P2", "director"]],
            "settings": [
                ["key", "value", "description"],
                ["min_intent_score", "60", "below this a lead is not qualified"],
                ["openrouter_api_key", SECRET, "AI key"],
                ["apify_token", "(paste here)", "scraper key"],
            ],
            "sources": [["type", "value", "active", "note", "last_run"],
                        ["maps_query", "school in Dhaka", "TRUE", "", "2026-12-01T00:00:00.000Z"],
                        ["bdjobs", "ict teacher", "FALSE", "paused", ""]],
            "how_to_use": [["step / tab", "what to do"], ["1", "read me"]],
            "templates": [list(TEMPLATE_COLUMNS), ["T1", "email", "en", "Hello {{name}}", "Body text", "FALSE", "TRUE"]],
            "products": [list(PRODUCT_COLUMNS),
                         _row(PRODUCT_COLUMNS, product_id="P1", name="Eduvas ERP", active="TRUE",
                              one_liner_en="School ERP")],
            "calls": [list(CALL_COLUMNS),
                      _row(CALL_COLUMNS, call_id="CALL-1", date="2026-12-03", lead_id="LAAA2", institution="Beta College",
                           phone="01534833921", outcome="callback", callback_date="05/12/2026")],
            "import": [["institution_name", "institution_type", "district", "upazila", "eiin", "phone", "email",
                        "website", "fb_page_url", "note"]],
            "alerts": [["time", "level", "check", "title", "detail", "source"], ["x", "error", "c", "t", "d", "s"]],
        },
    }


def write_snapshot(data: dict | None = None) -> None:
    d = get_settings().data_dir / "import"
    d.mkdir(parents=True, exist_ok=True)
    (d / SNAP).write_text(json.dumps(data or snapshot()), encoding="utf-8")


async def owner(client) -> tuple[int, dict]:
    org = await make_org()
    await make_user(org, "owner@x.com", "admin", owner=True)
    return org, await login(client, "owner@x.com")


async def run_snapshot(client, headers, policy: str | None = None) -> tuple[dict, dict]:
    r = await client.post(f"{API}/data/import/snapshot", headers=headers, json={"name": SNAP})
    assert r.status_code == 200, r.text
    preview = r.json()
    if policy:
        r = await client.put(f"{API}/data/import/{preview['id']}", headers=headers, json={"policy": policy})
        assert r.status_code == 200, r.text
        preview = r.json()
    r = await client.post(f"{API}/data/import/{preview['id']}/run", headers=headers)
    assert r.status_code == 200, r.text
    return preview, r.json()


def sheet(job: dict, name: str) -> dict:
    return next(s for s in job["summary"]["sheets"] if s["sheet"] == name)


def codes(s: dict) -> list[str]:
    return [i["code"] for i in s["issues"]]


# ---------- small rules ----------
@pytest.mark.parametrize(("raw", "want"), [
    ("01711000001", "8801711000001"),
    ("+880 1711-000001", "8801711000001"),
    ("8801711000001", "8801711000001"),
    ("1534833921", "8801534833921"),  # the Sheet dropped the leading 0
    ("008801711000001", "8801711000001"),
    ("8801711000001.0", "8801711000001"),
    ("02-9123456", "88029123456"),
    ("8.80171E+12", None),  # digits already lost
    ("N/A", None),
    ("", None),
])
def test_normalize_phone(raw, want):
    assert normalize_phone(raw) == want


def test_every_stage_survives_the_sheet_status_column():
    for stage in STAGES:
        assert stage_from_status(STATUS_LABEL[stage]) == (stage, True)
    assert stage_from_status("") == ("new", True)
    assert stage_from_status("Follow-up 2") == ("contacted", True)
    assert stage_from_status("something else") == ("new", False)


def test_files_never_carry_formulas():
    evil = '=HYPERLINK("http://evil.test","click")'
    content = write_xlsx([("leads", ["institution_name", "=SUM(1)"], [[evil, "+cmd"]])])
    with zipfile.ZipFile(io.BytesIO(content)) as z:
        xml = "".join(z.read(n).decode() for n in z.namelist() if n.startswith("xl/worksheets/"))
    assert "<f>" not in xml and "<f " not in xml
    assert read_xlsx(content)["leads"] == [["institution_name", "=SUM(1)"], [evil, "+cmd"]]

    csv_text = write_csv(["a", "b", "c"], [[evil, "-1+2", "plain"]]).decode("utf-8-sig")
    assert csv_text.splitlines()[1] == "\"'=HYPERLINK(\"\"http://evil.test\"\",\"\"click\"\")\",'-1+2,plain"


def test_sheet_titles_are_made_safe():
    content = write_xlsx([("a/b:c", ["x"], []), ("a/b:c", ["x"], []), ("x" * 40, ["x"], [])])
    assert list(read_xlsx(content)) == ["a_b_c", "a_b_c (2)", "x" * 31]


# ---------- the old Sheet ----------
async def test_snapshot_import(client):
    org, h = await owner(client)
    write_snapshot()

    snaps = (await client.get(f"{API}/data/snapshots", headers=h)).json()
    assert snaps[0]["name"] == SNAP and snaps[0]["tabs"]["leads"] == 5

    preview, job = await run_snapshot(client, h)
    assert preview["status"] == "preview" and sheet(preview, "leads")["counts"]["new"] == 3
    assert job["status"] == "done"
    assert sheet(job, "how_to_use")["skip_reason"] == "not_data"
    assert sheet(job, "alerts")["skip_reason"] == "not_data"
    assert sheet(job, "import")["skip_reason"] == "empty"

    leads = sheet(job, "leads")
    assert leads["counts"] == {"new": 3, "update": 0, "same": 0, "error": 1, "secret": 0}
    assert {"missing_value", "unknown_status", "bad_phone"} <= set(codes(leads))
    contacts = sheet(job, "contacts")
    assert contacts["counts"]["new"] == 4 and contacts["counts"]["same"] == 1
    assert {"duplicate_id_renamed", "exact_duplicate", "lead_not_found"} <= set(codes(contacts))
    assert sheet(job, "settings")["counts"] == {"new": 1, "update": 0, "same": 0, "error": 0, "secret": 2}

    page = (await client.get(f"{API}/leads?sort=institution_name&dir=asc", headers=h)).json()
    assert page["total"] == 3
    alpha, beta, gamma = page["items"]
    assert (alpha["stage"], alpha["phone"], alpha["email"]) == ("qualified", "8801711000001", "info@alpha.edu.bd")
    assert (beta["stage"], beta["phone"]) == ("contacted", "8801534833921")
    assert (gamma["stage"], gamma["phone"]) == ("new", None)

    detail = (await client.get(f"{API}/leads/{alpha['id']}", headers=h)).json()
    assert sorted(c["ref"] for c in detail["contacts"]) == ["LAAA1-C1", "LAAA1-C1-2"]
    kinds = [e["kind"] for e in detail["events"]]
    assert kinds[0] == "imported" and {"captured", "qualified"} <= set(kinds)
    assert next(e for e in detail["events"] if e["kind"] == "captured")["actor"] == "n8n"
    beta_calls = (await client.get(f"{API}/leads/{beta['id']}", headers=h)).json()["calls"]
    assert beta_calls[0]["callback_date"] == "2026-12-05"  # day first, like Bangladesh writes dates

    all_contacts = (await client.get(f"{API}/contacts", headers=h)).json()
    assert all_contacts["total"] == 4 and any(c["full_name"] == "Orphan Person" for c in all_contacts["items"])

    # The API key went to the encrypted key store, never into the settings table.
    keys = {i["kind"]: i for i in (await client.get(f"{API}/integrations", headers=h)).json()}
    assert keys["openrouter"]["configured"] and keys["openrouter"]["secret_hint"].endswith(SECRET[-4:])
    assert not keys["apify"]["configured"]
    rules = (await client.get(f"{API}/rules", headers=h)).text
    assert SECRET not in rules and "openrouter_api_key" not in rules and "min_intent_score" in rules
    history = (await client.get(f"{API}/data/imports", headers=h)).json()
    assert [j["id"] for j in history] == [job["id"]]
    errors = await client.get(f"{API}/data/import/{job['id']}/errors", headers=h)
    assert errors.status_code == 200
    bad = read_xlsx(errors.content)["leads"]
    assert bad[0][-1] == "error" and "institution_name" in bad[1][-1]

    checklist = {i["key"]: i["done"] for i in (await client.get(f"{API}/setup/checklist", headers=h)).json()}
    assert checklist["import"] is True


async def test_importing_again_adds_nothing(client):
    _org, h = await owner(client)
    write_snapshot()
    await run_snapshot(client, h)
    preview, job = await run_snapshot(client, h)
    for name in ("leads", "contacts", "products", "roles", "settings", "sources", "templates", "calls"):
        c = sheet(preview, name)["counts"]
        assert c["new"] == 0 and c["update"] == 0, (name, c)
    assert (await client.get(f"{API}/leads", headers=h)).json()["total"] == 3
    assert (await client.get(f"{API}/contacts", headers=h)).json()["total"] == 4
    assert sheet(job, "settings")["issues"][0]["code"] in ("secret_kept", "secret_not_stored")

    # Changed in the Sheet: "fill" only fills empty cells; "overwrite" replaces.
    data = snapshot()
    data["tabs"]["leads"][1][LEAD_COLUMNS.index("city")] = "Gazipur"
    data["tabs"]["leads"][3][LEAD_COLUMNS.index("website")] = "gamma.edu.bd"
    write_snapshot(data)
    preview, _ = await run_snapshot(client, h)
    assert sheet(preview, "leads")["counts"]["update"] == 1  # only Gamma's empty website
    preview, _ = await run_snapshot(client, h, policy="overwrite")
    assert sheet(preview, "leads")["counts"]["update"] == 1  # Alpha's city
    page = (await client.get(f"{API}/leads?sort=institution_name&dir=asc", headers=h)).json()
    assert page["items"][0]["city"] == "Gazipur" and page["items"][2]["website"] == "gamma.edu.bd"


async def test_export_workbook_goes_back_in_unchanged(client):
    _org, h = await owner(client)
    write_snapshot()
    await run_snapshot(client, h)
    r = await client.get(f"{API}/data/export-workbook", headers=h)
    assert r.status_code == 200
    tabs = read_xlsx(r.content)
    assert list(tabs) == ["leads", "contacts", "roles", "settings", "sources", "templates", "products", "calls",
                          "import"]
    assert tabs["leads"][0] == list(LEAD_COLUMNS)
    assert tabs["contacts"][0] == list(CONTACT_COLUMNS)
    assert any(row[0] == "LAAA1" and row[2] == "Qualified" for row in tabs["leads"][1:])

    up = await client.post(f"{API}/data/import/upload", headers=h,
                           files={"file": ("workbook.xlsx", r.content, "application/octet-stream")})
    assert up.status_code == 200, up.text
    job = (await client.put(f"{API}/data/import/{up.json()['id']}", headers=h, json={"policy": "overwrite"})).json()
    for s in job["summary"]["sheets"]:
        if s["table"]:
            assert s["counts"]["new"] == 0 and s["counts"]["update"] == 0 and s["counts"]["error"] == 0, s


# ---------- other files ----------
def _xlsx(rows: list[list], title: str = "My schools") -> bytes:
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = title
    for row in rows:
        ws.append(row)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


async def test_upload_with_own_columns(client):
    _org, h = await owner(client)
    content = _xlsx([
        ["School Name", "Mobile", "District", "Remarks", "Fav color", "owner"],
        ["Delta High School", 1711000009, "Rajshahi", "met at fair", "blue", "x@y.com"],
        [None, "01711000010", "Bogura", "no name", None, None],
        ["Delta High School", "01711000009", "Rajshahi", "again", None, None],
    ])
    r = await client.post(f"{API}/data/import/upload", headers=h,
                          files={"file": ("list.xlsx", content, "application/octet-stream")})
    assert r.status_code == 200, r.text
    job = r.json()
    s = sheet(job, "My schools")
    assert s["table"] == "leads"
    assert s["mapping"] == {"School Name": "institution_name", "Mobile": "phone", "District": "city",
                            "Remarks": "notes", "Fav color": None}
    assert s["counts"] == {"new": 1, "update": 0, "same": 0, "error": 2, "secret": 0}

    bad = await client.put(f"{API}/data/import/{job['id']}", headers=h, json={
        "sheets": {"My schools": {"mapping": {**s["mapping"], "Fav color": "notes"}}}})
    assert bad.status_code == 422 and bad.json()["detail"]["code"] == "column_twice"
    r = await client.put(f"{API}/data/import/{job['id']}", headers=h, json={
        "sheets": {"My schools": {"mapping": {**s["mapping"], "Remarks": None, "Fav color": "notes"}}}})
    assert r.status_code == 200, r.text
    assert sheet(r.json(), "My schools")["table"] == "leads"  # not sending the table keeps it

    done = (await client.post(f"{API}/data/import/{job['id']}/run", headers=h)).json()
    assert done["status"] == "done" and done["summary"]["has_error_file"]
    assert (await client.post(f"{API}/data/import/{job['id']}/run", headers=h)).status_code == 409

    lead = (await client.get(f"{API}/leads", headers=h)).json()["items"][0]
    full = (await client.get(f"{API}/leads/{lead['id']}", headers=h)).json()["lead"]
    assert (full["phone"], full["city"], full["notes"], full["source"]) == ("8801711000009", "Rajshahi", "blue", "import")
    assert full["extra"] == {"Remarks": "met at fair"}  # nothing is lost; "owner" is left out

    rows = read_xlsx((await client.get(f"{API}/data/import/{job['id']}/errors", headers=h)).content)["My schools"]
    assert rows[0][-1] == "error" and len(rows) == 3


async def test_upload_rejects_bad_files(client):
    _org, h = await owner(client)

    async def up(name, content):
        return await client.post(f"{API}/data/import/upload", headers=h,
                                 files={"file": (name, content, "application/octet-stream")})

    assert (await up("x.pdf", b"%PDF")).json()["detail"]["code"] == "file_type"
    assert (await up("x.xlsx", b"not a zip")).json()["detail"]["code"] == "file_unreadable"
    assert (await up("x.csv", b"name\n")).json()["detail"]["code"] == "file_empty"
    r = await up("people.csv", "নাম,ফোন,জেলা\nএপসিলন স্কুল,01711000011,ঢাকা\n".encode())
    assert r.status_code == 200
    s = sheet(r.json(), "people")
    assert s["table"] == "leads" and s["counts"]["new"] == 1


def test_csv_reader_guesses_the_separator():
    assert read_csv(b"a;b\n1;2\n", "x.csv") == {"x": [["a", "b"], ["1", "2"]]}


async def test_import_needs_permission_and_stays_in_company(client):
    org = await make_org()
    await make_user(org, "owner@x.com", "admin", owner=True)
    await make_user(org, "u@x.com")
    other = await make_org("other", "Other")
    await make_user(other, "admin-b@x.com", "admin")
    write_snapshot()
    h = await login(client, "owner@x.com")
    _preview, job = await run_snapshot(client, h)

    u = await login(client, "u@x.com")
    assert (await client.get(f"{API}/data/snapshots", headers=u)).status_code == 403
    assert (await client.get(f"{API}/data/export-workbook", headers=u)).status_code == 403
    for table in ("settings", "templates", "sources", "dm_roles"):  # agent set-up: not for every user
        assert (await client.get(f"{API}/data/export/{table}", headers=u)).status_code == 403
    assert (await client.get(f"{API}/data/export/products", headers=u)).status_code == 200
    b = await login(client, "admin-b@x.com")
    assert (await client.get(f"{API}/data/import/{job['id']}", headers=b)).status_code == 404
    assert (await client.get(f"{API}/data/import/{job['id']}/errors", headers=b)).status_code == 404
    assert (await client.get(f"{API}/leads", headers=b)).json()["total"] == 0
    r = await client.get(f"{API}/data/export/leads?format=csv", headers=b)
    assert r.status_code == 200 and r.content.decode("utf-8-sig").count("\n") == 1  # header only
