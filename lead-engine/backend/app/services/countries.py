"""Countries, for leads anywhere: names, local time (from the tz database), phone numbers (libphonenumber) and the
email-law region a country belongs to."""

from __future__ import annotations

import importlib.resources
from functools import lru_cache
from zoneinfo import ZoneInfo

import phonenumbers

# GDPR and the UK's PECR: the EU, the EEA and the UK (Switzerland's law is close enough to treat the same way)
EU_LIKE = set(
    "AT BE BG HR CY CZ DK EE FI FR DE GR HU IE IT LV LT LU MT NL PL PT RO SK SI ES SE IS LI NO GB CH".split()
)


def region(cc: str | None) -> str:
    """Which email rules apply: bd | eu | us | ca | au | other."""
    c = (cc or "").upper()
    if not c or c == "BD":
        return "bd"
    if c in EU_LIKE:
        return "eu"
    return {"US": "us", "CA": "ca", "AU": "au", "NZ": "au"}.get(c, "other")


@lru_cache(maxsize=1)
def _tables() -> tuple[dict[str, str], dict[str, str]]:
    base = importlib.resources.files("tzdata.zoneinfo")
    names: dict[str, str] = {}
    for line in (base / "iso3166.tab").read_text(encoding="utf-8").splitlines():
        if line and not line.startswith("#"):
            code, name = line.split("\t", 1)
            names[code] = name.strip()
    zones: dict[str, str] = {}
    for line in (base / "zone1970.tab").read_text(encoding="utf-8").splitlines():
        if line and not line.startswith("#"):
            codes, _coord, tz = line.split("\t")[:3]
            for code in codes.split(","):
                zones.setdefault(code, tz)  # the first (largest) zone of the country
    return names, zones


def name(cc: str | None) -> str:
    return _tables()[0].get((cc or "").upper(), cc or "")


def all_countries() -> list[tuple[str, str]]:
    return sorted(_tables()[0].items(), key=lambda kv: kv[1])


def tz(cc: str | None, default: str = "Asia/Dhaka") -> ZoneInfo:
    zone = _tables()[1].get((cc or "").upper())
    return ZoneInfo(zone or default)


def valid_code(cc: str | None) -> bool:
    return bool(cc) and (cc or "").upper() in _tables()[0]


def intl_phone(raw: str | None, cc: str | None) -> str:
    """A phone number as international digits (971501234567), read in the lead's country. "" when unusable."""
    s = str(raw or "").strip()
    if not s:
        return ""
    try:
        num = phonenumbers.parse(s if s.startswith("+") else s, (cc or "BD").upper())
    except phonenumbers.NumberParseException:
        digits = "".join(ch for ch in s if ch.isdigit())
        try:
            num = phonenumbers.parse("+" + digits, None) if digits else None
        except phonenumbers.NumberParseException:
            return ""
    if num is None or not phonenumbers.is_possible_number(num):
        return ""
    return f"{num.country_code}{num.national_number}"


def is_mobile(digits: str | None) -> bool:
    """Whether international digits are a mobile number (WhatsApp needs one)."""
    if not digits:
        return False
    try:
        num = phonenumbers.parse("+" + str(digits).lstrip("+"), None)
    except phonenumbers.NumberParseException:
        return False
    if not phonenumbers.is_valid_number(num):
        return False
    return phonenumbers.number_type(num) in (phonenumbers.PhoneNumberType.MOBILE,
                                             phonenumbers.PhoneNumberType.FIXED_LINE_OR_MOBILE)
