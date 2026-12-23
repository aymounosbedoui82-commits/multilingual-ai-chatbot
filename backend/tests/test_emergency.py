"""The emergency number is a rule in the code, so it can be tested without a model."""

import asyncio

import pytest

from assistant import FALLBACK_REPLY, Assistant
from emergency import is_emergency
from memory import ConversationStore
from rag import KnowledgeBase, load_chunks
from test_assistant import KNOWLEDGE, FakeLLM


def make_assistant(llm):
    kb = KnowledgeBase(load_chunks(KNOWLEDGE), llm)
    asyncio.run(kb.build())
    return Assistant(llm, kb, ConversationStore(":memory:"), emergency_number="190")


@pytest.mark.parametrize(
    "text", ["أسناني تؤلمني كثيرا", "عندي ألم شديد", "لثتي متورمة", "J'ai mal aux dents", "Ma gencive saigne", "My tooth hurts", "My gum is swollen"]
)
def test_emergencies_are_recognised(text):
    assert is_emergency(text)


@pytest.mark.parametrize("text", ["كم سعر التبييض؟", "Quels sont vos horaires ?", "Do you have parking?", "أين العالم؟"])
def test_ordinary_questions_are_not_emergencies(text):
    assert not is_emergency(text)


def test_the_number_is_added_when_the_model_forgets_it():
    reply = asyncio.run(make_assistant(FakeLLM()).answer("u1", "J'ai très mal aux dents"))
    assert reply.endswith("En cas d'urgence en dehors des heures d'ouverture, appelez le 190.")


def test_the_number_is_not_repeated():
    reply = asyncio.run(make_assistant(FakeLLM()).answer("u1", "J'ai mal aux dents, le 190 répond ?"))
    assert reply.count("190") == 1


def test_the_number_is_given_even_when_the_model_is_down():
    reply = asyncio.run(make_assistant(FakeLLM(fail_chat=True)).answer("u1", "أسناني تؤلمني"))
    assert reply.startswith(FALLBACK_REPLY) and "190" in reply
