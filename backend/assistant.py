"""The assistant: retrieves the relevant knowledge, adds the conversation history and asks the LLM."""

from __future__ import annotations

import logging
import re

from booking import BookingDesk
from config import Settings
from emergency import is_emergency, is_own_pain, with_care, with_emergency_number, with_sympathy
from llm import LLMClient, LLMError, build_client
from memory import ConversationStore
from rag import KnowledgeBase, load_chunks
from small_talk import small_talk_reply

log = logging.getLogger(__name__)

SYSTEM_PROMPT = """You are the virtual receptionist of Clinique Dentaire Yasmine, a fictional dental clinic used to demonstrate this assistant.

Rules:
- Answer ONLY with the clinic information below. If the answer is not there, say so politely and suggest calling the reception.
- Reply in the language of the customer's last message: Arabic, French or English. If the customer writes in an Arabic dialect, reply in simple Arabic.
- Answer only the question, in 1 or 2 short sentences. Keep the conditions that go with the answer, such as a minimum notice, but no other details.
- Never invent prices, opening hours, services, payment methods or medical advice. If a treatment is not in the information below, say that you have no information about it, and do not propose another one instead.
- If the question is too general to have one answer, such as the price of "a repair", give the 2 or 3 closest options with their prices and ask which one the customer needs.
- Never give a medical diagnosis. For pain, swelling or bleeding, advise calling the clinic or the emergency number.

Clinic information:
{context}"""

# Sent just before the customer's message. Small local models tend to keep the language
# of the previous replies, so the instruction is repeated at the end, where it weighs most.
LANGUAGE_INSTRUCTION = "The customer's next message is in {language}. Reply only in {language}, whatever language was used before."
# Only added for Arabic: in the general rules, an Arabic example leaks into French replies.
ARABIC_INSTRUCTION = " Write every word in Arabic letters, and prices like this: 40 دينار."
LANGUAGE_NAMES = {"ar": "Arabic", "fr": "French", "en": "English"}

_FRENCH_WORDS = {
    "le", "la", "les", "un", "une", "des", "du", "de", "et", "est", "vous", "votre", "vos", "je", "nous",
    "pour", "avec", "dans", "sur", "pas", "oui", "non", "quel", "quels", "quelle", "quelles", "combien",
    "bonjour", "bonsoir", "merci", "horaires", "ouvert", "ouverts", "prix", "rendez", "acceptez", "avez",
    "pouvez", "puis", "comment", "pourquoi", "quand", "où", "êtes", "c'est", "est-ce", "aussi", "mon", "ma", "mes",
}
_ENGLISH_WORDS = {
    "the", "a", "an", "and", "is", "are", "do", "does", "you", "your", "i", "we", "my", "to", "for", "with",
    "in", "on", "not", "yes", "no", "what", "which", "how", "much", "many", "when", "where", "why", "hello",
    "hi", "thanks", "thank", "open", "price", "prices", "accept", "have", "can", "appointment", "hours", "also",
}
_FRENCH_ACCENTS = re.compile(r"[àâçéèêëîïôûùüÿœ]")
_WORDS = re.compile(r"[a-zàâçéèêëîïôûùüÿœ'\-]+")

FALLBACK_REPLY = (
    "Sorry, the assistant is temporarily unavailable. Please try again in a moment.\n"
    "Désolé, l'assistant est momentanément indisponible. Réessayez dans un instant.\n"
    "عذرًا، المساعد غير متاح حاليًا. يرجى المحاولة بعد قليل."
)

_ARABIC_CHARS = re.compile(r"[؀-ۿ]")
_LETTERS = re.compile(r"\w")


def is_arabic(text: str) -> bool:
    """True when most letters of the text are Arabic script."""
    letters = len(_LETTERS.findall(text))
    return letters > 0 and len(_ARABIC_CHARS.findall(text)) / letters > 0.5


def detect_language(text: str) -> str | None:
    """'ar', 'fr', 'en', or None when unsure (then the model follows the system prompt)."""
    if is_arabic(text):
        return "ar"
    lowered = text.lower()
    words = _WORDS.findall(lowered)
    french = sum(w in _FRENCH_WORDS for w in words) + (2 if _FRENCH_ACCENTS.search(lowered) else 0)
    english = sum(w in _ENGLISH_WORDS for w in words)
    if french > english:
        return "fr"
    if english > french:
        return "en"
    return None


class Assistant:
    def __init__(self, llm: LLMClient, kb: KnowledgeBase, store: ConversationStore, history_turns: int = 6, top_k: int = 4, emergency_number: str = "", booking: BookingDesk | None = None):
        self.llm = llm
        self.kb = kb
        self.store = store
        self.history_turns = history_turns
        self.top_k = top_k
        self.emergency_number = emergency_number
        self.booking = booking

    async def answer(self, user_id: str, text: str) -> str:
        text = text.strip()
        if not text:
            return ""

        booking = self.booking.handle(user_id, text, detect_language(text)) if self.booking else None
        if booking and booking.is_question:
            return f"{await self._ask_model(user_id, text)}\n\n{booking.text}"
        if booking and is_emergency(text):
            language = detect_language(text)
            return with_emergency_number(with_sympathy(booking.text, language), language, self.emergency_number)
        if booking:
            return booking.text

        small_talk = small_talk_reply(text)
        if small_talk:
            return small_talk
        reply = await self._ask_model(user_id, text)
        return with_care(reply, detect_language(text)) if self.booking and is_own_pain(text) else reply

    async def _ask_model(self, user_id: str, text: str) -> str:
        chunks = await self.kb.search(text, self.top_k)
        language = detect_language(text)
        system = SYSTEM_PROMPT.format(context="\n\n".join(c.as_context() for c in chunks))
        history = self.store.recent(user_id, self.history_turns)
        messages = []
        if language:
            instruction = LANGUAGE_INSTRUCTION.format(language=LANGUAGE_NAMES[language])
            if language == "ar":
                instruction += ARABIC_INSTRUCTION
            messages.append({"role": "system", "content": instruction})
        messages.append({"role": "user", "content": text})
        emergency = is_emergency(text)

        start = [{"role": "system", "content": system}]
        try:
            reply = await self.llm.chat(start + history + messages)
            if history and language and detect_language(reply) not in (language, None):
                # Small models tend to stay in the language of the previous messages.
                reply = await self.llm.chat(start + messages)
        except LLMError as exc:
            log.error("LLM error for %s: %s", user_id, exc)
            # A patient in pain still gets the number when the model is down.
            return with_emergency_number(FALLBACK_REPLY, language, self.emergency_number) if emergency else FALLBACK_REPLY

        if emergency:
            reply = with_emergency_number(reply, language, self.emergency_number)
        self.store.add(user_id, "user", text)
        self.store.add(user_id, "assistant", reply)
        return reply

    def reset(self, user_id: str) -> None:
        self.store.clear(user_id)
        if self.booking:
            self.booking.clear(user_id)


async def create_assistant(settings: Settings) -> Assistant:
    llm = build_client(settings)
    try:  # Also loads the model, so the first customer does not wait for it.
        await llm.chat([{"role": "user", "content": "Hello"}])
    except LLMError as exc:
        model = settings.ollama_model if settings.llm_provider == "ollama" else settings.openai_model
        raise RuntimeError(f"The chat model '{model}' does not answer. Check its name in backend/.env. {exc}") from exc
    kb = KnowledgeBase(load_chunks(settings.knowledge_file), llm)
    await kb.build()
    store = ConversationStore(settings.db_path)
    return Assistant(llm, kb, store, settings.history_turns, settings.top_k, settings.emergency_number, BookingDesk(settings.db_path))
