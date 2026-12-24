"""Safety advice (such as the emergency number) is added by the code, not left to the model.

In the evaluation, a change in the instructions made the model forget the number for a patient in pain at night.
"""

from __future__ import annotations

import re

from businesses.base import SafetyRules
from businesses.clinic import CLINIC

_PAIN = CLINIC.safety


def is_own_pain(text: str, rules: SafetyRules = _PAIN) -> bool:
    """'I have severe pain', but not 'Do you treat abscesses?'"""
    return rules.own is not None and is_emergency(text, rules) and rules.own.search(text) is not None


def with_care(reply: str, language: str | None, phone: str, rules: SafetyRules = _PAIN) -> str:
    """Kind words before the answer, and the way to an appointment after it."""
    if not rules.kind_words.search(reply):
        reply = with_sympathy(reply, language, rules)
    return f"{reply}\n{rules.invites[language or 'en'].format(phone=phone)}"


def with_sympathy(reply: str, language: str | None, rules: SafetyRules = _PAIN) -> str:
    return f"{rules.sorry[language or 'en']} {reply}" if rules.sorry else reply


def is_emergency(text: str, rules: SafetyRules = _PAIN) -> bool:
    return rules.signs.search(text) is not None


def with_emergency_number(reply: str, language: str | None, number: str, rules: SafetyRules = _PAIN) -> str:
    """Add the advice, unless the number is already in the reply."""
    if not number or (not rules.number and re.search(rf"(?<!\d){re.escape(number)}(?!\d)", reply)):
        return reply
    return f"{reply}\n{rules.notes[language or 'en'].format(number=number)}"
