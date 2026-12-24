"""Greetings and thanks get a fixed reply.

A small model answers "Hello" with the opening hours, sometimes in the language of the previous message.
"""

from __future__ import annotations

import re

from businesses.clinic import CLINIC

_GREETINGS = {
    "ar": r"(?:السلام عليكم|سلام|مرحبا|اهلا(?: وسهلا)?|صباح الخير|مساء الخير|تحيه طيبه)",
    "fr": r"(?:bonjour|bonsoir|salut|coucou|bjr)(?: (?:madame|monsieur|à tous|docteur|ça va|comment allez-vous))*",
    "en": r"(?:hello|hi|hey|good (?:morning|afternoon|evening))(?: (?:there|doctor|how are you))*",
}
_THANKS = {
    "ar": r"(?:شكرا(?: جزيلا| لك| لكم)?|بارك الله فيك)",
    "fr": r"(?:ok |d'accord |parfait )?(?:merci)(?: (?:beaucoup|bien|à vous|bonne journée|au revoir))*",
    "en": r"(?:ok |great |perfect )?(?:thanks|thank you)(?: (?:a lot|so much|very much|bye))*",
}
_THANKS_REPLIES = {
    "ar": "على الرحب والسعة! أنا هنا إن كان لديك سؤال آخر.",
    "fr": "Avec plaisir ! Je reste à votre disposition pour toute autre question.",
    "en": "You're welcome! I'm here if you have another question.",
}


def _clean(text: str) -> str:
    text = re.sub(r"[\u064b-\u0652\u0640]", "", text.lower().replace("’", "'"))
    text = text.translate(str.maketrans({"أ": "ا", "إ": "ا", "آ": "ا", "ة": "ه"}))
    return " ".join(re.sub(r"[^\w' \-]", " ", text).split())  # punctuation and emoji


def small_talk_reply(text: str, greetings: dict[str, str] = CLINIC.greetings) -> str | None:
    """A reply when the whole message is a greeting or thanks. None when it contains a real question."""
    cleaned = _clean(text)
    for patterns, replies in ((_GREETINGS, greetings), (_THANKS, _THANKS_REPLIES)):
        for language, pattern in patterns.items():
            if re.fullmatch(pattern, cleaned):
                return replies[language]
    return None
