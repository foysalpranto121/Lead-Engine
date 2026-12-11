"""The n8n rules ported to Python: rotation and budget, Maps / Facebook / bdjobs parsing, dedupe, roles,
the intent score and the qualified gate, and the website reader."""

from datetime import UTC, datetime, timedelta



import httpx
import pytest

from app.agents import qualify_logic as Q
from app.agents import scout_logic as S
from app.services import crawler
from app.services.profile import EDUCATION, EDUCATION_PRODUCT
from app.services.rules import EMPTY_PRODUCT, Catalog, RoleMatcher, Rules

# These tests are Eduvas's: a company selling to schools, with its old fallback product.
EDU_CATALOG = Catalog([], {**EMPTY_PRODUCT, **EDUCATION_PRODUCT, "product_id": "eduvas"})

NOW = datetime(2026, 12, 4, 12, 0, tzinfo=UTC)
ROLES = RoleMatcher([
    ("Principal", "P1", "head teacher, headmaster, chairman"),
    ("Vice Principal", "P2", "assistant head"),
    ("Teacher", "P3", ""),
])


def src(i, t, v, last=None, active=True):
    return {"id": i, "type": t, "value": v, "active": active, "last_run_at": last}


def usage(used: float, limit: float = 5.0, day_of_30: int = 15) -> dict:
    start = NOW - timedelta(days=day_of_30)
    return {"limits": {"maxMonthlyUsageUsd": limit}, "current": {"monthlyUsageUsd": used},
            "monthlyUsageCycle": {"startAt": start.isoformat(), "endAt": (start + timedelta(days=30)).isoformat()}}


def test_plan_rotates_searches_and_paces_the_apify_budget():
    sources = [
        src(1, "maps_query", "school in Savar", last=NOW - timedelta(days=40)),
        src(2, "maps_query", "college in Gazipur"),  # never ran: goes first
        src(3, "maps_query", "madrasa in Sylhet", last=NOW - timedelta(days=3)),  # ran lately: waits
        src(4, "maps_query", "off one", active=False),
        src(5, "fb_search", "kindergarten Dhaka"),
        src(6, "maps_max_per_query", "20"),
        src(7, "bdjobs_query", "school"),
    ]
    rules = Rules({"maps_queries_per_run": "2", "fb_search_per_run": "1", "apify_run_budget": "0.6"})
    plan = S.plan_sources(sources, rules, usage(1.0), NOW)
    assert plan["maps_queries"] == ["college in Gazipur", "school in Savar"]
    assert plan["fb_queries"] == ["kindergarten Dhaka"]
    assert plan["allowance"] == 0.6  # pace allows 5 x 16/30 - 1 = 1.67; the run cap is 0.6
    assert plan["caps"]["maps"] == 0.5  # Maps has a $0.50 minimum
    assert 0 < plan["estimate_usd"] <= plan["allowance"] + 1e-9
    # Spent ahead of the month: nothing runs, everything waits for budget.
    tight = S.plan_sources(sources, rules, usage(2.9, day_of_30=15), NOW)
    assert tight["allowance"] == 0 and tight["maps_queries"] == [] and tight["waiting"]
    # Usage unknown: up to the run cap.
    assert S.plan_sources(sources, rules, None, NOW)["allowance"] == 0.6


def test_maps_places_become_education_leads_with_n8n_keys():
    places = [
        {"title": "Sunrise School", "categoryName": "School", "website": "https://www.sunrise.edu.bd/home",
         "city": "Dhaka", "countryCode": "BD", "phone": "+880 1711-000001", "url": "https://maps/1"},
        {"title": "Moon Kindergarten", "categoryName": "Preschool", "website": "https://facebook.com/moonkg",
         "city": "Savar", "phoneUnformatted": "01811000002"},
        {"title": "Shoe Shop", "categoryName": "Shoe store", "website": "shoes.com"},
        {"title": "Closed College", "categoryName": "College", "permanentlyClosed": True},
    ]
    leads = S.normalize_maps(places, EDUCATION)
    assert [ld["institution_name"] for ld in leads] == ["Sunrise School", "Moon Kindergarten"]
    a, b = leads
    assert a["dedupe_key"] == "sunrise.edu.bd" and a["phone"] == "8801711000001"
    assert b["website"] == "" and b["fb_page_url"] == "https://facebook.com/moonkg"
    assert b["dedupe_key"] == "moon kindergarten|savar"


def test_dedupe_knows_old_and_new_key_forms_and_stacks_repeats():
    known = S.Known([{"dedupe_key": "sunrise.edu.bd"}, {"dedupe_key": "learnease mirpur"}])
    cands = [
        {"dedupe_key": "SUNRISE.edu.bd", "post_text": "a"},
        {"dedupe_key": "learnease mirpur|", "post_text": "b"},  # the import page wrote it as plain words
        {"dedupe_key": "new school|dhaka", "post_text": "c"},
        {"dedupe_key": "new school|dhaka", "post_text": "d"},
    ]
    out = S.dedupe(cands, known)
    assert len(out) == 1 and out[0]["signal_count"] == 2 and "c\n---\nd" in out[0]["post_text"]


def test_bdjobs_cards_name_the_school_and_skip_software_firms():
    lines = ["Jobs", "10 20 30",
             "Accounts Officer", "Green Valley School", "Some text", "Dhaka", "Deadline 31 Dec 2026", "Deadline: 31 Dec 2026",
             "Principal - REAZ Public School I Narayanganj", "ABC Group", "Narayanganj", "Deadline 20 Dec 2026",
             "Deadline: x",
             "Developer", "EduSoft Solutions Academy", "Dhaka", "Deadline 10 Dec 2026"]
    jobs = S.parse_bdjobs(lines, "school", S.Known([]), EDUCATION)
    assert [j["institution_name"] for j in jobs] == ["Green Valley School", "REAZ Public School"]
    assert "IT, admin, accounts" in jobs[0]["post_text"]
    assert jobs[1]["dedupe_key"] == "reaz public school|narayanganj" and jobs[1]["is_new"]


def test_facebook_search_keeps_school_pages_that_can_be_reached():
    known = S.Known([{"dedupe_key": "x", "fb_page_url": "https://facebook.com/oldschool"}])
    results = [
        {"url": "https://www.facebook.com/brightschool", "name": "Bright School Mirpur", "id": "100012345678",
         "facebookUrl": "https://facebook.com/search/pages?q=school+mirpur"},
        {"url": "https://facebook.com/brightschool.alumni", "name": "Bright School Alumni"},
        {"url": "https://facebook.com/oldschool", "name": "Old School"},
    ]
    found = S.new_fb_pages(results, known, EDUCATION)
    assert [f["name"] for f in found] == ["Bright School Mirpur"] and found[0]["query"] == "school mirpur"
    pages = [{"facebookUrl": "https://www.facebook.com/brightschool", "title": "Bright School", "phone": "01911000003",
              "categories": ["School"], "address": "Mirpur 10, Dhaka", "likes": 1200}]
    leads = S.normalize_fb_search(found, pages, EDUCATION)
    assert leads[0]["dedupe_key"] == "fb:100012345678" and leads[0]["city"] == "Dhaka"
    assert leads[0]["phone"] == "8801911000003"


def test_role_priority_uses_whole_words_longest_first():
    assert ROLES.priority("Vice Principal") == "P2"
    assert ROLES.priority("Principal & Chairman") == "P1"
    assert ROLES.priority("Principalship office") == ""
    assert ROLES.priority("Senior Teacher") == "P3"


def ai_answer(**more) -> dict:
    base = {"best_product_id": "eduvas", "is_target_customer": True, "need_score": 30, "urgency_score": 5,
            "who_score": 0, "observations": ["results are posted as PDF", "admission at the office"],
            "ai_reason": "basic site", "people": [{"full_name": "Dr. Rahim", "role": "Principal", "email": ""}]}
    return {**base, **more}


def site(**more) -> dict:
    return {"ok": True, "emails": [{"email": "info@sunrise.edu.bd", "mx": True}], "phones": ["8801711000001"], **more}


LISTING = {"institution_name": "Sunrise School", "signal_type": "listing", "signal_count": 1,
           "website": "https://sunrise.edu.bd", "source": "google_maps"}


def test_listing_with_office_contact_qualifies_like_n8n():
    rules = Rules({})
    scored = Q.score(LISTING, ai_answer(), site(), rules, ROLES, EDU_CATALOG, NOW, EDUCATION)
    L = scored["lead"]
    assert (L["need_score"], L["urgency_score"], L["who_score"]) == (30, 5, 30)  # who: a P1 was named
    assert L["intent_score"] == 65 and L["intent_label"] == "Warm"
    assert L["email"] == "info@sunrise.edu.bd" and L["email_status"] == "mx_ok"
    assert L["notes"].startswith("Noticed: results are posted as PDF")
    assert scored["needs_hunter"] and scored["domain"] == "sunrise.edu.bd"
    g = Q.gate({**LISTING, **L}, scored, scored["contacts"], rules, ROLES, NOW)
    assert g["status"] == "qualified"
    assert g["lead"]["top_contact_name"] == "Dr. Rahim" and g["lead"]["top_contact_priority"] == "P1"
    assert g["lead"]["whatsapp"] == "8801711000001"


def test_existing_school_system_makes_a_listing_cold():
    scored = Q.score(LISTING, ai_answer(has_existing_system=True, existing_system_name="Eduman", need_score=5),
                     site(), Rules({}), ROLES, EDU_CATALOG, NOW, EDUCATION)
    assert scored["cold"] and scored["lead"]["ai_reason"].startswith("Already uses a similar system (Eduman).")


def test_not_a_customer_is_cold_and_hunter_is_not_asked():
    scored = Q.score(LISTING, ai_answer(is_target_customer=False), site(), Rules({}), ROLES, EDU_CATALOG, NOW, EDUCATION)
    assert scored["cold"] and not scored["needs_hunter"]


def test_a_post_without_a_decision_maker_needs_a_check():
    post = {"institution_name": "Delta College", "signal_type": "pain", "signal_count": 2,
            "post_date": NOW - timedelta(days=40), "source": "facebook"}
    answer = ai_answer(need_score=35, urgency_score=20, people=[])
    scored = Q.score(post, answer, {"ok": False}, Rules({}), ROLES, EDU_CATALOG, NOW, EDUCATION)
    L = scored["lead"]
    assert L["stack_bonus"] == 10 and L["decay_penalty"] == 20  # two signals; posted 40 days ago
    g = Q.gate({**post, **L}, scored, scored["contacts"], Rules({}), ROLES, NOW)
    assert g["status"] == "nurture"  # no decision maker and no way to reach them: two fails
    assert "no P1/P2 decision maker with contact" in g["lead"]["gate_fail_reason"]


def test_score_answer_schema_is_lenient_on_types_but_needs_scores():
    ok = Q.ScoreAnswer.model_validate({"need_score": "12", "urgency_score": 3, "who_score": 0, "student_count": "n/a",
                                       "people": [{"full_name": None, "role": "Principal"}, "junk"]})
    assert ok.need_score == 12 and ok.student_count is None and len(ok.people) == 1
    with pytest.raises(ValueError):
        Q.ScoreAnswer.model_validate({"need_score": 1})


# ---------- the website reader ----------

HOME = """<html><head><title>Sunrise School &amp; College</title></head><body>
<a href="/contact-us">Contact</a> <a href="/principal-message">Principal's message</a>
<a href="https://facebook.com/sunriseschool?ref=x">fb</a> <a href="/notice.pdf">Notice</a>
<p>Welcome</p><script>var x = "hidden@x.com";</script>
<footer>© 2015 Sunrise. Developed by Old IT Ltd | Call 01711-000001</footer></body></html>"""
CONTACT = """<html><body><h1>Contact</h1><p>Email: info@sunrise.edu.bd, logo@2x.png, noreply@sunrise.edu.bd</p>
<p>Phone: +880 2-9123456</p><a href="mailto:principal@sunrise.edu.bd">mail</a>""" + "<p>x</p>" * 60 + "</body></html>"


def test_text_contacts_links_and_hints():
    assert "hidden@x.com" not in crawler.html_to_text(HOME)
    emails = crawler.extract_emails(CONTACT, crawler.html_to_text(CONTACT))
    assert emails == ["principal@sunrise.edu.bd", "info@sunrise.edu.bd"]
    phones = crawler.extract_phones(HOME + CONTACT, crawler.html_to_text(HOME + CONTACT))
    assert phones[0] == "8801711000001" and "88029123456" in phones
    links = crawler.pick_links(HOME, "https://sunrise.edu.bd/", 4)
    assert [link["kind"] for link in links] == ["contact", "leadership"]
    hints = crawler.extract_hints(HOME, crawler.html_to_text(HOME), EDUCATION.system_pattern())
    assert hints["copyright_year"] == 2015 and hints["powered_by"] == ["Developed by Old IT Ltd"]


async def test_read_site_reads_useful_pages_first(monkeypatch):
    async def public(_host):
        return None

    async def mx(_domain):
        return True

    monkeypatch.setattr(crawler, "_public_host", public)
    monkeypatch.setattr(crawler, "has_mx", mx)
    pages = {"/": HOME + "<p>pad</p>" * 40, "/contact-us": CONTACT, "/principal-message": "<p>Our principal</p>" * 30}

    def handler(request: httpx.Request) -> httpx.Response:
        body = pages.get(request.url.path)
        if body is None:
            return httpx.Response(404)
        return httpx.Response(200, text=body, headers={"content-type": "text/html; charset=utf-8"})

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        out = await crawler.read_site(client, "https://sunrise.edu.bd/", 4)
    assert out["ok"] and out["title"] == "Sunrise School & College"
    assert [p["kind"] for p in out["pages"]] == ["contact", "leadership", "home"]
    assert out["text"].startswith("### [contact]")
    assert {"email": "info@sunrise.edu.bd", "mx": True} in out["emails"]
    assert out["facebook"] == ["https://facebook.com/sunriseschool"]


async def test_private_addresses_are_refused():
    for host in ("127.0.0.1", "10.0.0.8", "192.168.1.1", "[::1]", "169.254.169.254"):
        with pytest.raises(crawler.Refused):
            await crawler._public_host(host)
    async with httpx.AsyncClient() as client:
        page = await crawler.get_page(client, "http://127.0.0.1:8000/api/v1/health")
    assert page["html"] == "" and "private" in page["error"]


async def test_bot_protection_pages_are_left_alone(monkeypatch):
    async def public(_host):
        return None

    monkeypatch.setattr(crawler, "_public_host", public)

    def handler(_request):
        return httpx.Response(200, text="<html><title>Just a moment...</title>" + "x" * 500,
                              headers={"content-type": "text/html"})

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        page = await crawler.get_page(client, "https://www.bdjobs.com/h/jobs?txtsearch=school")
    assert page["html"] == "" and page["error"] == "blocked by bot protection"
