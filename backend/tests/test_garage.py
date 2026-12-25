"""The car workshop: the same engine with another file of the businesses folder."""

import asyncio
import json
import re

import pytest

from booking import BookingDesk, wants_booking
from businesses import BUSINESSES, GARAGE, load_business
from businesses.garage import GARAGE_PHONE, HOURS, RAMADAN_HOURS
from emergency import is_emergency
from memory import ConversationStore
from rag import KnowledgeBase, load_chunks
from small_talk import small_talk_reply
from staff import buttons, request_text, stage_buttons
from test_assistant import KNOWLEDGE, Assistant, FakeLLM
from test_booking import NOW, chat
from test_staff import CUSTOMER, tap

GARAGE_FILE = KNOWLEDGE.parent / "garage.md"
BOOKING = {
    "fr": ["Ma voiture fait un bruit quand je freine", "samedi 9h", "Clio 4, 2018", "Sami", "20000000", "oui"],
    "en": ["My car makes a noise when I brake", "Saturday 9 am", "Clio 4, 2018", "Sami", "20000000", "yes"],
    "ar": ["سيارتي تصدر صوت غريب", "السبت الساعة 9", "كليو 2018", "سامي", "20000000", "نعم"],
}


def desk():
    return BookingDesk(":memory:", now=lambda: NOW, business=GARAGE)


def booked(language="fr"):
    booking_desk = desk()
    chat(booking_desk, BOOKING[language], user=f"tg:{CUSTOMER}", language=language)
    return booking_desk


def make_garage():
    llm = FakeLLM()
    kb = KnowledgeBase(load_chunks(GARAGE_FILE), llm)
    asyncio.run(kb.build())
    return Assistant(llm, kb, ConversationStore(":memory:"), 2, 3, GARAGE_PHONE, desk(), GARAGE), llm


@pytest.mark.parametrize(
    "text",
    ["Ma voiture ne démarre plus", "Je veux changer mes freins", "Je voudrais faire une vidange", "J'ai besoin d'une révision", "My car won't start", "I need an oil change", "I want to bring my car", "سيارتي لا تشتغل", "أريد تغيير الزيت", "أريد إصلاح سيارتي", "rdv demain 9h", "There is a clicking noise when I turn the wheel, what is broken?", "Un bruit quand je tourne", "صوت غريب عند الفرملة"],
)
def test_these_messages_start_a_booking(text):
    assert wants_booking(text, GARAGE)


@pytest.mark.parametrize(
    "text",
    ["Combien coûte une vidange ?", "How much is an oil change?", "كم سعر تغيير الزيت؟", "Je veux changer mon rendez-vous", "I want to cancel my appointment", "أريد تغيير موعدي", "Vous réparez les motos ?", "Do you repair hybrid cars?", "Je voudrais savoir le prix des plaquettes"],
)
def test_these_messages_do_not(text):
    assert not wants_booking(text, GARAGE)


def test_a_problem_is_not_diagnosed_and_not_asked_twice():
    booking_desk = desk()
    replies = chat(booking_desk, BOOKING["fr"])
    assert "mécanicien doit examiner" in replies[0] and "remorquer" in replies[0]
    assert "samedi 26/12 à 9h00" in replies[1] and "Quelle est votre voiture" in replies[1]
    assert "pour « Ma voiture fait un bruit quand je freine », voiture : Clio 4, 2018. Nom : Sami" in replies[4]
    assert booking_desk.to_notify()[0].details == {"need": "Ma voiture fait un bruit quand je freine", "car": "Clio 4, 2018"}


@pytest.mark.parametrize("language, word", [("fr", "Demande n° 1"), ("en", "Request no. 1"), ("ar", "الطلب رقم 1")])
def test_the_booking_works_in_three_languages(language, word):
    booking_desk = desk()
    assert word in chat(booking_desk, BOOKING[language], language=language)[-1]


def test_without_a_problem_the_work_is_asked():
    replies = chat(desk(), ["Je veux un rendez-vous", "samedi 9h", "le frein ne stop pas bien la voiture", "Golf 7"])
    assert "Que faut-il faire" in replies[1]
    assert "Quelle est votre voiture" in replies[2]
    assert "Quel est votre nom" in replies[3]


def test_a_price_question_during_the_booking_goes_to_the_assistant():
    booking_desk = desk()
    chat(booking_desk, BOOKING["fr"][:2])
    reply = booking_desk.handle("u1", "Combien coûtent les plaquettes ?", "fr")
    assert reply.is_question and "Quelle est votre voiture" in reply.text


@pytest.mark.parametrize("message", ["annuler", "stop", "non merci"])
def test_the_customer_can_stop_at_the_new_questions(message):
    booking_desk = desk()
    chat(booking_desk, ["rdv samedi 9h", message])
    assert not booking_desk.active("u1")


def test_two_cars_per_hour():
    booking_desk = desk()
    for user in ("a", "b"):
        chat(booking_desk, BOOKING["fr"], user=user)
    assert "n'est pas disponible" in chat(booking_desk, BOOKING["fr"][:2], user="c")[1]


@pytest.mark.parametrize("text", ["Je n'ai plus de freins", "Il y a de la fumée", "Voyant rouge allumé", "The brakes don't work", "smell of petrol", "My oil light is on, can I still drive?", "Le voyant d'huile est allumé", "the engine is overheating", "الفرامل لا تعمل", "رائحة بنزين", "دخان من المحرك"])
def test_danger_gets_the_safety_advice(text):
    assistant, _ = make_garage()
    reply = asyncio.run(assistant.answer("u1", text))
    assert "⚠️" in reply and GARAGE_PHONE in reply


@pytest.mark.parametrize("text", ["Je veux changer les plaquettes de frein", "How much are brake pads?", "كم سعر الفرامل؟", "Mes feux arrière", "J'ai mal aux dents"])
def test_ordinary_questions_do_not(text):
    assert not is_emergency(text, GARAGE.safety)


def test_the_staff_sees_the_car_and_the_problem():
    booking = booked().to_notify()[0]
    text = request_text(booking, GARAGE)
    assert "🔧 Demande n° 1" in text and "🛠 Ma voiture fait un bruit" in text and "🚗 Clio 4, 2018" in text
    assert len(buttons(booking).inline_keyboard[0]) == 2


def test_the_work_is_announced_step_by_step():
    booking_desk = booked()
    bot, query = tap(booking_desk, "accept")
    assert "l'atelier confirme" in bot.sent[0][1]
    assert [b.text for b in query.keyboard.inline_keyboard[0]] == ["🔧 En réparation", "✅ Voiture prête"]
    bot, query = tap(booking_desk, "repair")
    assert bot.sent == [(CUSTOMER, "🔧 Sami, votre voiture (Clio 4, 2018) est en réparation. Je vous écris dès qu'elle est prête.")]
    assert [b.text for b in query.keyboard.inline_keyboard[0]] == ["✅ Voiture prête"]
    bot, query = tap(booking_desk, "ready")
    assert "est prête" in bot.sent[0][1] and query.keyboard is None and "✅ Voiture prête par Aymen" in query.edited


@pytest.mark.parametrize("language, word", [("en", "is ready"), ("ar", "جاهزة")])
def test_ready_is_announced_in_the_language_of_the_customer(language, word):
    booking_desk = booked(language)
    tap(booking_desk, "accept")
    assert word in tap(booking_desk, "ready")[0].sent[0][1]


def test_stages_cannot_go_back_or_start_before_the_decision():
    booking_desk = booked()
    assert "Déjà traitée" in tap(booking_desk, "ready")[1].answers[0]
    tap(booking_desk, "accept")
    tap(booking_desk, "ready")
    for action in ("repair", "ready", "unknown"):
        bot, query = tap(booking_desk, action)
        assert bot.sent == [] and "Déjà traitée" in query.answers[0]
    assert stage_buttons(booking_desk.advance(1, "ready")[0], booking_desk) is None


@pytest.mark.parametrize("question, language", [("Ma voiture est prête ?", "fr"), ("Is my car ready?", "en"), ("هل سيارتي جاهزة؟", "ar")])
def test_is_my_car_ready_is_answered_from_the_database(question, language):
    booking_desk, user = booked(), f"tg:{CUSTOMER}"
    ask = lambda u=user: booking_desk.progress_reply(u, question, language)  # noqa: E731
    pending = ask()
    assert "1" in pending
    tap(booking_desk, "accept")
    assert "26/12" in ask()
    tap(booking_desk, "ready")
    assert ask().startswith("✅")
    assert GARAGE_PHONE in ask("tg:7")


def test_other_messages_are_not_about_progress():
    booking_desk = booked()
    for text in ("Combien coûte une vidange ?", "Merci", "Do you repair hybrid cars?"):
        assert booking_desk.progress_reply(f"tg:{CUSTOMER}", text, "fr") is None


def test_no_clinic_word_is_left_in_the_workshop():
    clinic = re.compile(r"cliniqu|clinic|patient|dent(?:s|ist|aire)?\b|عيادة|العيادة|المريض|أسنان", re.IGNORECASE)
    booking_desk = desk()
    for language, texts in booking_desk._texts.items():
        for key, text in texts.items():
            assert not clinic.search(text), (language, key)
    everything = [GARAGE.system_prompt, GARAGE.welcome, *GARAGE.greetings.values(), GARAGE_FILE.read_text(encoding="utf-8")]
    assert not any(clinic.search(text) for text in everything)
    assert "Garage Yasmine Auto" in small_talk_reply("Bonjour", GARAGE.greetings)


def test_the_assistant_uses_the_workshop_prompt():
    assistant, llm = make_garage()
    asyncio.run(assistant.answer("u1", "What are your hours?"))
    assert "Garage Yasmine Auto" in llm.last_messages[0]["content"]


def test_rules_are_the_same_as_in_the_knowledge_file():
    text = GARAGE_FILE.read_text(encoding="utf-8")
    assert GARAGE_PHONE in text
    lines = {line.split(" ")[0]: line for line in text.splitlines()}
    for word, hours in (("Monday", HOURS[0]), ("Saturday", HOURS[5]), ("During", RAMADAN_HOURS)):
        assert f"{hours[0].hour}:{hours[0].minute:02} to {hours[1].hour}:{hours[1].minute:02}" in lines[word]


def test_every_business_is_complete():
    for key, business in BUSINESSES.items():
        assert load_business(key) is business and (KNOWLEDGE.parent / f"{key}.md").exists()
        assert "{context}" in business.system_prompt and set(business.greetings) == set(business.visit) == {"ar", "fr", "en"}
        for item in business.fields:
            assert set(item.ask) == set(item.summary) == {"ar", "fr", "en"}
        for stage in business.stages:
            assert set(stage.message) == {"ar", "fr", "en"}
    with pytest.raises(SystemExit):
        load_business("bakery")


def test_the_evaluation_questions_match_the_knowledge_file():
    cases = json.loads((KNOWLEDGE.parent.parent / "eval" / "dataset_garage.json").read_text(encoding="utf-8"))
    titles = {chunk.title for chunk in load_chunks(GARAGE_FILE)}
    knowledge = GARAGE_FILE.read_text(encoding="utf-8")
    assert len({case["id"] for case in cases}) == len(cases) == 20
    for case in cases:
        assert case["section"] in titles | {None}, case["id"]
        for group in case["expect"]:
            price = re.match(r"(\d+) tnd$", group[0])
            assert not price or f"{price[1]} TND" in knowledge, case["id"]


@pytest.mark.parametrize("message, danger", [
    ("Mon moteur fume", True), ("La pédale de frein est molle", True), ("Le volant est bloqué", True), ("Mon pneu a éclaté", True),
    ("Je fume, je peux attendre dehors ?", False), ("Quel est le prix des freins ?", False),
])
def test_danger_sentences_found_while_preparing_the_video(message, danger):
    assert is_emergency(message, GARAGE.safety) is danger


def test_a_new_problem_replaces_an_unfinished_request():
    """Found while filming: a request about smoke, left open, was saved for a customer who spoke of his brakes."""
    booking_desk = desk()
    chat(booking_desk, ["There is smoke coming from my engine, can I drive to you?"], language="en")
    replies = chat(booking_desk, BOOKING["en"], language="en")
    assert "Which day" in str(replies[0])
    assert "noise when I brake" in str(booking_desk.to_notify()[0].details)


def test_a_detail_with_a_day_is_not_a_new_request():
    booking_desk = desk()
    chat(booking_desk, ["My car makes a noise when I brake"], language="en")
    chat(booking_desk, ["Saturday 9 am, the noise is loud"], language="en")
    assert booking_desk._drafts["u1"][0].day and "when I brake" in str(booking_desk._drafts["u1"][0].details)
