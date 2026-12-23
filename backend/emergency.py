"""The emergency number is added by the code, not left to the model.

In the evaluation, a change in the instructions made the model forget the number for a patient in pain at night.
"""

from __future__ import annotations

import re

_SIGNS = re.compile(
    r"mal aux? (?:dents?|gencives?)|\bmal à (?:une|la|ma) dent|\bdouleurs?\b|\bsouffr|\bsaign|\bgonfl|\benfl[ée]|\babc[èe]s\b|\burgen"
    r"|\bpain|\bhurt|\bach(?:e|es|ing)\b|\btoothache|\bbleed|\bswoll?en|\bswelling|\babscess|\bemergenc"
    r"|ألم|(?<![\u0621-\u064a])(?:ال)?الم(?![\u0621-\u064a])|آلام|يؤلم|تؤلم|متألم|وجع|نزيف|ينزف|تنزف|تورم|متورم|انتفاخ|منتفخ|طوارئ|مستعجل|خراج",
    re.IGNORECASE,
)

_NOTES = {
    "ar": "إذا كانت الحالة مستعجلة خارج أوقات العمل، اتصل برقم الطوارئ {number}.",
    "fr": "En cas d'urgence en dehors des heures d'ouverture, appelez le {number}.",
    "en": "If it is urgent outside opening hours, call {number}.",
}


def is_emergency(text: str) -> bool:
    return _SIGNS.search(text) is not None


def with_emergency_number(reply: str, language: str | None, number: str) -> str:
    """Add the number when it is not already in the reply."""
    if not number or re.search(rf"(?<!\d){re.escape(number)}(?!\d)", reply):
        return reply
    return f"{reply}\n{_NOTES.get(language or 'en', _NOTES['en']).format(number=number)}"
