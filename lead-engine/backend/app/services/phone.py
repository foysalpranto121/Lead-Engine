"""Phone numbers are text, never numbers: the old Sheet turned +880… into formulas and #ERROR!."""

import re

_SCIENTIFIC = re.compile(r"^\d(\.\d+)?[eE]\+?\d+$")


def normalize_phone(raw: object) -> str | None:
    """Digits only, Bangladesh numbers as 8801XXXXXXXXX (the form wa.me needs).

    Returns None when there is nothing usable, also for 8.80171E+12 (a spreadsheet already lost digits).
    """
    if raw is None:
        return None
    s = str(raw).strip()
    if not s or _SCIENTIFIC.match(s):
        return None
    if re.fullmatch(r"\d+\.0+", s):  # 8801711000000.0: a number cell read as float
        s = s.split(".")[0]
    digits = re.sub(r"\D", "", s)
    if digits.startswith("00"):
        digits = digits[2:]
    if not digits:
        return None
    if re.fullmatch(r"01[3-9]\d{8}", digits):
        return "88" + digits
    if re.fullmatch(r"1[3-9]\d{8}", digits):  # the leading 0 was lost in a spreadsheet
        return "880" + digits
    if re.fullmatch(r"0[2-9]\d{6,9}", digits):  # land line, e.g. 02-9123456
        return "880" + digits[1:]
    return digits
