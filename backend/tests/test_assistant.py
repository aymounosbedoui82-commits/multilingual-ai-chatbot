"""Tests with a fake LLM, so they run without Ollama or an API key.

Run from the backend folder:  python -m pytest -q
"""

import asyncio
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

import api
from assistant import ARABIC_INSTRUCTION, FALLBACK_REPLY, LANGUAGE_INSTRUCTION, Assistant, detect_language, is_arabic
from llm import LLMError, OllamaClient
from memory import ConversationStore
from rag import KnowledgeBase, load_chunks

KNOWLEDGE = Path(__file__).resolve().parent.parent / "knowledge" / "clinic.md"
VOCAB = ["hour", "price", "tnd", "insurance", "cnam", "child", "emergenc", "appointment", "parking", "whiten"]


class FakeLLM:
    """Embeds text by counting keywords; 'chats' by echoing what it received."""

    def __init__(self, fail_chat=False, fail_embed=False):
        self.fail_chat = fail_chat
        self.fail_embed = fail_embed
        self.last_messages = None

    async def chat(self, messages):
        self.last_messages = messages
        if self.fail_chat:
            raise LLMError("model offline")
        return f"echo: {messages[-1]['content']}"

    async def embed(self, texts):
        if self.fail_embed:
            raise LLMError("no embedding model")
        return [[t.lower().count(w) + 0.01 for w in VOCAB] for t in texts]


def make_assistant(llm=None):
    llm = llm or FakeLLM()
    kb = KnowledgeBase(load_chunks(KNOWLEDGE), llm)
    asyncio.run(kb.build())
    return Assistant(llm, kb, ConversationStore(":memory:"), history_turns=2, top_k=3), llm


def test_load_chunks_reads_every_section():
    chunks = load_chunks(KNOWLEDGE)
    titles = [c.title for c in chunks]
    assert len(chunks) == 10
    assert "Opening hours" in titles and "Emergencies" in titles
    assert all(c.text for c in chunks)


def test_search_finds_the_relevant_section():
    llm = FakeLLM()
    kb = KnowledgeBase(load_chunks(KNOWLEDGE), llm)
    asyncio.run(kb.build())
    results = asyncio.run(kb.search("Do you work with CNAM insurance?", k=2))
    assert "Payment and insurance" in [c.title for c in results]


def test_search_without_embeddings_returns_everything():
    llm = FakeLLM(fail_embed=True)
    kb = KnowledgeBase(load_chunks(KNOWLEDGE), llm)
    asyncio.run(kb.build())
    assert kb.vectors is None
    assert len(asyncio.run(kb.search("hours", k=2))) == 10


@pytest.mark.parametrize(
    "text, expected",
    [
        ("ما هي مواعيد العمل؟", True),
        ("شنوة الأسعار متاعكم", True),
        ("Quels sont vos horaires ?", False),
        ("What are your prices?", False),
        ("123 ???", False),
    ],
)
def test_is_arabic(text, expected):
    assert is_arabic(text) is expected


@pytest.mark.parametrize(
    "text, expected",
    [
        ("كم سعر تنظيف الأسنان؟", "ar"),
        ("Et vous êtes ouverts le samedi ?", "fr"),
        ("Quels sont vos horaires", "fr"),
        ("Acceptez-vous la CNAM ?", "fr"),
        ("Do you accept CNAM?", "en"),
        ("What are your opening hours?", "en"),
        ("CNAM ?", None),
    ],
)
def test_detect_language(text, expected):
    assert detect_language(text) == expected


def test_answer_adds_context_and_language_instruction_last():
    assistant, llm = make_assistant()
    reply = asyncio.run(assistant.answer("u1", "كم سعر تنظيف الأسنان؟"))
    assert reply == "echo: كم سعر تنظيف الأسنان؟"
    assert "Clinic information:" in llm.last_messages[0]["content"]
    # The language instruction sits right before the customer's message.
    assert llm.last_messages[-2] == {
        "role": "system",
        "content": LANGUAGE_INSTRUCTION.format(language="Arabic") + ARABIC_INSTRUCTION,
    }


def test_language_switch_after_arabic_history():
    assistant, llm = make_assistant()
    asyncio.run(assistant.answer("u1", "كم سعر تنظيف الأسنان؟"))
    asyncio.run(assistant.answer("u1", "Et vous êtes ouverts le samedi ?"))
    assert "in French" in llm.last_messages[-2]["content"]
    asyncio.run(assistant.answer("u1", "Do you accept CNAM?"))
    assert "in English" in llm.last_messages[-2]["content"]


def test_answer_keeps_history_per_user():
    assistant, llm = make_assistant()
    asyncio.run(assistant.answer("u1", "Do you have parking?"))
    asyncio.run(assistant.answer("u2", "Avez-vous un parking ?"))
    asyncio.run(assistant.answer("u1", "What are your hours?"))
    roles = [m["role"] for m in llm.last_messages]
    contents = [m["content"] for m in llm.last_messages]
    assert roles == ["system", "user", "assistant", "system", "user"]
    assert "Do you have parking?" in contents and "Avez-vous un parking ?" not in contents


def test_history_is_limited_to_the_last_turns():
    assistant, llm = make_assistant()
    for i in range(5):
        asyncio.run(assistant.answer("u1", f"question {i}"))
    # history_turns=2 -> system + 4 history messages + the new question
    assert len(llm.last_messages) == 6


def test_llm_failure_returns_fallback_and_stores_nothing():
    assistant, _ = make_assistant(FakeLLM(fail_chat=True))
    assert asyncio.run(assistant.answer("u1", "What are your hours?")) == FALLBACK_REPLY
    assert assistant.store.recent("u1", 5) == []


def test_reset_clears_history():
    assistant, _ = make_assistant()
    asyncio.run(assistant.answer("u1", "What are your hours?"))
    assistant.reset("u1")
    assert assistant.store.recent("u1", 5) == []


def test_empty_message_is_ignored():
    assistant, llm = make_assistant()
    assert asyncio.run(assistant.answer("u1", "   ")) == ""
    assert llm.last_messages is None


def test_api_endpoints(monkeypatch):
    assistant, _ = make_assistant()

    async def fake_create(_settings):
        return assistant

    monkeypatch.setattr(api, "create_assistant", fake_create)
    with TestClient(api.app) as client:
        assert client.get("/health").json()["status"] == "ok"

        response = client.post("/chat", json={"user_id": "phone-1", "message": "أين العيادة؟"})
        assert response.status_code == 200
        assert response.json() == {"reply": "echo: أين العيادة؟"}
        assert assistant.store.recent("api:phone-1", 5)

        assert client.post("/reset", json={"user_id": "phone-1"}).status_code == 200
        assert assistant.store.recent("api:phone-1", 5) == []

        assert client.post("/chat", json={"user_id": "phone-1", "message": ""}).status_code == 422


@pytest.mark.parametrize("on_cpu, options", [(True, {"num_gpu": 0}), (False, None)])
def test_embedding_model_can_stay_off_the_gpu(on_cpu, options):
    client = OllamaClient("http://localhost:11434", "chat", "embed", embed_on_cpu=on_cpu)
    sent = {}

    async def fake_post(path, payload):
        sent.update(payload)
        return {"embeddings": [[1.0]]}

    client._post = fake_post
    assert asyncio.run(client.embed(["hi"])) == [[1.0]]
    assert sent.get("options") == options
