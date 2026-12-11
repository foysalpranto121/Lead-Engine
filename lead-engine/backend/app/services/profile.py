"""The company profile: who the company is, who it sells to, and how its agents are named.

LEAD ENGINE started as Eduvas's tool, so its agents knew only schools. Everything that was specific to one
industry now lives here, per company: the words that mark a search result as a possible customer, the words that
rule one out, the systems a customer may already use, the scoring guide and the decision makers to look for.
Eduvas keeps the education template (the old rules, unchanged); a new company starts from the general one.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

# ---------- agent names ----------

DEFAULT_NAMES = {
    "maya": "Maya", "farhan": "Farhan", "rakib": "Rakib", "imran": "Imran", "sadia": "Sadia", "arif": "Arif",
    "mithila": "Mithila", "tanvir": "Tanvir", "nadia": "Nadia", "rafi": "Rafi", "nusrat": "Nusrat",
    "sentinel": "Sentinel", "tania": "Tania", "zara": "Zara", "kabir": "Kabir", "laila": "Laila",
    "sumon": "Sumon", "rumi": "Rumi",
}
NAME_MAX = 40
ROLE_MAX = 60


def agent_name(org: Any, code: str) -> str:
    """The name this company gave the agent, or the built-in one."""
    names = getattr(org, "agent_names", None) or {}
    custom = (names.get(code) or {}).get("name") if isinstance(names.get(code), dict) else None
    return (custom or "").strip() or DEFAULT_NAMES.get(code, code.title())


def clean_agent_names(raw: dict[str, dict[str, str | None]]) -> dict[str, dict[str, str]]:
    """Keeps known agents and non-empty values only; an empty name or role means "use the built-in one"."""
    out: dict[str, dict[str, str]] = {}
    for code, v in raw.items():
        if code not in DEFAULT_NAMES or not isinstance(v, dict):
            continue
        entry = {}
        name = re.sub(r"\s+", " ", str(v.get("name") or "")).strip()[:NAME_MAX]
        role = re.sub(r"\s+", " ", str(v.get("role") or "")).strip()[:ROLE_MAX]
        if name and name != DEFAULT_NAMES[code]:
            entry["name"] = name
        if role:
            entry["role"] = role
        if entry:
            out[code] = entry
    return out


# ---------- templates ----------

EDUCATION_GUIDE = """need_score (0-40): how much they would gain from the chosen product.
- Social post: the problem matches what the product solves (e.g. manual results, fees in Excel, paper attendance, looking for software) = 25-40; loosely related = 10-20; unrelated = 0-5.
- Listing / website only (no post): add up the signs, max 35:
  +15 no website, or only a Facebook page
  +10 website exists but is basic or old (old copyright year, static pages, no login or portal, notices only as images or PDFs)
  +10 signs of manual work (admission form collected or submitted at the office, results published as PDF or image, fees paid at bank or office, "contact the office for results")
  +5 bigger institution (several campuses or shifts, school AND college, 500+ students, 100+ Google reviews, many teachers listed)
  +5 growth (new campus or branch, new classes, admissions open)
- Already uses a school ERP / LMS / SIS (student or parent portal with login, online result system, Eduman/Netizen, School360, ManageBac,
  PowerSchool, Fedena, a "software" built for them by an IT firm): need 0-8 and has_existing_system = true.
urgency_score (0-30): asking for software now, tender, deadline = 20-30; admissions open now, new session, new campus,
  hiring IT/admin/accounts staff = 10-15; nothing time-bound = 0-5.
who_score (0-30): who wrote the post: owner/chairman/founder/CEO/MD/principal/head teacher = 30; vice principal/director/GM/IT head/admin officer = 20;
  teacher/staff = 10; student/parent/vendor/unknown, or a listing = 0.
- Job post (lead type "hiring"): hiring IT, admin, accounts, office or management staff, or staff for a new campus = urgency 10-20."""

GENERAL_GUIDE = """need_score (0-40): how much they would gain from the chosen product.
- Social post: the problem matches what the product solves = 25-40; loosely related = 10-20; unrelated = 0-5.
- Listing / website only (no post): add up the signs, max 35:
  +15 no website, or only a Facebook page
  +10 website exists but is basic or old (old copyright year, static pages, no login, no online ordering or booking)
  +10 signs of manual work the product would replace (forms on paper, orders by phone only, records in Excel)
  +5 bigger organisation (several branches, many staff, many reviews)
  +5 growth (new branch, expansion, hiring)
- Already uses a product like ours (see the systems listed above, or a system built for them): need 0-8 and has_existing_system = true.
urgency_score (0-30): asking for a solution now, tender, deadline = 20-30; expansion, new branch, hiring relevant staff = 10-15;
  nothing time-bound = 0-5.
who_score (0-30): who wrote the post: owner/chairman/founder/CEO/MD = 30; director/GM/department head = 20; staff = 10;
  customer/vendor/unknown, or a listing = 0.
- Job post (lead type "hiring"): hiring IT, admin, accounts, office or management staff = urgency 10-20."""

EDUCATION_PRODUCT = {
    "name": "Eduvas",
    "website": "eduvas.com",
    "for_whom": "schools, colleges, madrasahs, kindergartens, coaching centres, universities and training institutes",
    "problems_solved": "manual admission, fees on paper or in Excel, paper attendance, slow result cards, "
    "scattered parent communication",
    "buying_signals": "no website or only a Facebook page; results as PDF or images; admission forms at the office; "
    "new campus; hiring IT/admin/accounts staff",
    "one_liner_en": "One system for admission, fees, attendance, exams, result cards and parent communication.",
    "one_liner_bn": "ভর্তি, বেতন, হাজিরা, পরীক্ষা, রেজাল্ট কার্ড আর অভিভাবক যোগাযোগ, সব এক সফটওয়্যারে।",
    "pitch_en": "I work with Eduvas, an education management platform based in Dhaka. It keeps admission, fees, "
    "attendance, exams and result cards, and parent communication in one system, so the office does not have to "
    "juggle Excel sheets.",
    "pitch_bn": "আমি Eduvas থেকে লিখছি। Eduvas একটি AI-ভিত্তিক শিক্ষা প্রতিষ্ঠান ব্যবস্থাপনা সফটওয়্যার: ভর্তি, বেতন/ফি, "
    "হাজিরা, পরীক্ষা ও রেজাল্ট কার্ড, আর অভিভাবকদের সাথে যোগাযোগ, সব এক জায়গায়।",
    "proof": "",
    "demo_link": "",
}

TEMPLATES: dict[str, dict[str, Any]] = {
    "education": {
        "location": "Dhaka, Bangladesh",
        "customer": "education institution",
        "kinds": ["school", "college", "school_and_college", "madrasah", "kindergarten", "coaching", "university",
                  "institute"],
        "match_words": [
            "school", "college", "madras", "kindergarten", "academy", "institut", "universit", "educat", "coaching",
            "tutor", "pre-school", "preschool", "cadet", "polytechnic", "training", "learning", "vidyalaya", "bidyalay",
            "religious", "বিদ্যালয়", "বিদ্যানিকেতন", "মাদ্রাসা", "মাদরাসা", "কলেজ", "একাডেমি", "শিক্ষা", "স্কুল", "কোচিং",
        ],
        "skip_words": [
            "alumni", "batch", "ex-student", "ex student", "exstudent", "reunion", "friends", "fan page", "fans",
            "fan club", "memories", "association", "parents", "guardian", "tuition media", "tutor media", "tutors bd",
            "job", "news", "admission info", "প্রাক্তন", "ব্যাচ", "পরিবার",
        ],
        "job_skip_words": ["software", "system", "technolog", "solution", "ed-tech", "edtech", "apps", "platform",
                           "consultan", "recruit", "agency", "bpo"],
        "systems": [
            "eduman", "netizen", "school360", "school 360", "edupro", "edusoft", "edu soft", "ems portal", "managebac",
            "powerschool", "gradelink", "fedena", "openeduca", "alpha school", "alphaschool", "schoolerp", "school erp",
            "ishikkha", "shikkha pro", "shikkhapro", "edufy", "classter", "moodle", "google classroom",
            "student portal", "parent portal", "guardian portal", "student login", "teacher login", "parents login",
            "online result", "result portal", "online admission", "pay fees online", "online payment",
        ],
        "size_unit": "students",
        "people": "principal, head teacher, chairman, founder, director, governing body president, vice principal, "
                  "IT head. Look in \"Principal's message\", \"Chairman's message\", \"Management\", \"Governing body\" "
                  "sections.",
        "guide": EDUCATION_GUIDE,
        "season": "bd_school_year",
        "salutation_en": "Principal",
        "salutation_bn": "অধ্যক্ষ মহোদয়",
        "product": EDUCATION_PRODUCT,
    },
    "general": {
        "location": "",
        "customer": "business",
        "kinds": [],
        "match_words": [],
        "skip_words": ["alumni", "fan page", "fans", "fan club", "news", "job"],
        "job_skip_words": ["recruit", "agency", "bpo", "consultan"],
        "systems": [],
        "size_unit": "employees",
        "people": "owner, founder, CEO, managing director, director, general manager, head of operations, IT head",
        "guide": GENERAL_GUIDE,
        "season": "",
        "salutation_en": "Sir or Madam",
        "salutation_bn": "সম্মানিত মহোদয়",
        "product": {},
    },
}
LIST_KEYS = ("kinds", "match_words", "skip_words", "job_skip_words", "systems")
TEXT_KEYS = {"location": 120, "customer": 80, "size_unit": 40, "people": 600, "guide": 6000, "season": 30,
             "salutation_en": 60, "salutation_bn": 60}
SEASONS = ("", "bd_school_year")
# what a crawler reads as "they already run a system", when the company lists none of its own
GENERIC_SYSTEM_WORDS = ["client portal", "customer portal", "member login", "customer login", "online payment",
                        "online booking", "order online", "book online"]


def clean_profile(raw: dict[str, Any]) -> dict[str, Any]:
    """What may be saved: known keys, short clean lists (max 80 words of 60 characters), bounded text."""
    out: dict[str, Any] = {}
    for k in LIST_KEYS:
        if k in raw:
            items = raw[k] if isinstance(raw[k], list) else str(raw[k] or "").split(",")
            seen: list[str] = []
            for w in items:
                w = re.sub(r"\s+", " ", str(w or "")).strip()[:60]
                if w and w.lower() not in (s.lower() for s in seen):
                    seen.append(w)
            out[k] = seen[:80]
    for k, limit in TEXT_KEYS.items():
        if k in raw:
            out[k] = str(raw[k] or "").strip()[:limit]
    if "season" in out and out["season"] not in SEASONS:
        out["season"] = ""
    if isinstance(raw.get("product"), dict):
        out["product"] = {k: str(v)[:2000] for k, v in raw["product"].items() if k in EDUCATION_PRODUCT and v}
    return out


@dataclass(frozen=True)
class Profile:
    company: str = "our company"
    description: str = ""
    industry: str = ""
    location: str = ""
    customer: str = "business"
    kinds: tuple[str, ...] = ()
    match_words: tuple[str, ...] = ()
    skip_words: tuple[str, ...] = ()
    job_skip_words: tuple[str, ...] = ()
    systems: tuple[str, ...] = ()
    size_unit: str = "employees"
    people: str = TEMPLATES["general"]["people"]
    guide: str = GENERAL_GUIDE
    season: str = ""
    salutation_en: str = "Sir or Madam"
    salutation_bn: str = "সম্মানিত মহোদয়"
    product: dict = field(default_factory=dict)

    # --- matching: plain words, case-insensitive, matched anywhere in the text ("institut" finds "Institute") ---
    def matches(self, text: str | None) -> bool:
        """A possible customer by its name or category. No words set: every result may be one."""
        if not self.match_words:
            return True
        low = str(text or "").lower()
        return any(w.lower() in low for w in self.match_words)

    def skipped(self, text: str | None) -> bool:
        low = str(text or "").lower()
        return any(w.lower() in low for w in self.skip_words)

    def job_skipped(self, text: str | None) -> bool:
        low = str(text or "").lower()
        return any(w.lower() in low for w in self.job_skip_words)

    def org_in_title(self) -> list[re.Pattern]:
        """Patterns that find the customer named in a job title ("Teacher (ABC School)"), for agencies' posts."""
        words = [w for w in self.match_words if re.fullmatch(r"[a-z][a-z \-]*", w.lower())]
        if not words:
            return []
        inst = r"\b(?:" + "|".join(re.escape(w) for w in sorted(words, key=len, reverse=True)) + r")\w*"
        return [
            re.compile(rf"\(([^()]*{inst}[^()]*)\)", re.I),
            re.compile(rf"\bfor\s+([^,|()]*?{inst}[^,|()]*)", re.I),
            re.compile(rf"[-–|]\s*([^-–|,()]*?{inst}[^-–|,()]*)", re.I),
        ]

    def system_pattern(self) -> re.Pattern:
        words = list(self.systems) or GENERIC_SYSTEM_WORDS
        parts = [re.escape(w.lower()).replace(r"\ ", " ?") for w in sorted(words, key=len, reverse=True)]
        return re.compile("(" + "|".join(parts) + ")", re.I)

    # --- words for prompts ---
    @property
    def customer_a(self) -> str:
        c = self.customer or "business"
        return ("an " if c[:1].lower() in "aeiou" else "a ") + c

    @property
    def top_role(self) -> str:
        """The usual decision maker (the first role in `people`), as a title: "Principal", "Owner"."""
        first = re.split(r"[,.;]", self.people or "")[0].strip()
        return first[:1].upper() + first[1:] if first else "Decision maker"

    @property
    def local_bd(self) -> bool:
        """Sells in Bangladesh: callers speak Bengali, whatever language the email is in."""
        loc = self.location.lower()
        return "bangladesh" in loc or "dhaka" in loc

    @property
    def based(self) -> str:
        return f" from {self.location}" if self.location else ""

    def product_defaults(self, org_name: str, website: str | None) -> dict:
        """The fallback product when the company has listed none, and the blanks of a listed one."""
        if self.product:
            return dict(self.product)
        return {
            "name": org_name, "website": website or "", "for_whom": self.customer_plural,
            "problems_solved": "", "buying_signals": "", "one_liner_en": self.description, "one_liner_bn": "",
            "pitch_en": self.description, "pitch_bn": "", "proof": "", "demo_link": "",
        }

    @property
    def customer_plural(self) -> str:
        if self.kinds:
            return ", ".join(k.replace("_", " ") for k in self.kinds)
        c = self.customer or "business"
        return c + ("es" if c.endswith(("s", "sh", "ch", "x")) else "s")


def template(name: str) -> dict[str, Any]:
    import copy

    return copy.deepcopy(TEMPLATES[name])


def profile_of(org: Any, rules: Any = None) -> Profile:
    """The company's profile, filled in from the general template where it says nothing."""
    stored = getattr(org, "profile", None) or {}
    base = TEMPLATES["general"]
    v = {**base, **{k: val for k, val in stored.items() if k in base}}
    company = (rules.text("company_name", "") if rules is not None else "") or getattr(org, "name", "") or "our company"
    description = (getattr(org, "description", None) or "").strip() or (
        rules.text("company_info", "") if rules is not None else "")
    return Profile(
        company=company, description=description, industry=(getattr(org, "industry", None) or "").strip(),
        location=v["location"], customer=v["customer"] or "business",
        kinds=tuple(v["kinds"]), match_words=tuple(v["match_words"]), skip_words=tuple(v["skip_words"]),
        job_skip_words=tuple(v["job_skip_words"]), systems=tuple(v["systems"]), size_unit=v["size_unit"] or "employees",
        people=v["people"] or base["people"], guide=v["guide"] or base["guide"], season=v["season"] or "",
        salutation_en=v["salutation_en"] or base["salutation_en"], salutation_bn=v["salutation_bn"] or base["salutation_bn"],
        product=dict(v.get("product") or {}),
    )


def effective_profile(org: Any) -> dict[str, Any]:
    """What the Company page shows: the stored profile over the general template."""
    stored = getattr(org, "profile", None) or {}
    base = template("general")
    return {**base, **{k: v for k, v in stored.items() if k in base}}


EDUCATION = profile_of(type("Org", (), {"name": "Eduvas", "profile": TEMPLATES["education"],
                                         "description": "", "industry": "Education software"})())
GENERAL = profile_of(type("Org", (), {"name": "our company", "profile": {}, "description": "", "industry": ""})())
