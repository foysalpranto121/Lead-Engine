"""Designed (HTML) emails: a responsive layout filled from a small "design" made of blocks.

The layout is adapted from "Responsive HTML Email Template" by Lee Munroe:
https://github.com/leemunroe/responsive-html-email-template

    The MIT License (MIT)
    Copyright (c) [2013] [Lee Munroe]
    Permission is hereby granted, free of charge, to any person obtaining a copy of this software and associated
    documentation files (the "Software"), to deal in the Software without restriction, including without limitation
    the rights to use, copy, modify, merge, publish, distribute, sublicense, and/or sell copies of the Software, and
    to permit persons to whom the Software is furnished to do so, subject to the following conditions:
    The above copyright notice and this permission notice shall be included in all copies or substantial portions
    of the Software.
    THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR IMPLIED, INCLUDING BUT NOT LIMITED TO
    THE WARRANTIES OF MERCHANTABILITY, FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
    AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER LIABILITY, WHETHER IN AN ACTION OF
    CONTRACT, TORT OR OTHERWISE, ARISING FROM, OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS
    IN THE SOFTWARE.

An AI never writes HTML here: Tania returns words and numbers (the design), and this module escapes every one of
them into fixed, email-safe markup (tables and inline styles, which Gmail and Outlook show). Links must be
http(s), mailto or wa.me; anything else is dropped.
"""

from __future__ import annotations

import html
import re
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator

FONT = "Helvetica, Arial, sans-serif"
HEX = re.compile(r"^#[0-9a-fA-F]{6}$")


def esc(s: Any) -> str:
    return html.escape(str(s or ""), quote=True)


def safe_url(u: str | None) -> str | None:
    u = str(u or "").strip()
    if re.match(r"^(https?://|mailto:)[^\s<>\"']+$", u, re.I):
        return u
    return None


def colour(c: str | None, default: str = "#5b4cf0") -> str:
    return c if c and HEX.match(c) else default


class Bar(BaseModel):
    model_config = ConfigDict(extra="ignore")
    label: str = Field(default="", max_length=60)
    value: float = 0
    note: str = Field(default="", max_length=40)

    @field_validator("label", "note", mode="before")
    @classmethod
    def _cut(cls, v):
        return str(v or "")[:60]


class Stat(BaseModel):
    model_config = ConfigDict(extra="ignore")
    value: str = Field(default="", max_length=20)
    label: str = Field(default="", max_length=50)

    @field_validator("value", "label", mode="before")
    @classmethod
    def _cut(cls, v):
        return str(v or "")[:50]


class Design(BaseModel):
    """What a designed email says, block by block. Every part is optional except the paragraphs."""

    model_config = ConfigDict(extra="ignore")
    preheader: str = ""
    headline: str = ""
    greeting: str = ""
    paragraphs: list[str] = []
    highlight: str = ""
    points: list[str] = []
    chart_title: str = ""
    bars: list[Bar] = []
    stats: list[Stat] = []
    button_label: str = ""
    closing: list[str] = []

    @field_validator("preheader", "headline", "greeting", "highlight", "chart_title", "button_label", mode="before")
    @classmethod
    def _text(cls, v):
        return str(v or "").strip()[:400]

    @field_validator("paragraphs", "points", "closing", mode="before")
    @classmethod
    def _lines(cls, v):
        return [str(x).strip()[:1200] for x in v if str(x or "").strip()][:8] if isinstance(v, list) else []

    @field_validator("bars", mode="before")
    @classmethod
    def _bars(cls, v):
        return [b for b in v if isinstance(b, dict)][:6] if isinstance(v, list) else []

    @field_validator("stats", mode="before")
    @classmethod
    def _stats(cls, v):
        return [s for s in v if isinstance(s, dict)][:3] if isinstance(v, list) else []


def from_plain(body: str) -> Design:
    """A design made from a plain draft with no AI: its paragraphs, the first line as the greeting."""
    paras = [p.strip() for p in re.split(r"\n\s*\n", body or "") if p.strip()]
    greeting = paras.pop(0) if paras and len(paras[0]) < 80 and paras[0].rstrip().endswith((",", "،")) else ""
    return Design(greeting=greeting, paragraphs=paras)


def _p(text: str, *, size: int = 16, color: str = "#1f2430", weight: str = "normal", margin: int = 16) -> str:
    lines = "<br>".join(esc(x) for x in str(text).split("\n"))
    return (f'<p style="font-family:{FONT};font-size:{size}px;line-height:1.55;font-weight:{weight};color:{color};'
            f'margin:0;margin-bottom:{margin}px;">{_links(lines)}</p>')


_URL = re.compile(r"(https?://[^\s<]+[^\s<.,;:!?)\]])")


def _links(escaped: str) -> str:
    """Makes the bare http(s) links in already-escaped text clickable."""
    return _URL.sub(lambda m: f'<a href="{m.group(1)}" style="color:#5b4cf0;" target="_blank">{m.group(1)}</a>', escaped)


def _button(label: str, url: str, brand: str) -> str:
    return (
        '<table role="presentation" border="0" cellpadding="0" cellspacing="0" style="border-collapse:separate;'
        'margin:4px 0 20px 0;"><tr>'
        f'<td style="border-radius:8px;text-align:center;background-color:{brand};" align="center" bgcolor="{brand}">'
        f'<a href="{esc(url)}" target="_blank" style="border:solid 2px {brand};border-radius:8px;display:inline-block;'
        f'font-family:{FONT};font-size:16px;font-weight:bold;margin:0;padding:12px 26px;text-decoration:none;'
        f'background-color:{brand};color:#ffffff;">{esc(label)}</a></td></tr></table>'
    )


def _highlight(text: str, brand: str) -> str:
    return (
        '<table role="presentation" width="100%" border="0" cellpadding="0" cellspacing="0" style="margin:0 0 18px 0;">'
        f'<tr><td style="border-left:4px solid {brand};background-color:#f5f4ff;padding:14px 16px;border-radius:6px;">'
        f'{_p(text, size=16, color="#1f2430", weight="bold", margin=0)}</td></tr></table>'
    )


def _points(points: list[str], brand: str) -> str:
    rows = "".join(
        '<tr><td valign="top" style="padding:0 10px 10px 0;width:18px;">'
        f'<div style="width:8px;height:8px;border-radius:4px;background-color:{brand};margin-top:8px;"></div></td>'
        f'<td style="padding:0 0 10px 0;">{_p(x, margin=0)}</td></tr>'
        for x in points
    )
    return f'<table role="presentation" width="100%" border="0" cellpadding="0" cellspacing="0" style="margin:0 0 8px 0;">{rows}</table>'


def _chart(title: str, bars: list[Bar], brand: str) -> str:
    """A bar chart made of table cells: every email program draws it, no image needed."""
    top = max((b.value for b in bars), default=0) or 1
    rows = []
    for b in bars:
        pct = max(2, min(100, round(b.value / top * 100)))
        rows.append(
            f'<tr><td style="font-family:{FONT};font-size:13px;color:#475569;padding:4px 10px 4px 0;width:34%;" valign="middle">{esc(b.label)}</td>'
            '<td style="padding:4px 0;" valign="middle"><table role="presentation" width="100%" border="0" cellpadding="0" cellspacing="0"><tr>'
            f'<td width="{pct}%" style="background-color:{brand};height:14px;border-radius:4px;font-size:1px;line-height:1px;">&nbsp;</td>'
            f'<td width="{100 - pct}%" style="font-family:{FONT};font-size:13px;color:#1f2430;padding-left:8px;white-space:nowrap;">{esc(b.note or _num(b.value))}</td>'
            '</tr></table></td></tr>'
        )
    head = _p(title, size=14, color="#64748b", weight="bold", margin=8) if title else ""
    return (f'<div style="margin:0 0 18px 0;padding:14px 16px;border:1px solid #eceaf6;border-radius:10px;">{head}'
            f'<table role="presentation" width="100%" border="0" cellpadding="0" cellspacing="0">{"".join(rows)}</table></div>')


def _num(v: float) -> str:
    return str(int(v)) if float(v).is_integer() else f"{v:g}"


def _stats(stats: list[Stat], brand: str) -> str:
    w = round(100 / len(stats))
    cells = "".join(
        f'<td width="{w}%" valign="top" style="padding:12px 8px;text-align:center;background-color:#f7f7fb;border-radius:10px;">'
        f'<div style="font-family:{FONT};font-size:24px;font-weight:bold;color:{brand};line-height:1.2;">{esc(s.value)}</div>'
        f'<div style="font-family:{FONT};font-size:13px;color:#64748b;line-height:1.4;padding-top:4px;">{esc(s.label)}</div></td>'
        for s in stats
    )
    return (f'<table role="presentation" width="100%" border="0" cellpadding="0" cellspacing="6" style="margin:0 0 14px 0;">'
            f"<tr>{cells}</tr></table>")


def render(
    design: Design,
    *,
    brand: str | None,
    company: str,
    logo_url: str | None = None,
    button_url: str | None = None,
    signature: str = "",
    footer_lines: list[str] | None = None,
    unsubscribe_url: str | None = None,
    whatsapp_url: str | None = None,
    lang: str = "en",
    preview: bool = False,
) -> str:
    """The whole HTML document for one designed email. `preview` lets the logo load from this app (in the
    in-app preview only: a sent email needs the public address)."""
    b = colour(brand)
    parts: list[str] = []
    if design.headline:
        parts.append(_p(design.headline, size=22, weight="bold", color="#111827", margin=14))
    if design.greeting:
        parts.append(_p(design.greeting))
    parts += [_p(x) for x in design.paragraphs]
    if design.highlight:
        parts.append(_highlight(design.highlight, b))
    if design.stats:
        parts.append(_stats(design.stats, b))
    if design.bars:
        parts.append(_chart(design.chart_title, design.bars, b))
    if design.points:
        parts.append(_points(design.points, b))
    url = safe_url(button_url)
    if design.button_label and url:
        parts.append(_button(design.button_label, url, b))
    parts += [_p(x) for x in design.closing]
    if signature:
        parts.append(_p(signature, margin=0))

    logo = safe_url(logo_url) or (logo_url if preview and str(logo_url or "").startswith("/api/v1/files/") else None)
    header = (
        f'<img src="{esc(logo)}" alt="{esc(company)}" height="40" style="display:block;height:40px;border:0;">'
        if logo
        else f'<span style="font-family:{FONT};font-size:18px;font-weight:bold;color:{b};">{esc(company)}</span>'
    )
    foot: list[str] = [esc(x) for x in (footer_lines or []) if x]
    wa = safe_url(whatsapp_url)
    if wa:
        foot.append(f'<a href="{esc(wa)}" style="color:#9a9ea6;text-decoration:underline;">WhatsApp</a>')
    un = safe_url(unsubscribe_url)
    if un:
        foot.append(f'<a href="{esc(un)}" style="color:#9a9ea6;text-decoration:underline;">'
                    f'{"আর email চান না? Unsubscribe" if lang == "bn" else "Unsubscribe"}</a>')
    pre = esc(design.preheader)
    return f"""<!doctype html>
<html lang="{'bn' if lang == 'bn' else 'en'}">
<head>
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<meta http-equiv="Content-Type" content="text/html; charset=UTF-8">
<title>{esc(design.headline or company)}</title>
<style media="all" type="text/css">
@media only screen and (max-width: 640px) {{
  .main p, .main td, .main span {{ font-size: 16px !important; }}
  .wrapper {{ padding: 16px !important; }}
  .container {{ padding: 0 !important; padding-top: 8px !important; width: 100% !important; }}
  .main {{ border-left-width: 0 !important; border-radius: 0 !important; border-right-width: 0 !important; }}
}}
</style>
</head>
<body style="font-family:{FONT};-webkit-font-smoothing:antialiased;font-size:16px;line-height:1.4;-ms-text-size-adjust:100%;-webkit-text-size-adjust:100%;background-color:#f4f5f6;margin:0;padding:0;">
<table role="presentation" border="0" cellpadding="0" cellspacing="0" class="body" style="border-collapse:separate;background-color:#f4f5f6;width:100%;" width="100%" bgcolor="#f4f5f6">
<tr><td>&nbsp;</td>
<td class="container" style="max-width:600px;padding:0;padding-top:24px;width:600px;margin:0 auto;" width="600">
<div class="content" style="box-sizing:border-box;display:block;margin:0 auto;max-width:600px;padding:0;">
<span class="preheader" style="color:transparent;display:none;height:0;max-height:0;max-width:0;opacity:0;overflow:hidden;mso-hide:all;visibility:hidden;width:0;">{pre}</span>
<table role="presentation" border="0" cellpadding="0" cellspacing="0" class="main" style="border-collapse:separate;background:#ffffff;border:1px solid #eaebed;border-radius:16px;width:100%;" width="100%">
<tr><td style="height:6px;background-color:{b};border-radius:16px 16px 0 0;font-size:1px;line-height:1px;">&nbsp;</td></tr>
<tr><td class="wrapper" style="box-sizing:border-box;padding:24px 28px 8px 28px;">{header}</td></tr>
<tr><td class="wrapper" style="box-sizing:border-box;padding:16px 28px 24px 28px;">
{''.join(parts)}
</td></tr>
</table>
<div class="footer" style="clear:both;padding-top:20px;padding-bottom:24px;text-align:center;width:100%;">
<p style="font-family:{FONT};color:#9a9ea6;font-size:13px;line-height:1.6;margin:0;">{'<br>'.join(foot)}</p>
</div>
</div>
</td><td>&nbsp;</td></tr>
</table>
</body>
</html>"""
