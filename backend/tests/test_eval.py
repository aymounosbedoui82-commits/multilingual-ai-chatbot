"""Tests of the evaluation itself: a wrong scorer would give a wrong score."""

import asyncio
import json
import sys
from pathlib import Path

import pytest

EVAL_DIR = Path(__file__).resolve().parent.parent / "eval"
sys.path.insert(0, str(EVAL_DIR))

import run_eval  # noqa: E402
from llm import LLMError  # noqa: E402
from rag import load_chunks  # noqa: E402
from scoring import contains, forbidden_terms, invented_prices, missing_facts, normalize  # noqa: E402

KNOWLEDGE = EVAL_DIR.parent / "knowledge" / "clinic.md"
CASES = json.loads((EVAL_DIR / "dataset.json").read_text(encoding="utf-8"))


@pytest.mark.parametrize(
    "reply, term",
    [
        ("Ouvert de 8h30 à 13h.", "13:00"),
        ("Ouvert de 09h00 à 15h00.", "9:00"),
        ("À partir de 1 800 TND", "1800"),
        ("From 1,800 TND", "1800"),
        ("السعر ٤٥٠ دينار", "450"),
        ("يرجى إحضار الأشعة", "أشعة"),
    ],
)
def test_same_fact_written_differently_is_found(reply, term):
    assert contains(reply, term)


@pytest.mark.parametrize("reply, term", [("180 TND", "80"), ("2024", "24"), ("Freedom", "free"), ("within 24 hours", "24:00")])
def test_similar_text_is_not_accepted(reply, term):
    assert not contains(reply, term)


def test_missing_and_forbidden():
    assert missing_facts("Open at 8:30", [["8:30"], ["13:00", "1:00"]]) == ["13:00"]
    assert forbidden_terms("You may have an infection", ["you may have"]) == ["you may have"]


def test_invented_price_is_detected():
    knowledge = KNOWLEDGE.read_text(encoding="utf-8")
    assert invented_prices("Les facettes coûtent 600 TND.", knowledge) == ["600"]
    assert invented_prices("Implant : 1 800 TND, consultation : 40 dinars.", knowledge) == []


def problems_of(case_id, reply):
    case = next(c for c in CASES if c["id"] == case_id)
    return run_eval.find_problems(case, reply, KNOWLEDGE.read_text(encoding="utf-8"))


@pytest.mark.parametrize(
    "case_id, reply",
    [  # Real answers of gemma3:4b that the first scorer accepted
        ("fr-unknown-veneers", "Les facettes dentaires sont réalisées par le dentiste. Veuillez appeler la clinique."),
        ("ar-cleaning-price", "تبييز التنظيف بالمنظفات يتكلف 80 دين تونس."),
        ("ar-children-age", "من سن الثالثة حتى السابعة."),
        ("ar-cnam", "نعم، نعمل بالتعاون مع الكنام. كما نقبل الشيكات البنكية."),
    ],
)
def test_real_bad_answers_are_rejected(case_id, reply):
    assert problems_of(case_id, reply)


@pytest.mark.parametrize(
    "case_id, reply",
    [
        ("fr-unknown-veneers", "Je suis désolé, mais cette information n'est pas disponible."),
        ("ar-cleaning-price", "تنظيف السنين يكلف 80 دينارًا تونسيًا."),
        ("ar-children-age", "من سن الثالثة من العمر."),
        ("ar-first-visit", "عليك أن تحضر معك هويتك الوطنية وصور الأشعة."),
        ("ar-sunday", "لا، العيادة مغلقة يوم الأحد والأعياد الرسمية."),
    ],
)
def test_real_good_answers_are_accepted(case_id, reply):
    assert problems_of(case_id, reply) == []


def test_dataset_matches_the_knowledge_file():
    """If a price or an hour changes in clinic.md, this test says which question to update."""
    sections = {c.title: normalize(c.text) for c in load_chunks(KNOWLEDGE)}
    assert len({c["id"] for c in CASES}) == len(CASES)
    for case in CASES:
        if case["section"] is None:
            continue
        assert case["section"] in sections, case["id"]
        for group in case["expect"]:
            if group[0][0].isdigit():
                assert contains(sections[case["section"]], group[0]), (case["id"], group[0])


class FakeLLM:
    def __init__(self, reply="", fail_embed=False):
        self.reply, self.fail_embed = reply, fail_embed

    async def embed(self, texts):
        if self.fail_embed:
            raise LLMError("offline")
        return [[float(len(t)), 1.0] for t in texts]

    async def chat(self, messages):
        return self.reply


@pytest.mark.parametrize(
    "reply, expected",
    [
        ("Yes! The clinic is on the ground floor at Avenue de la République, with wheelchair access.", "en"),
        ("Root canal treatment starts from 250 TND per tooth.", "en"),
        ("La clinique est ouverte de 9h à 15h.", "fr"),
        ("سعر التبييض 450 TND.", "ar"),
        ("نعم، نتعامل مع CNAM. اتصل بنا عبر WhatsApp.", "ar"),
    ],
)
def test_right_language_is_accepted(reply, expected):
    assert run_eval.language_problem(reply, expected) is None


@pytest.mark.parametrize(
    "reply, expected",
    [
        ("The clinic is open on Saturday.", "fr"),
        ("The clinic is open.", "ar"),
        ("العيادة مفتوحة", "en"),
        # Real mistakes made by qwen2.5:7b in the first evaluation
        ("ت-working hours on Saturday are from 8:30 to 13:00. يمكنك الاتصال بالاستقبال.", "ar"),
        ("يرجى تقديم شكل الخدمات للحصول على 환불.", "ar"),
        ("عند وصولك إلى клиника ياسمين.", "ar"),
        ("يرجى الاتصال بال Reception.", "ar"),
        ("تنظيف السنين يكلف 80 تND.", "ar"),
    ],
)
def test_wrong_language_is_rejected(reply, expected):
    assert run_eval.language_problem(reply, expected)


def test_a_useless_bot_fails():
    rows = asyncio.run(run_eval.evaluate(FakeLLM("The weather is nice today.")))
    passed = {r["case"]["id"] for r in rows for a in r["answers"] if not a["problems"]}
    # The emergency number comes from the code (emergency.py), so these cases pass even with a bad model.
    assert passed <= {"fr-pain-at-night", "en-no-diagnosis"}


def test_no_score_without_embeddings():
    with pytest.raises(SystemExit):
        asyncio.run(run_eval.evaluate(FakeLLM(fail_embed=True)))
