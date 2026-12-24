"""What changes from one business to another. Each business is one file in this folder."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import time

Texts = dict[str, str]  # language -> text: {"fr": ..., "en": ..., "ar": ...}


@dataclass(frozen=True)
class SafetyRules:
    """Dangerous situations. The advice is added by the code, never left to the model."""

    signs: re.Pattern
    notes: Texts  # {number} = the number to call
    sorry: Texts = field(default_factory=dict)  # Kind words before a booking question
    own: re.Pattern | None = None  # "I have", "my"...: the customer talks about themselves
    kind_words: re.Pattern | None = None
    invites: Texts = field(default_factory=dict)  # How to get an appointment, {phone}
    number: str = ""  # Empty = EMERGENCY_NUMBER in .env


@dataclass(frozen=True)
class Field:
    """One more question of the booking, between the time and the name."""

    key: str
    ask: Texts
    summary: Texts  # In the confirmation, {value}
    staff_icon: str
    min_letters: int = 2
    max_length: int = 60
    free_text: bool = False  # A description: "stop" or "what" inside it is not a command
    prefill: str = ""  # Normalized pattern: when the first message matches, it already is the answer


@dataclass(frozen=True)
class Stage:
    """A step of the work after the appointment, announced to the customer with one tap."""

    key: str
    button: str
    staff_label: str
    message: Texts  # {name} and the booking fields


@dataclass(frozen=True)
class Business:
    key: str
    name: str
    phone: str
    system_prompt: str  # {context} = the sections found in the knowledge file
    welcome: str
    greetings: Texts

    hours: dict[int, tuple[time, time]]  # Monday = 0. A missing day is closed
    ramadan_hours: tuple[time, time]
    slot_minutes: int
    places_per_slot: int

    visit: Texts  # Patterns on normalized text: "I want to come", without the word "appointment"
    not_new: str  # Pattern: a question about an existing appointment, not a new request
    problem: str = ""  # Pattern: "my car makes a noise" starts a booking by itself
    texts: dict[str, Texts] = field(default_factory=dict)  # Replaces some of the booking texts
    fields: tuple[Field, ...] = ()
    stages: tuple[Stage, ...] = ()
    ready_question: str = ""  # Pattern: "is my car ready?"
    ready_replies: dict[str, Texts] = field(default_factory=dict)

    safety: SafetyRules | None = None
    staff_icon: str = "📋"
    staff_only: str = "Réservé à l'équipe."
