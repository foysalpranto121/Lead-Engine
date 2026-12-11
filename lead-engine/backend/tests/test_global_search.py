"""Leads anywhere: the search chain (Google Places, then Apify), Octoparse and Web Scraper feeds, Zara abroad, and
Kabir, Laila and Sumon at work. Every outside service is faked."""

import json
from datetime import UTC, datetime

import httpx
import pytest
from sqlalchemy import select

from app.agents import laila, runner
from app.core.security import encrypt_secret
from app.db.models import Contact, Integration, Lead, Message, Organization, Proposal, Source
from app.db.session import sessionmaker
from app.services import countries, crawler, feeds, outreach, places
from app.services.profile import EDUCATION, GENERAL
from tests.conftest import login, make_org, make_user
from tests.test_agents import count, run

API = "/api/v1"


class World:
    def __init__(self):
        self.calls: list[str] = []
        self.places_status = 200
        self.places_rows: list[dict] = [
            {"id": "p1", "displayName": {"text": "Gulf Dental Clinic"}, "formattedAddress": "Al Wasl Rd, Dubai",
             "addressComponents": [{"longText": "Dubai", "shortText": "Dubai", "types": ["locality"]},
                                   {"longText": "United Arab Emirates", "shortText": "AE", "types": ["country"]}],
             "internationalPhoneNumber": "+971 50 123 4567", "websiteUri": "https://gulfdental.example",
             "types": ["dentist", "health"], "primaryType": "dentist", "rating": 4.6, "userRatingCount": 210,
             "businessStatus": "OPERATIONAL", "googleMapsUri": "https://maps.google.com/?cid=1"},
            {"id": "p2", "displayName": {"text": "Closed Smile"}, "businessStatus": "CLOSED_PERMANENTLY", "types": ["dentist"]},
        ]
        self.apify_rows: list[dict] = [{"title": "Desert Dental", "categoryName": "Dentist", "city": "Dubai",
                                        "countryCode": "AE", "phone": "+971 4 222 3333", "website": "https://desert.example"}]
        self.octo_rows = [{"Company Name": "Riyadh Dental Care", "Phone": "011 234 5678", "Website": "https://rdc.example",
                           "City": "Riyadh"}, {"Company Name": "", "Phone": "1"}]
        self.octo_marked = 0
        self.ws_jobs = [{"id": 7, "status": "finished"}]

    def __call__(self, request: httpx.Request) -> httpx.Response:
        host, path = request.url.host, request.url.path
        self.calls.append(f"{request.method} {host}{path}")
        if host == "places.googleapis.com":
            if self.places_status != 200:
                return httpx.Response(self.places_status, json={"error": {"status": "PERMISSION_DENIED", "message": "key"}})
            return httpx.Response(200, json={"places": self.places_rows})
        if host == "api.apify.com" and path.endswith("/limits"):
            return httpx.Response(200, json={"data": {"limits": {"maxMonthlyUsageUsd": 5}, "current": {"monthlyUsageUsd": 1}}})
        if host == "api.apify.com" and "crawler-google-places" in path:
            return httpx.Response(201, json=self.apify_rows)
        if host == "openapi.octoparse.com" and path == "/data/notexported":
            assert request.headers["x-api-key"].startswith("octoparse")
            return httpx.Response(200, json={"data": {"data": self.octo_rows, "total": 2, "current": 2}})
        if host == "openapi.octoparse.com" and path == "/data/markexported":
            self.octo_marked += 1
            return httpx.Response(200, json={"requestId": "r"})
        if host == "api.webscraper.io" and path == "/api/v1/scraping-jobs":
            return httpx.Response(200, json={"success": True, "data": self.ws_jobs})
        if host == "api.webscraper.io" and path == "/api/v1/scraping-job/7/json":
            assert request.headers["authorization"].startswith("Bearer ")
            return httpx.Response(200, text='{"name": "Doha Smile Clinic", "phone": "+974 4444 5555", "website": "https://doha.example"}\n')
        if host == "gulfdental.example":
            return httpx.Response(200, headers={"content-type": "text/html"},
                                  text="<html><body><p>Write to hello@gulfdental.example</p>" + "<p>x</p>" * 60 + "</body></html>")
        return httpx.Response(404, text="no fake")


@pytest.fixture
def world(monkeypatch):
    w = World()
    monkeypatch.setattr(runner, "TRANSPORT", httpx.MockTransport(w))

    async def public(_host):
        return None

    async def mx(_domain):
        return True

    monkeypatch.setattr(crawler, "_public_host", public)
    monkeypatch.setattr(crawler, "has_mx", mx)
    monkeypatch.setattr(outreach, "in_send_window", lambda rules, now=None, country=None: True)
    return w


async def setup(client, keys=("google_places", "apify", "octoparse", "webscraper"), profile=None):
    org = await make_org("dentalsoft", "DentalSoft", profile=profile)
    await make_user(org, "owner@x.com", "admin", owner=True)
    async with sessionmaker()() as db:
        for kind in keys:
            db.add(Integration(org_id=org, kind=kind, secret_enc=encrypt_secret(f"{kind}-secret-key-1234567890"),
                               secret_hint="••••7890", status="ok", config={}))
        await db.commit()
    return org, await login(client, "owner@x.com")


def test_places_results_look_like_maps_places():
    p = places.to_maps_place(World().places_rows[0], "dentist in Dubai")
    assert p["title"] == "Gulf Dental Clinic" and p["city"] == "Dubai" and p["countryCode"] == "AE"
    assert p["website"] == "https://gulfdental.example" and p["phone"] == "+971 50 123 4567" and p["reviewsCount"] == 210
    assert places.to_maps_place(World().places_rows[1], "q")["permanentlyClosed"]


def test_feed_rows_become_leads_by_their_column_names():
    rows = [{"Company_Name": "Riyadh Dental Care", "phone-1": "011 234 5678", "WEBSITE": "https://rdc.example",
             "Category": "Dental clinic"}, {"name": "Smile Hub", "website": "https://facebook.com/x"}, {"price": "10"}]
    got = feeds.rows_to_leads(rows, source="octoparse", source_url="octoparse:t1", country="SA", prof=GENERAL)
    assert [g["institution_name"] for g in got] == ["Riyadh Dental Care", "Smile Hub"]
    assert got[0]["country"] == "SA" and got[0]["dedupe_key"] == "rdc.example" and got[0]["phone"] == "011 234 5678"
    assert got[1]["website"] == "" and got[1]["fb_page_url"] == "https://facebook.com/x"
    # a company that sells to schools skips rows that are not schools
    assert feeds.rows_to_leads(rows[:1], source="o", source_url="", country="SA", prof=EDUCATION) == []


def test_countries_phones_and_hours():
    assert countries.intl_phone("050 123 4567", "AE") == "971501234567" and countries.is_mobile("971501234567")
    assert countries.region("GB") == "eu" and countries.region("US") == "us" and countries.region(None) == "bd"
    from app.services.rules import Rules

    noon_dubai = datetime(2026, 12, 7, 8, 0, tzinfo=UTC)  # 12:00 in Dubai, 14:00 in Dhaka, 03:00 in New York
    assert outreach.in_send_window(Rules({}), noon_dubai, "AE") and not outreach.in_send_window(Rules({}), noon_dubai, "US")


async def test_zara_searches_abroad_with_google_places_first(client, world):
    org, h = await setup(client)
    async with sessionmaker()() as db:
        db.add(Source(org_id=org, type="global_query", value="dentist in Dubai", country="AE"))
        db.add(Source(org_id=org, type="maps_query", value="school in Dhaka"))  # Rafi's, not Zara's
        await db.commit()
    data = await run(client, h, "zara")
    assert "1 searches in 1 countries" in data["summary"] and await count(Lead) == 0
    await run(client, h, "zara", "live")
    async with sessionmaker()() as db:
        leads = list(await db.scalars(select(Lead).where(Lead.org_id == org)))
        src = (await db.scalars(select(Source).where(Source.type == "global_query"))).one()
    assert [(lead.institution_name, lead.country, lead.phone) for lead in leads] == [("Gulf Dental Clinic", "AE", "971501234567")]
    assert src.last_result.startswith("google_places") and not any("apify" in c and "google" in c for c in world.calls)


async def test_the_chain_falls_back_to_apify(client, world):
    org, h = await setup(client)
    async with sessionmaker()() as db:
        db.add(Source(org_id=org, type="global_query", value="dentist in Dubai", country="AE"))
        await db.commit()
    world.places_status = 403  # the Places key is refused: the next tool takes over
    await run(client, h, "zara", "live")
    async with sessionmaker()() as db:
        leads = list(await db.scalars(select(Lead).where(Lead.org_id == org)))
    assert [lead.institution_name for lead in leads] == ["Desert Dental"] and leads[0].phone == "97142223333"
    assert any("crawler-google-places" in c for c in world.calls)


async def test_feeds_are_read_and_octoparse_rows_marked_after_saving(client, world):
    org, h = await setup(client)
    async with sessionmaker()() as db:
        db.add(Source(org_id=org, type="octoparse_task", value="task-1", country="SA"))
        db.add(Source(org_id=org, type="webscraper_sitemap", value="55", country="QA"))
        await db.commit()
    await run(client, h, "zara", "live")
    async with sessionmaker()() as db:
        leads = {lead.institution_name: lead for lead in await db.scalars(select(Lead).where(Lead.org_id == org))}
        ws = (await db.scalars(select(Source).where(Source.type == "webscraper_sitemap"))).one()
    assert set(leads) == {"Riyadh Dental Care", "Doha Smile Clinic"}
    assert leads["Riyadh Dental Care"].phone == "966112345678" and leads["Doha Smile Clinic"].country == "QA"
    assert world.octo_marked == 1 and ws.options["last_job_id"] == 7
    await run(client, h, "zara", "live")  # the same Web Scraper job is not read twice
    assert sum("scraping-job/7/json" in c for c in world.calls) == 1


async def test_sources_api_needs_a_country_abroad(client, world):
    org, h = await setup(client)
    bad = [{"type": "global_query", "value": "dentist in Dubai"}, {"type": "global_query", "value": "x", "country": "BD"},
           {"type": "global_query", "value": "x", "country": "ZZ"}, {"type": "webscraper_sitemap", "value": "abc"}]
    for body in bad:
        assert (await client.post(f"{API}/sources", headers=h, json=body)).status_code == 422, body
    r = await client.post(f"{API}/sources", headers=h, json={"type": "webscraper_sitemap", "value": "55", "country": "qa",
                                                             "options": {"start": True, "start_urls": ["https://a.example", "ftp://x"]}})
    assert r.status_code == 201 and r.json()["country"] == "QA" and r.json()["options"] == {"start": True, "start_urls": ["https://a.example"]}


async def test_laila_holds_what_the_law_forbids(client, world):
    org, h = await setup(client)
    async with sessionmaker()() as db:
        o = await db.get(Organization, org)
        o.address = None
        uk = Lead(org_id=org, ref="UK1", institution_name="London Dental", country="GB", stage="approval", dedupe_key="a")
        us = Lead(org_id=org, ref="US1", institution_name="NY Dental", country="US", stage="approval", dedupe_key="b")
        db.add_all([uk, us])
        await db.flush()
        db.add(Message(org_id=org, lead_id=uk.id, channel="email", to_addr="owner@gmail.com", subject="Hello", body="Hi",
                       status="approved", meta={}))
        db.add(Message(org_id=org, lead_id=us.id, channel="email", to_addr="info@nydental.example", subject="Re: hi",
                       body="Hi", status="approved", meta={}))
        await db.commit()
    await run(client, h, "laila", "live")
    async with sessionmaker()() as db:
        msgs = {m.to_addr: m for m in await db.scalars(select(Message))}
    uk_c, us_c = msgs["owner@gmail.com"].meta["compliance"], msgs["info@nydental.example"].meta["compliance"]
    assert uk_c["block"] and uk_c["law"] == "GDPR / PECR" and any("personal mailbox" in i for i in uk_c["issues"])
    assert us_c["block"] and any("Re:/Fwd:" in i for i in us_c["issues"]) and any("postal address" in i for i in us_c["issues"])
    lead = Lead(country="US")
    ok = laila.check(Message(to_addr="info@x.example", subject="Hello", kind="first", body="b"), lead,
                     Organization(name="D", address="1 Main St, Dhaka"), has_unsubscribe_link=True)
    assert not ok["block"] and ok["issues"] == []


async def test_kabir_finds_contacts_and_moves_a_lead_back_in_line(client, world):
    org, h = await setup(client, keys=("google_places",))
    async with sessionmaker()() as db:
        db.add(Lead(org_id=org, ref="K1", institution_name="Gulf Dental Clinic", city="Dubai", country="AE",
                    stage="needs_check", gate_fail_reason="no email or phone found", dedupe_key="k1"))
        await db.commit()
    await run(client, h, "kabir", "live")
    async with sessionmaker()() as db:
        lead = (await db.scalars(select(Lead).where(Lead.ref == "K1"))).one()
        contacts = list(await db.scalars(select(Contact).where(Contact.lead_id == lead.id)))
    assert lead.website == "https://gulfdental.example" and lead.phone == "971501234567"
    assert lead.email == "hello@gulfdental.example" and lead.stage == "qualified" and lead.whatsapp == "971501234567"
    assert contacts and contacts[0].email == "hello@gulfdental.example"


async def test_sumon_tidies_and_proposes_merges(client, world):
    org, h = await setup(client, keys=())
    async with sessionmaker()() as db:
        a = Lead(org_id=org, ref="A1", institution_name="Gulf  Dental ", website="https://gulf.example", stage="contacted",
                 dedupe_key="gulf.example", email="INFO@GULF.EXAMPLE ")
        b = Lead(org_id=org, ref="B1", institution_name="Gulf Dental Clinic", website="http://www.gulf.example/home",
                 stage="new", dedupe_key="x", phone="+971 50 123 4567", country="AE")
        c = Lead(org_id=org, ref="C1", institution_name="Other", stage="new", dedupe_key="y")
        db.add_all([a, b, c])
        await db.flush()
        db.add(Contact(org_id=org, ref="B1-C1", lead_id=b.id, full_name="Dr Ali", email="ali@gulf.example"))
        await db.commit()
    await run(client, h, "sumon", "live")
    async with sessionmaker()() as db:
        a = (await db.scalars(select(Lead).where(Lead.ref == "A1"))).one()
        props = list(await db.scalars(select(Proposal).where(Proposal.kind == "merge_leads")))
    assert a.institution_name == "Gulf Dental" and a.email == "info@gulf.example"
    assert len(props) == 1 and props[0].payload["keep"] == a.id
    await run(client, h, "sumon", "live")  # the same group is not proposed again
    assert await count(Proposal, Proposal.kind == "merge_leads") == 1
    r = await client.post(f"{API}/proposals/{props[0].id}/approve", headers=h)
    assert r.status_code == 200 and "merged 1 into A1" in r.json()["result"]
    async with sessionmaker()() as db:
        a = (await db.scalars(select(Lead).where(Lead.ref == "A1"))).one()
        b = (await db.scalars(select(Lead).where(Lead.ref == "B1"))).one()
        moved = (await db.scalars(select(Contact).where(Contact.ref == "B1-C1"))).one()
    assert b.stage == "lost" and b.gate_fail_reason == "duplicate of A1" and moved.lead_id == a.id
    assert a.phone == "971501234567" and a.country == "AE"  # what the copy knew fills the kept record's gaps


def test_tools_have_key_tests():
    from app.services.integrations import _TESTERS as TESTS, KINDS

    for kind in ("google_places", "octoparse", "webscraper"):
        assert kind in KINDS and kind in TESTS
    assert json.dumps(places.FIELDS).count("websiteUri") == 1
