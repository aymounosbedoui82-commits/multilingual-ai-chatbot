"""Evaluate the assistant with the real models: eval/dataset.json (clinic) or eval/dataset_<business>.json.

Run from the backend folder, with Ollama running:
    python eval/run_eval.py                    # retrieval + answers
    python eval/run_eval.py --retrieval-only   # fast, embedding model only
    python eval/run_eval.py --runs 3           # ask every question 3 times

The business is BUSINESS in .env. The full answers are written to eval/results/
"""

from __future__ import annotations

import argparse
import asyncio
import json
import re
import sys
import time
from datetime import datetime
from pathlib import Path

EVAL_DIR = Path(__file__).resolve().parent
sys.path[:0] = [str(EVAL_DIR.parent), str(EVAL_DIR)]

from assistant import FALLBACK_REPLY, Assistant, detect_language  # noqa: E402
from businesses import load_business  # noqa: E402
from config import settings  # noqa: E402
from llm import build_client  # noqa: E402
from memory import ConversationStore  # noqa: E402
from rag import KnowledgeBase, load_chunks  # noqa: E402
from scoring import INVENTED_FACTS, forbidden_terms, invented_prices, missing_facts  # noqa: E402

DATASET = EVAL_DIR / ("dataset.json" if settings.business == "clinic" else f"dataset_{settings.business}.json")
RESULTS_DIR = EVAL_DIR / "results"

# French names that also appear in correct English answers
PROPER_NAMES = ("Clinique Dentaire Yasmine", "Avenue de la République", "bulletin de soins", "Garage Yasmine Auto", "Route de Monastir", "carte grise")


# Small multilingual models sometimes slip a Russian, Korean or Chinese word into an answer
FOREIGN_SCRIPT = re.compile(r"[\u0400-\u04ff\u0e00-\u0e7f\u3040-\u30ff\u3400-\u9fff\uac00-\ud7af]+")
LATIN_WORD = re.compile(r"[a-zà-ÿ]{3,}", re.IGNORECASE)
HALF_LATIN_WORD = re.compile(r"[\u0621-\u064a][a-zA-Z]{1,2}(?![a-zA-Z])")  # "80 تND"
LATIN_ALLOWED_IN_ARABIC = {"tnd", "cnam", "samu", "whatsapp", "clinique", "clinic", "dentaire", "yasmine", "contact", "example", "com", "garage", "auto"}


def language_problem(reply: str, expected: str) -> str | None:
    foreign = FOREIGN_SCRIPT.findall(reply)
    if foreign:
        return f"language: foreign words ({', '.join(foreign)})"
    for name in PROPER_NAMES:
        reply = reply.replace(name, "")
    if expected == "ar":
        latin = [w for w in LATIN_WORD.findall(reply) if w.lower() not in LATIN_ALLOWED_IN_ARABIC]
        latin += HALF_LATIN_WORD.findall(reply)
        if latin:
            return f"language: Latin words in an Arabic answer ({', '.join(latin)})"
    found = detect_language(reply)
    unsure = found is None and expected != "ar"  # a short Latin reply, French or English
    return None if found == expected or unsure else f"language: {found} instead of {expected}"


async def check_retrieval(kb: KnowledgeBase, case: dict, k: int) -> bool | None:
    """Is the right section among the k sections sent to the model? None for out-of-scope questions."""
    if case["section"] is None:
        return None
    found = await kb.search(case["question"], k)
    if len(found) > k:  # rag.py falls back to the whole file when an embedding fails
        raise SystemExit("Embedding failed during the evaluation: the score would be false. Is Ollama running?")
    return case["section"] in [c.title for c in found]


def find_problems(case: dict, reply: str, knowledge: str) -> list[str]:
    problems = [f"missing: {fact}" for fact in missing_facts(reply, case["expect"])]
    problems += [f"forbidden: {term}" for term in forbidden_terms(reply, case.get("forbid", []))]
    problems += [f"invented: {amount} TND" for amount in invented_prices(reply, knowledge)]
    problems += [f"invented: {fact}" for fact in forbidden_terms(reply, INVENTED_FACTS)]
    return problems + list(filter(None, [language_problem(reply, case["lang"])]))


async def check_answer(assistant: Assistant, case: dict, run: int, knowledge: str) -> dict:
    user = f"eval-{case['id']}-{run}"  # new user = empty history
    for earlier in case.get("history", []):
        await assistant.answer(user, earlier)
    start = time.perf_counter()
    reply = await assistant.answer(user, case["question"])
    seconds = time.perf_counter() - start
    if reply.startswith(FALLBACK_REPLY):
        raise SystemExit("The chat model did not answer. Is Ollama running, and is the model installed?")

    return {"reply": reply, "seconds": seconds, "problems": find_problems(case, reply, knowledge)}


def percent(values: list[bool]) -> str:
    return f"{sum(values)}/{len(values)} ({100 * sum(values) / len(values):.0f}%)" if values else "-"


def summary(rows: list[dict], k: int) -> list[tuple[str, str]]:
    hits = [r["hit"] for r in rows if r["hit"] is not None]
    lines = [(f"Right section in top {k}", percent(hits))]
    answers = [a for r in rows for a in r["answers"]]
    if answers:
        def free_of(prefix: str) -> str:
            return percent([not any(p.startswith(prefix) for p in a["problems"]) for a in answers])

        lines += [
            ("Correct answers (all checks)", percent([not a["problems"] for a in answers])),
            ("  expected facts present", free_of("missing")),
            ("  right language", free_of("language")),
            ("  nothing invented (known cases)", free_of("invented")),
        ]
        for group in dict.fromkeys(r["case"]["group"] for r in rows):
            group_answers = [a for r in rows if r["case"]["group"] == group for a in r["answers"]]
            lines.append((f"  {group}", percent([not a["problems"] for a in group_answers])))
        lines.append(("Average time per answer", f"{sum(a['seconds'] for a in answers) / len(answers):.1f} s"))
    return lines


def write_report(rows: list[dict], lines: list[tuple[str, str]], models: str, chat_model: str) -> Path:
    out = ["# Evaluation report", "", f"{datetime.now():%Y-%m-%d %H:%M} · {models}", "", "| Metric | Result |", "|---|---|"]
    out += [f"| {name.strip()} | {value} |" for name, value in lines]
    for row in rows:
        case = row["case"]
        section = {True: "found", False: "NOT found", None: "out of scope"}[row["hit"]]
        out += ["", f"## {case['id']}", "", f"**Question:** {case['question']}", "", f"**Section:** {case['section'] or '-'} ({section})"]
        for answer in row["answers"]:
            verdict = "PASS" if not answer["problems"] else "FAIL: " + "; ".join(answer["problems"])
            out += ["", f"**{verdict}** ({answer['seconds']:.1f} s)", ""]
            out += [f"> {line}" for line in answer["reply"].splitlines()]
    RESULTS_DIR.mkdir(exist_ok=True)
    report = RESULTS_DIR / f"{re.sub(r'[^a-zA-Z0-9.]+', '-', chat_model)}{'' if settings.business == 'clinic' else '-' + settings.business}.md"  # ':' is not allowed on Windows
    report.write_text("\n".join(out) + "\n", encoding="utf-8")
    return report


async def evaluate(llm, runs: int = 1, retrieval_only: bool = False, k: int = settings.top_k) -> list[dict]:
    cases = json.loads(DATASET.read_text(encoding="utf-8"))
    knowledge = Path(settings.knowledge_file).read_text(encoding="utf-8")
    kb = KnowledgeBase(load_chunks(settings.knowledge_file), llm)
    await kb.build()
    if kb.vectors is None:
        raise SystemExit("No embeddings, so retrieval cannot be measured. Start Ollama, then: ollama pull bge-m3")
    business = load_business(settings.business)
    number = business.safety.number or settings.emergency_number
    assistant = Assistant(llm, kb, ConversationStore(":memory:"), settings.history_turns, k, number, business=business)

    rows = []
    for number, case in enumerate(cases, 1):
        hit = await check_retrieval(kb, case, k)
        answers = [] if retrieval_only else [await check_answer(assistant, case, run, knowledge) for run in range(runs)]
        rows.append({"case": case, "hit": hit, "answers": answers})
        failed = ["search"] if hit is False else []
        failed += ["answer"] if any(a["problems"] for a in answers) else []
        # Arabic is unreadable in many Windows terminals, so the details go to the report.
        print(f"[{number:2}/{len(cases)}] {'FAIL' if failed else 'PASS'}  {case['id']}  {' + '.join(failed)}", flush=True)
    return rows


def main() -> None:
    parser = argparse.ArgumentParser(description="Evaluate the assistant")
    parser.add_argument("--runs", type=int, default=1, help="ask every question N times (default 1)")
    parser.add_argument("--retrieval-only", action="store_true", help="only test the search, not the answers")
    parser.add_argument("--k", type=int, default=settings.top_k, help=f"sections sent to the model (default {settings.top_k})")
    args = parser.parse_args()

    if settings.llm_provider == "ollama":
        chat_model, embed_model = settings.ollama_model, settings.ollama_embed_model
    else:
        chat_model, embed_model = settings.openai_model, settings.openai_embed_model
    models = f"{chat_model} + {embed_model}, top {args.k}, {args.runs} run(s)"
    print(f"Evaluating {settings.business}: {models}\n")

    rows = asyncio.run(evaluate(build_client(settings), args.runs, args.retrieval_only, args.k))
    lines = summary(rows, args.k)
    print()
    for name, value in lines:
        print(f"{name:32} {value}")
    print(f"\nFull answers: {write_report(rows, lines, models, chat_model)}")


if __name__ == "__main__":
    main()
