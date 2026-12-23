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


_SORRY = {"ar": "سلامتك، نأسف لأنك تتألم.", "fr": "Je suis désolé que vous ayez mal.", "en": "I'm sorry you are in pain."}


_OWN_PAIN = re.compile(r"\b(?:i|i'm|my|me|j['’]ai|je|mon|ma|mes)\b|لدي(?!كم)|عندي|[أا]سناني|ضرسي|سني(?![\u0621-\u064a])|لمني|[أا]عاني|[أا]تألم", re.IGNORECASE)
_KIND_WORDS = re.compile(r"désolé|sorry|سلامتك|آسف|نأسف", re.IGNORECASE)
CLINIC_PHONE = "+216 00 000 000"  # The same as in knowledge/clinic.md (a test checks it)
_INVITES = {
    "ar": "اتصل بالعيادة على {phone}، أو اكتب «أقرب موعد» وسأبحث لك عن أول وقت متاح.",
    "fr": "Appelez la clinique au {phone}, ou écrivez « rendez-vous au plus tôt » : je cherche la première heure disponible.",
    "en": "Call the clinic at {phone}, or write \"earliest appointment\" and I will look for the first free time.",
}


def is_own_pain(text: str) -> bool:
    """'I have severe pain', but not 'Do you treat abscesses?'"""
    return is_emergency(text) and _OWN_PAIN.search(text) is not None


def with_care(reply: str, language: str | None) -> str:
    """Kind words before the answer, and the way to an appointment after it."""
    if not _KIND_WORDS.search(reply):
        reply = with_sympathy(reply, language)
    return f"{reply}\n{_INVITES.get(language or 'en', _INVITES['en']).format(phone=CLINIC_PHONE)}"


def with_sympathy(reply: str, language: str | None) -> str:
    return f"{_SORRY.get(language or 'en', _SORRY['en'])} {reply}"


def is_emergency(text: str) -> bool:
    return _SIGNS.search(text) is not None


def with_emergency_number(reply: str, language: str | None, number: str) -> str:
    """Add the number when it is not already in the reply."""
    if not number or re.search(rf"(?<!\d){re.escape(number)}(?!\d)", reply):
        return reply
    return f"{reply}\n{_NOTES.get(language or 'en', _NOTES['en']).format(number=number)}"
