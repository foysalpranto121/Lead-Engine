"""The email knowledge base, Tania's style guide and designed (HTML) emails: read safely, never invent, user picks."""

import io
import zipfile

import pytest
from PIL import Image
from sqlalchemy import select

from app.agents import runner, tania
from app.db.models import KnowledgeDoc, Message, Template
from app.db.session import sessionmaker
from app.services import email_design, knowledge
from tests.conftest import login, make_user
import httpx

from app.services import outreach
from tests.test_outreach import GOOD, World, _approved_lead, add_lead, get, setup

API = "/api/v1"


@pytest.fixture
def world(monkeypatch):
    w = World()
    monkeypatch.setattr(runner, "TRANSPORT", httpx.MockTransport(w))
    monkeypatch.setattr(outreach, "in_send_window", lambda rules, now=None, country=None: True)
    return w


def docx_bytes(paragraphs: list[str], doctype: bool = False) -> bytes:
    ns = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
    body = "".join(f"<w:p><w:r><w:t>{p}</w:t></w:r></w:p>" for p in paragraphs)
    head = '<!DOCTYPE x [<!ENTITY a "aaaa">]>' if doctype else ""
    xml = f'<?xml version="1.0"?>{head}<w:document xmlns:w="{ns}"><w:body>{body}</w:body></w:document>'
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("word/document.xml", xml)
    return buf.getvalue()


def pdf_bytes(text: str) -> bytes:
    """A one-page PDF with a line of text, written by hand."""
    stream = f"BT /F1 18 Tf 50 750 Td ({text}) Tj ET".encode()
    objs = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>",
        b"<< /Length " + str(len(stream)).encode() + b" >>\nstream\n" + stream + b"\nendstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    out = b"%PDF-1.4\n"
    offsets = []
    for i, o in enumerate(objs, 1):
        offsets.append(len(out))
        out += f"{i} 0 obj\n".encode() + o + b"\nendobj\n"
    xref = len(out)
    out += f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode()
    out += b"".join(f"{n:010d} 00000 n \n".encode() for n in offsets)
    out += f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF".encode()
    return out


def png_bytes() -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (120, 40), "#5b4cf0").save(buf, "PNG")
    return buf.getvalue()


def test_files_are_read_for_their_words_only():
    got = knowledge.extract("mail.html", b"<html><head><style>p{}</style><script>alert(1)</script></head>"
                                         b"<body><p>Hello <b>parents</b></p><p>Fees online</p></body></html>")
    assert got.text == "Hello parents\n\nFees online" and "alert" not in got.text and got.html
    assert knowledge.extract("brochure.docx", docx_bytes(["Eduvas brochure", "Results in one day"])).text == \
        "Eduvas brochure\nResults in one day"
    assert "Admission made simple" in knowledge.extract("flyer.pdf", pdf_bytes("Admission made simple")).text
    eml = (b"Subject: Our offer\nContent-Type: text/plain; charset=utf-8\n\nDear Principal,\nHere is our offer.\n")
    got = knowledge.extract("old.eml", eml)
    assert got.title == "Our offer" and "Here is our offer." in got.text
    assert knowledge.extract("logo.png", png_bytes()).image
    for name, raw, code in (("x.exe", b"MZ", "unsupported_file"), ("bad.docx", b"not a zip", "unreadable"),
                            ("evil.docx", docx_bytes(["x"], doctype=True), "unreadable"),
                            ("big.txt", b"x" * (knowledge.MAX_FILE_BYTES + 1), "file_too_large")):
        with pytest.raises(knowledge.KnowledgeError, match=code):
            knowledge.extract(name, raw)


def test_designed_email_escapes_everything_and_keeps_safe_links():
    d = email_design.Design(headline="<script>x</script> Hello", paragraphs=["Visit https://eduvas.com/demo?a=1&b=2 now"],
                            highlight="Fast & simple", bars=[{"label": "Before", "value": 12}, {"label": "After", "value": 3}],
                            chart_title="Hours", stats=[{"value": "3 days", "label": "to 1 hour"}], button_label="Book")
    page = email_design.render(d, brand="#ff0000", company="Eduvas <b>", button_url="javascript:alert(1)",
                               unsubscribe_url="https://app.example/u/x", lang="en")
    assert "<script>" not in page and "&lt;script&gt;" in page and "Eduvas &lt;b&gt;" in page
    assert "javascript:" not in page and ">Book<" not in page  # no safe link, no button
    assert 'href="https://eduvas.com/demo?a=1&amp;b=2"' in page and "#ff0000" in page and "Unsubscribe" in page
    page = email_design.render(d, brand="red; x", company="E", button_url="https://cal.example/demo")
    assert ">Book</a>" in page and "#5b4cf0" in page  # a bad colour falls back to the default


def test_tania_never_invents_numbers():
    d = email_design.Design(stats=[{"value": "40%", "label": "less work"}, {"value": "3", "label": "days"}],
                            bars=[{"label": "Before", "value": 12}, {"label": "After", "value": 2}], chart_title="Hours")
    kept = tania.keep_true_numbers(d, "Result cards took 3 days. Teachers spent 12 hours, now 2 hours.")
    assert [s.value for s in kept.stats] == ["3"] and [b.value for b in kept.bars] == [12, 2]
    d = email_design.Design(bars=[{"label": "Before", "value": 12}, {"label": "After", "value": 5}], chart_title="H")
    kept = tania.keep_true_numbers(d, "Teachers spent 12 hours.")
    assert kept.bars == [] and kept.chart_title == ""  # one bar is not a comparison


async def test_knowledge_base_guide_and_design_flow(client, world):
    org, h = await setup(client)
    # material: an upload, a paste, a picture
    r = await client.post(f"{API}/knowledge/upload", headers=h, data={"kind": "brand"},
                          files={"file": ("brochure.pdf", pdf_bytes("Results in one day, not three"), "application/pdf")})
    assert r.status_code == 201, r.text
    r = await client.post(f"{API}/knowledge/paste", headers=h,
                          json={"title": "Our best email", "kind": "example", "text": "Dear Principal,\nWe help schools. Result cards take 3 days by hand and 1 day with us."})
    assert r.status_code == 201
    r = await client.post(f"{API}/knowledge/upload", headers=h, files={"file": ("logo.png", png_bytes(), "image/png")})
    assert r.status_code == 201 and r.json()["kind"] == "image" and r.json()["image_url"].endswith(".png")
    logo_id = r.json()["id"]
    assert (await client.post(f"{API}/knowledge/upload", headers=h,
                              files={"file": ("x.exe", b"MZ", "application/octet-stream")})).status_code == 422
    listed = (await client.get(f"{API}/knowledge", headers=h)).json()
    assert len(listed["items"]) == 3 and listed["guide"] is None

    # Tania's dry run plans the guide; her live run writes it from the material
    await runner.run_agent(org, "tania", trigger="manual", mode="dry_run")
    world.ai_answers.append({"summary": "Short, warm, concrete.", "tone": "Polite", "structure": ["Greet", "One fact", "Ask"],
                             "subjects": ["{school}: results in a day"], "do": ["Use one fact"], "dont": ["No hype"],
                             "phrases": ["Results in one day, not three"], "plain_or_designed": "Plain first",
                             "design": "Purple header", "brand_color": "#6a3de8"})
    await runner.run_agent(org, "tania", trigger="manual", mode="live")
    guide = (await client.get(f"{API}/knowledge", headers=h)).json()["guide"]
    assert guide["source"] == "agent" and "Results in one day" in guide["text"] and guide["brand_color"] == "#6a3de8"

    # a person edits it: Tania leaves it alone from then on
    r = await client.put(f"{API}/knowledge/guide", headers=h, json={"text": "Write like a friendly principal.",
                                                                     "logo_id": logo_id, "brand_color": "#123456"})
    assert r.status_code == 200 and r.json()["source"] == "person"
    assert (await client.put(f"{API}/knowledge/guide", headers=h, json={"brand_color": "blue"})).status_code == 422
    async with sessionmaker()() as db:
        assert not await tania.guide_due(db, org)
    preview = (await client.post(f"{API}/knowledge/preview", headers=h, json={})).json()["html"]
    assert "#123456" in preview and ".png" in preview
    tpl_preview = (await client.post(f"{API}/knowledge/preview", headers=h,
                                     json={"text": "Dear {{name}},\n\nA <b>bold</b> idea."})).json()["html"]
    assert "{{name}}" in tpl_preview and "&lt;b&gt;bold&lt;/b&gt;" in tpl_preview and "Less paperwork" not in tpl_preview

    # Sadia now writes by the guide
    lead_id, msg_id = await _approved_lead(client, world, org, h)
    assert "Write like a friendly principal." in world.prompts[-1]
    # the person picks: designed HTML, made by Tania now
    world.ai_answers.append({"preheader": "Results in a day", "headline": "Results in one day", "greeting": "Dear Principal,",
                             "paragraphs": ["Your results are posted as PDF notices."], "highlight": "Results in one day, not three",
                             "points": [], "chart_title": "Days for result cards",
                             "bars": [{"label": "Today", "value": 3}, {"label": "With us", "value": 1}],
                             "stats": [{"value": "99%", "label": "made up"}], "button_label": "Book a demo",
                             "closing": ["Best regards,", "Rahim"]})
    r = await client.post(f"{API}/messages/{msg_id}/design", headers=h)
    assert r.status_code == 200, r.text
    assert r.json()["meta"]["format"] == "html"
    m = await get(Message, msg_id)
    assert m.meta["design"]["stats"] == []  # "99%" is in no source
    assert [b["value"] for b in m.meta["design"]["bars"]] == [3, 1]
    html_page = (await client.get(f"{API}/messages/{msg_id}/html", headers=h)).json()["html"]
    assert "Results in one day" in html_page and "#123456" in html_page

    # Imran sends what the person picked: HTML here; back to plain sends plain
    await runner.run_agent(org, "imran", trigger="manual", mode="live")
    sent = world.emails[-1]["body"]
    assert "Results in one day" in sent["htmlContent"] and "<!doctype html>" in sent["htmlContent"]
    assert "unsubscribe" in sent["textContent"]

    # a plain user cannot touch the knowledge base
    await make_user(org, "plain@x.com")
    u = await login(client, "plain@x.com")
    assert (await client.get(f"{API}/knowledge", headers=u)).status_code == 403


async def test_template_format_sets_the_draft_default(client, world):
    org, h = await setup(client)
    async with sessionmaker()() as db:
        t = (await db.scalars(select(Template).where(Template.org_id == org, Template.ref == "email_en_1"))).one()
        tid = t.id
    r = await client.put(f"{API}/templates/{tid}", headers=h, json={"format": "html"})
    assert r.status_code == 200 and r.json()["format"] == "html"
    await add_lead(org)
    world.ai_answers.append(GOOD)
    await runner.run_agent(org, "sadia", trigger="manual", mode="live")
    async with sessionmaker()() as db:
        m = (await db.scalars(select(Message).where(Message.org_id == org, Message.channel == "email"))).one()
    assert m.meta["format"] == "html"
    # Tania's queue holds it (designed versions only for emails marked HTML)
    async with sessionmaker()() as db:
        assert [x.id for x, _ in await tania.design_queue(db, org)] == [m.id]
    r = await client.patch(f"{API}/messages/{m.id}", headers=h, json={"format": "plain"})
    assert r.json()["meta"]["format"] == "plain"
    async with sessionmaker()() as db:
        assert await db.scalar(select(KnowledgeDoc.id)) is None
