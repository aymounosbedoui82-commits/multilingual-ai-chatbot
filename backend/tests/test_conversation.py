"""Greetings, language changes and start-up: problems found by a real user on Telegram."""

import asyncio
from dataclasses import replace

import pytest

import assistant as assistant_module
from assistant import create_assistant
from config import settings
from small_talk import small_talk_reply
from test_assistant import FakeLLM, make_assistant


@pytest.mark.parametrize(
    "message, start",
    [("Bonjour", "Bonjour"), ("Hello 👋", "Hello"), ("السلام عليكم", "مرحبا"), ("أهلاً!", "مرحبا"), ("Merci beaucoup !", "Avec plaisir"), ("Thank you", "You're welcome"), ("شكرًا", "على الرحب")],
)
def test_greetings_and_thanks_get_a_fixed_reply(message, start):
    assert small_talk_reply(message).startswith(start)


@pytest.mark.parametrize("message", ["Bonjour, quels sont vos horaires ?", "Hello. Where are you your place", "مرحبا، كم سعر التبييض؟", "Merci de m'appeler", "hi, price?"])
def test_a_greeting_with_a_question_goes_to_the_model(message):
    assert small_talk_reply(message) is None


def test_a_reply_in_the_wrong_language_is_asked_again_without_history():
    class StuckInArabic(FakeLLM):
        async def chat(self, messages):
            self.last_messages = messages
            has_history = any(m["role"] == "assistant" for m in messages)
            return "أوقات العمل من الاثنين إلى السبت." if has_history or "كم" in messages[-1]["content"] else "Nous sommes ouverts le samedi."

    assistant, _ = make_assistant(StuckInArabic())
    asyncio.run(assistant.answer("u1", "كم سعر التبييض؟"))
    assert asyncio.run(assistant.answer("u1", "Quels sont vos horaires ?")) == "Nous sommes ouverts le samedi."


def test_the_second_try_repeats_the_language_next_to_the_question():
    class FollowsTheData(FakeLLM):  # Arabic words in the data were enough to get an Arabic answer
        async def chat(self, messages):
            return "Je n'ai pas cette information." if "uniquement en français" in messages[-1]["content"] else "لا توجد معلومات عن ذلك."

    assistant, _ = make_assistant(FollowsTheData())
    assert asyncio.run(assistant.answer("u1", "Vous faites la peinture ?")) == "Je n'ai pas cette information."
    assert "uniquement" not in str(assistant.store.recent("u1", 2))


def test_a_wrong_model_name_stops_the_start(monkeypatch):
    monkeypatch.setattr(assistant_module, "build_client", lambda _: FakeLLM(fail_chat=True))
    wrong = replace(settings, llm_provider="ollama", ollama_model="OLLAMA_MODEL=gemma3:4b", db_path=":memory:")
    with pytest.raises(RuntimeError, match="OLLAMA_MODEL=gemma3:4b"):
        asyncio.run(create_assistant(wrong))
