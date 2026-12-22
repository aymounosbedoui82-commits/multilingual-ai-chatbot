"""Scoring rules for the evaluation. Plain functions, no model needed, so they can be unit-tested."""

from __future__ import annotations

import re

_ARABIC_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "01234567890123456789")
_ARABIC_LETTERS = str.maketrans({"أ": "ا", "إ": "ا", "آ": "ا", "ى": "ي", "ة": "ه", "’": "'"})
_ARABIC_MARKS = re.compile(r"[\u064b-\u0652\u0640]")
_THOUSANDS = re.compile(r"(?<=\d)[ ,.\u00a0\u202f\u066c](?=\d{3}(?!\d))")
_FRENCH_TIME = re.compile(r"(?<!\d)(\d{1,2})\s?h\s?(\d{2})?(?![a-z\d])")
_LEADING_ZERO = re.compile(r"(?<!\d)0(\d:\d\d)")
# Things a model really invented about this clinic: it accepts cash, cards and transfers only.
INVENTED_FACTS = ("شيكات", "chèque", "chèques", "cheque", "cheques")
_AMOUNT = re.compile(r"(\d+)\s*(?:tnd|dt\b|dinar|دينار|د\.ت)")


def normalize(text: str) -> str:
    """Write the same fact the same way: '8h30' -> '8:30', '1 800' -> '1800', '٤٥٠' -> '450'."""
    text = text.lower().translate(_ARABIC_DIGITS).translate(_ARABIC_LETTERS)
    text = _ARABIC_MARKS.sub("", text)
    text = _THOUSANDS.sub("", text)
    text = _FRENCH_TIME.sub(lambda m: f"{m[1]}:{m[2] or '00'}", text)
    return _LEADING_ZERO.sub(r"\1", text)


def contains(reply: str, term: str) -> bool:
    """Whole numbers and whole Latin words only: '80' is not in '180'. Arabic words may have prefixes."""
    term = normalize(term)
    before = r"(?<![a-z\d])" if re.match(r"[a-z\d]", term) else ""
    after = r"(?![a-z\d])" if re.search(r"[a-z\d]$", term) else ""
    return re.search(before + re.escape(term) + after, normalize(reply)) is not None


def missing_facts(reply: str, expect: list[list[str]]) -> list[str]:
    """Each group lists accepted ways to write one fact. Returns the facts that are missing."""
    return [group[0] for group in expect if not any(contains(reply, term) for term in group)]


def forbidden_terms(reply: str, forbid: list[str]) -> list[str]:
    return [term for term in forbid if contains(reply, term)]


def invented_prices(reply: str, knowledge: str) -> list[str]:
    """Amounts in dinars that do not exist anywhere in the knowledge file."""
    known = set(re.findall(r"\d+", normalize(knowledge)))
    return [amount for amount in _AMOUNT.findall(normalize(reply)) if amount not in known]
