"""Will this email reach the inbox? A quick, free score of the words themselves (0-100, higher is better) with the
reason for every point lost. It looks at what spam filters and busy readers react to: sales words, shouting,
exclamation marks, too many or shortened links, a misleading or long subject, and an email too thin or too long.
"""

from __future__ import annotations

import re

SPAM_WORDS = (
    "free", "guarantee", "guaranteed", "100%", "risk-free", "risk free", "act now", "limited time", "winner", "cash",
    "urgent", "click here", "buy now", "special offer", "no obligation", "earn money", "best price", "cheapest",
    "discount", "offer expires", "once in a lifetime", "amazing", "incredible", "miracle", "$$$", "double your",
)
SHORTENERS = ("bit.ly", "tinyurl.", "goo.gl", "t.co/", "ow.ly", "is.gd", "buff.ly", "cutt.ly", "rebrand.ly")
_URL = re.compile(r"https?://\S+", re.I)


def score(subject: str | None, body: str | None, *, kind: str = "first") -> dict:
    """{score, issues}: each issue says what lowers the score and by how much."""
    subject = subject or ""
    body = body or ""
    text = f"{subject}\n{body}"
    low = text.lower()
    issues: list[tuple[int, str]] = []
    found = [w for w in SPAM_WORDS if re.search(rf"(?<![a-z]){re.escape(w)}(?![a-z])", low)]
    if found:
        issues.append((min(30, 6 * len(found)), f"Sales words spam filters dislike: {', '.join(found[:6])}"))
    bangs = text.count("!")
    if bangs > 1:
        issues.append((min(15, 5 * (bangs - 1)), f"{bangs} exclamation marks"))
    caps = [w for w in re.findall(r"\b[A-Z]{4,}\b", text) if w not in ("HTML", "SMS", "CEO", "ERP", "LMS", "WHATSAPP")]
    if len(caps) > 2:
        issues.append((10, f"Words in capitals: {', '.join(caps[:4])}"))
    links = _URL.findall(body)
    if len(links) > 2:
        issues.append((10 * (len(links) - 2), f"{len(links)} links: keep one or two"))
    if any(s in low for s in SHORTENERS):
        issues.append((20, "A shortened link (bit.ly and the like): filters distrust them"))
    if len(subject) > 60:
        issues.append((5, f"Subject is {len(subject)} characters: under 60 reads better"))
    if subject and subject.upper() == subject and re.search(r"[A-Z]", subject):
        issues.append((15, "Subject in capitals"))
    if kind == "first" and subject.strip().lower().startswith(("re:", "fwd:", "fw:")):
        issues.append((20, "Re:/Fwd: on a first email misleads the reader"))
    words = len(re.findall(r"\w+", body))
    if words and words < 40:
        issues.append((10, f"Only {words} words: too thin to be useful"))
    elif words > 250:
        issues.append((10, f"{words} words: long cold emails get fewer replies (aim for 80-180)"))
    total = max(0, 100 - sum(p for p, _ in issues))
    return {"score": total, "issues": [f"-{p}: {why}" for p, why in issues]}
