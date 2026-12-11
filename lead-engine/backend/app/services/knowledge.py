"""The email knowledge base: turning an uploaded file into text the agents can read, and handing them the parts
that fit in a prompt. Nothing here runs a document's code: HTML is only read for its words (and shown to people
in a sandboxed preview), Word and PDF files are read for their text."""

from __future__ import annotations

import email
import email.policy
import io
import re
import zipfile
from dataclasses import dataclass
from html.parser import HTMLParser
from xml.etree import ElementTree

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import KnowledgeDoc

MAX_FILE_BYTES = 10 * 1024 * 1024
MAX_TEXT = 200_000
MAX_DOCS = 200
KINDS = ("guide", "example", "product", "brand", "image", "other")
IMAGE_EXT = (".png", ".jpg", ".jpeg", ".webp", ".gif")
TEXT_EXT = (".txt", ".md", ".csv")


class KnowledgeError(ValueError):
    pass


class _Text(HTMLParser):
    """Words of an HTML document, with line breaks where blocks end. Scripts and styles are skipped."""

    BLOCK = {"p", "div", "br", "tr", "li", "h1", "h2", "h3", "h4", "h5", "h6", "table", "section", "td"}

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self._skip = 0

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style", "head", "title"):
            self._skip += 1
        elif tag in self.BLOCK:
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag in ("script", "style", "head", "title"):
            self._skip = max(0, self._skip - 1)
        elif tag in self.BLOCK:
            self.parts.append("\n")

    def handle_data(self, data):
        if not self._skip:
            self.parts.append(data)


def html_text(html: str) -> str:
    p = _Text()
    p.feed(html)
    return tidy("".join(p.parts))


def tidy(text: str) -> str:
    text = text.replace("\r\n", "\n").replace("\xa0", " ")
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n[ \t]+", "\n", text)
    return re.sub(r"\n{3,}", "\n\n", text).strip()[:MAX_TEXT]


def docx_text(raw: bytes) -> str:
    """The paragraphs of a Word file (word/document.xml), without any extra library."""
    try:
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            info = z.getinfo("word/document.xml")
            if info.file_size > 30 * 1024 * 1024:
                raise KnowledgeError("file_too_large")
            xml = z.read(info)
    except (zipfile.BadZipFile, KeyError) as exc:
        raise KnowledgeError("unreadable") from exc
    if b"<!DOCTYPE" in xml[:4000] or b"<!ENTITY" in xml[:4000]:
        raise KnowledgeError("unreadable")  # a real Word file has neither; refusing them stops entity tricks
    ns = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
    root = ElementTree.fromstring(xml)
    lines = []
    for para in root.iter(f"{ns}p"):
        lines.append("".join(t.text or "" for t in para.iter(f"{ns}t")))
    return tidy("\n".join(lines))


def pdf_text(raw: bytes) -> str:
    from pypdf import PdfReader
    from pypdf.errors import PdfReadError

    try:
        reader = PdfReader(io.BytesIO(raw))
        if reader.is_encrypted:
            raise KnowledgeError("pdf_locked")
        pages = [page.extract_text() or "" for page in reader.pages[:200]]
    except (PdfReadError, ValueError, KeyError) as exc:
        raise KnowledgeError("unreadable") from exc
    return tidy("\n\n".join(pages))


def eml_parts(raw: bytes) -> tuple[str, str | None, str]:
    """(text, html, subject) of a saved email (.eml)."""
    msg = email.message_from_bytes(raw, policy=email.policy.default)
    subject = str(msg.get("subject") or "")
    html_part = msg.get_body(preferencelist=("html",))
    text_part = msg.get_body(preferencelist=("plain",))
    html = html_part.get_content() if html_part is not None else None
    text = text_part.get_content() if text_part is not None else (html_text(html) if html else "")
    return tidy(text), html, subject


@dataclass
class Extracted:
    text: str
    html: str | None = None
    image: bool = False
    title: str | None = None


def extract(filename: str, raw: bytes) -> Extracted:
    """Reads an uploaded file. Raises KnowledgeError for what it cannot read."""
    if len(raw) > MAX_FILE_BYTES:
        raise KnowledgeError("file_too_large")
    name = filename.lower()
    if name.endswith(IMAGE_EXT):
        return Extracted(text="", image=True)
    if name.endswith(TEXT_EXT):
        return Extracted(text=tidy(raw.decode("utf-8", errors="replace")))
    if name.endswith((".html", ".htm")):
        html = raw.decode("utf-8", errors="replace")
        return Extracted(text=html_text(html), html=html[:MAX_TEXT])
    if name.endswith(".docx"):
        return Extracted(text=docx_text(raw))
    if name.endswith(".pdf"):
        return Extracted(text=pdf_text(raw))
    if name.endswith(".eml"):
        text, html, subject = eml_parts(raw)
        return Extracted(text=text, html=html[:MAX_TEXT] if html else None, title=subject or None)
    raise KnowledgeError("unsupported_file")


# ---------- what the agents read ----------

async def style_guide(db: AsyncSession, org_id: int) -> KnowledgeDoc | None:
    return await db.scalar(select(KnowledgeDoc).where(KnowledgeDoc.org_id == org_id, KnowledgeDoc.kind == "style_guide"))


async def library(db: AsyncSession, org_id: int) -> list[KnowledgeDoc]:
    """The company's own material, newest first (the guide and pictures are not reading material)."""
    return list(await db.scalars(select(KnowledgeDoc).where(
        KnowledgeDoc.org_id == org_id, KnowledgeDoc.active.is_(True),
        KnowledgeDoc.kind.not_in(("style_guide", "image"))).order_by(KnowledgeDoc.created_at.desc())))


def excerpts(docs: list[KnowledgeDoc], budget: int = 9000, per_doc: int = 2500) -> str:
    """As much of the material as fits, every document a little, guides and examples first."""
    order = {"guide": 0, "brand": 1, "example": 2, "product": 3, "other": 4}
    out: list[str] = []
    left = budget
    for d in sorted(docs, key=lambda d: order.get(d.kind, 9)):
        if left <= 200:
            break
        piece = d.text[: min(per_doc, left)].strip()
        if piece:
            out.append(f"### {d.title} ({d.kind})\n{piece}")
            left -= len(piece)
    return "\n\n".join(out)


def guide_brief(guide: KnowledgeDoc | None, limit: int = 1600) -> str:
    """The style guide, short enough to go into every writing prompt."""
    return (guide.text or "").strip()[:limit] if guide and guide.active else ""
