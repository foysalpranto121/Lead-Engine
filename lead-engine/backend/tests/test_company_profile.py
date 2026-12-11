"""LEAD ENGINE is for any company: the profile says who it sells to, and each company names its own agents."""

from app.agents import qualify_logic as Q
from app.agents import scout_logic as S
from app.agents import write_logic as W
from app.db.models import Lead, Organization
from app.db.session import sessionmaker
from app.services import crawler, outreach
from app.services.profile import EDUCATION, GENERAL, agent_name, profile_of
from app.services.rules import Catalog, Rules, default_product, load_catalog
from tests.conftest import login, make_org, make_user

API = "/api/v1"

PLACES = [
    {"title": "Sunrise School", "categoryName": "School", "website": "https://sunrise.edu.bd"},
    {"title": "Rahman Garments Ltd", "categoryName": "Clothing manufacturer", "website": "https://rahman.example"},
    {"title": "Old Boys Alumni Association", "categoryName": "Association", "website": "https://alumni.example"},
]


def garment_org():
    return type("Org", (), {
        "name": "StitchSoft", "website": "stitchsoft.example", "industry": "Factory software",
        "description": "StitchSoft plans production lines and tracks orders for garment factories.",
        "profile": {"customer": "garment factory", "kinds": ["garment factory", "textile mill"],
                    "match_words": ["garment", "textile", "apparel", "clothing"], "skip_words": ["alumni"],
                    "systems": ["sap", "odoo"], "size_unit": "workers", "people": "owner, managing director, factory manager",
                    "location": "Chattogram, Bangladesh"},
        "agent_names": {"sadia": {"name": "Priya", "role": "Copywriter"}},
    })()


def test_search_filters_follow_the_profile():
    assert [p["institution_name"] for p in S.normalize_maps(PLACES, EDUCATION)] == ["Sunrise School"]
    garments = profile_of(garment_org())
    assert [p["institution_name"] for p in S.normalize_maps(PLACES, garments)] == ["Rahman Garments Ltd"]
    # a company that set no words keeps every result except the skipped ones
    assert [p["institution_name"] for p in S.normalize_maps(PLACES, GENERAL)] == ["Sunrise School", "Rahman Garments Ltd"]
    hints = crawler.extract_hints("", "We run our factory on Odoo. Student portal.", garments.system_pattern())
    assert hints["system_hints"] == ["odoo"]


def test_prompts_speak_of_the_company_not_of_schools():
    org = garment_org()
    prof = profile_of(org)
    catalog = Catalog([], default_product(org, prof))
    score_prompt = Q.system_prompt(prof, catalog)
    assert "StitchSoft (Factory software), based in Chattogram, Bangladesh" in score_prompt
    assert "garment factories" in score_prompt or "garment factory" in score_prompt
    assert "number of workers" in score_prompt and '"garment factory"|"textile mill"|"unknown"' in score_prompt
    for word in ("Eduvas", "school", "student", "principal", "madrasah"):
        assert word.lower() not in score_prompt.lower(), word
    lead = Lead(institution_name="Rahman Garments", institution_type=None, top_contact_name=None, signal_type="listing")
    write = W.system_prompt(catalog.listed[0], lead, "en", "Karim", "", prof)
    assert write.startswith("You write for StitchSoft (stitchsoft.example) from Chattogram, Bangladesh")
    assert "a garment factory" in write and "education" not in write.lower()
    assert "the Owner (no name known)" in W.context_block(lead, prof)
    vals = outreach.first_vars(lead, catalog.listed[0], Rules({}), outreach.Sender("k@x.com", "Karim", "Sales", "k@x.com", "brevo", True),
                               "en", "Line.", prof=prof)
    assert vals["name"] == "Sir or Madam" and vals["season_line"] == ""


def test_agent_names():
    org = garment_org()
    assert agent_name(org, "sadia") == "Priya" and agent_name(org, "rafi") == "Rafi" and agent_name(None, "maya") == "Maya"


async def test_company_profile_and_agent_names_api(client):
    org_id = await make_org("stitch", "StitchSoft", profile=None)
    await make_user(org_id, "boss@x.com", "admin", owner=True)
    await make_user(org_id, "staff@x.com")
    h = await login(client, "boss@x.com")

    r = await client.get(f"{API}/org", headers=h)
    assert r.status_code == 200 and r.json()["profile"]["customer"] == "business"  # a new company starts general
    r = await client.patch(f"{API}/org", headers=h, json={
        "description": "  Production planning for garment factories.  ", "industry": "Factory software",
        "profile": {"customer": "garment factory", "match_words": "garment, textile,  , garment", "evil": "x",
                    "guide": "x" * 9000},
        "agent_names": {"sadia": {"name": "  Priya ", "role": "Copywriter"}, "rafi": {"name": "Rafi"},
                        "hacker": {"name": "x"}, "maya": {"name": "M" * 80}},
    })
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["description"] == "Production planning for garment factories."
    assert body["profile"]["match_words"] == ["garment", "textile"] and "evil" not in body["profile"]
    assert len(body["profile"]["guide"]) == 6000
    assert body["agent_names"] == {"sadia": {"name": "Priya", "role": "Copywriter"}, "maya": {"name": "M" * 40}}
    # /me carries the names, so every page shows them
    me = (await client.get(f"{API}/me", headers=h)).json()
    assert me["org"]["agent_names"]["sadia"]["name"] == "Priya"

    # a partial profile keeps the rest
    r = await client.patch(f"{API}/org", headers=h, json={"profile": {"size_unit": "workers"}})
    assert r.json()["profile"]["customer"] == "garment factory" and r.json()["profile"]["size_unit"] == "workers"

    # templates fill "who we sell to" but never bring Eduvas's product
    r = await client.post(f"{API}/org/templates/education", headers=h)
    assert r.status_code == 200 and "school" in r.json()["profile"]["match_words"]
    async with sessionmaker()() as db:
        org = await db.get(Organization, org_id)
        assert "product" not in (org.profile or {})
        product = (await load_catalog(db, org_id)).listed[0]
        assert product["name"] == "StitchSoft" and "Eduvas" not in str(product)
    assert (await client.post(f"{API}/org/templates/nope", headers=h)).status_code == 404

    staff = await login(client, "staff@x.com")
    assert (await client.patch(f"{API}/org", headers=staff, json={"agent_names": {}})).status_code == 403
    assert (await client.get(f"{API}/org/templates", headers=staff)).status_code == 403
