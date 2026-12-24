"""The booking conversation. The clock is fixed: Wednesday 23 December 2026, 18:00 in Tunis."""

import asyncio
from datetime import date, datetime, time

import pytest

from booking import TUNIS, BookingDesk, parse_day, parse_phone, parse_time, wants_booking
from businesses.clinic import CLINIC_PHONE, HOURS, RAMADAN_HOURS
from test_assistant import KNOWLEDGE, FakeLLM, make_assistant

NOW = datetime(2026, 12, 23, 18, 0, tzinfo=TUNIS)
TODAY = NOW.date()


def desk():
    return BookingDesk(":memory:", now=lambda: NOW)


def chat(booking, messages, user="u1", language="fr"):
    return [reply.text if (reply := booking.handle(user, m, language)) else None for m in messages]


@pytest.mark.parametrize(
    "text",
    ["Je veux un rendez vous", "Comment prendre un rendez vous", "rdv svp", "Je veux amener mon enfant. Il a des caries.", "أريد موعدا", "مرحبا. لدي ألم كبير في اسناني و أريد أن افحصهم", "كيف أحجز موعدا؟", "I need an appointment", "I'd like to see a dentist", "rdv demain 8h30", "موعد غدا", "Can I have an appointment?"],
)
def test_booking_intent(text):
    assert wants_booking(text)


@pytest.mark.parametrize(
    "text",
    ["أريد تغيير موعدي، ماذا أفعل؟", "Je veux annuler mon rendez-vous", "I want to cancel my appointment", "كم سعر الفحص؟", "Quels sont vos horaires ?", "Je voudrais savoir le prix d'un implant", "Do you have parking?", "Can I pay by card?", "I have an appointment tomorrow", "J'ai un rendez-vous demain à 9h", "لدي موعد غدا"],
)
def test_other_questions_do_not_start_a_booking(text):
    assert not wants_booking(text)


@pytest.mark.parametrize(
    "text, expected",
    [
        ("samedi matin", date(2026, 12, 26)), ("Saturday", date(2026, 12, 26)), ("يوم السبت", date(2026, 12, 26)), ("demain", date(2026, 12, 24)),
        ("après-demain", date(2026, 12, 25)), ("غدا", date(2026, 12, 24)), ("28/12", date(2026, 12, 28)), ("le 28", date(2026, 12, 28)), ("le 5", date(2027, 1, 5)),
        ("5 janvier", date(2027, 1, 5)), ("January 5", date(2027, 1, 5)), ("5 جانفي", date(2027, 1, 5)), ("١٠/١", date(2027, 1, 10)), ("31/02", None), ("je ne sais pas", None),
    ],
)
def test_days(text, expected):
    assert parse_day(text, TODAY)[0] == expected


@pytest.mark.parametrize(
    "text, expected",
    [
        ("10h", time(10)), ("10h30", time(10, 30)), ("à 14:30", time(14, 30)), ("3 pm", time(15)), ("9 am", time(9)), ("الساعة 10", time(10)), ("العاشرة والنصف", time(10, 30)),
        ("10", time(10)), ("3", time(15)), ("midi", time(12)), ("الثامنة و النصف", time(8, 30)), ("الساعة 8 ونصف", time(8, 30)), ("التاسعة إلا ربع", time(8, 45)), ("الثامنة مساء", time(20)),
        ("8h et demie", time(8, 30)), ("9h et quart", time(9, 15)), ("half past 9", time(9, 30)), ("منتصف النهار", None), ("l'après-midi", None), ("99h", None),
    ],
)
def test_times(text, expected):
    assert parse_time(text, bare_number=True) == expected


def test_phone_numbers():
    assert parse_phone("+216 20 123 456") == "+21620123456"
    assert parse_phone("mon numéro: 20.123.456") == "20123456"
    assert parse_phone("12345") is None


def test_a_complete_booking_in_french():
    booking = desk()
    replies = chat(booking, ["Je veux un rendez-vous", "samedi", "10h", "Ali Test", "20 123 456", "oui"])
    assert replies[0].startswith("Avec plaisir")
    assert "Samedi 26/12" in replies[1] and "8h30 et 12h30" in replies[1]
    assert "samedi 26/12 à 10h00" in replies[4] and "20123456" in replies[4]
    assert "Demande n° 1" in replies[5] and "confirmer" in replies[5]
    assert booking.requests() == [(1, "2026-12-26", "10:00", "Ali Test", "20123456", "pending")]
    assert not booking.active("u1")


@pytest.mark.parametrize(
    "language, messages",
    [("ar", ["أريد موعدا", "السبت", "الساعة 10", "علي", "20123456", "نعم"]), ("en", ["I need an appointment", "Saturday", "10 am", "Ali", "20123456", "yes"])],
)
def test_the_same_booking_in_arabic_and_english(language, messages):
    booking = desk()
    chat(booking, messages, language=language)
    assert booking.requests()[0][1:3] == ("2026-12-26", "10:00")


def test_everything_in_the_first_message():
    assert "10h30" in chat(desk(), ["Je voudrais un rdv samedi à 10h30"])[0]


@pytest.mark.parametrize("day, word", [("dimanche", "fermée"), ("01/01", "fermée"), ("24/12/2025", "passée"), ("15/06", "trop loin"), ("aujourd'hui", "plus de place")])
def test_impossible_days_are_refused(day, word):
    booking = desk()
    replies = chat(booking, ["rdv", day, "lundi"])
    assert word in replies[1]
    assert "Lundi 28/12" in replies[2]


@pytest.mark.parametrize("at", ["7h30", "13h", "20h", "10h10"])
def test_times_outside_the_slots_are_refused(at):
    replies = chat(desk(), ["rdv", "samedi", at])
    assert "n'est pas disponible" in replies[2] and "propose" in replies[2]


def test_a_full_slot_is_not_offered():
    booking = desk()
    for i in range(3):
        chat(booking, ["rdv", "samedi", "10h", "Ali", "20123456", "oui"], user=f"u{i}")
    reply = chat(booking, ["rdv", "samedi", "10h"], user="late")[2]
    assert "n'est pas disponible" in reply and "10h00" not in reply.split(":")[1]


def test_change_of_time_at_the_end_and_cancel():
    booking = desk()
    replies = chat(booking, ["rdv", "samedi", "10h", "Ali", "20123456", "plutôt 11h", "oui"])
    assert "11h00" in replies[5]
    assert booking.requests()[0][2] == "11:00"
    assert "abandonnée" in chat(booking, ["rdv", "lundi", "annuler"])[2]
    assert "abandonnée" in chat(booking, ["rdv", "lundi", "10h", "Ali", "20123456", "non"])[5]
    assert len(booking.requests()) == 1


def test_rules_are_the_same_as_in_the_knowledge_file():
    text = KNOWLEDGE.read_text(encoding="utf-8")
    assert CLINIC_PHONE in text
    lines = {line.split(" ")[0]: line for line in text.splitlines()}
    for word, hours in (("Monday", HOURS[0]), ("Saturday", HOURS[5])):
        assert f"{hours[0].hour}:{hours[0].minute:02} to {hours[1].hour}:{hours[1].minute:02}" in lines[word]
    assert f"{RAMADAN_HOURS[0].hour}:00 to {RAMADAN_HOURS[1].hour}:00" in lines["During"]


def test_a_question_during_the_booking_is_answered_then_the_booking_continues():
    assistant, llm = make_assistant()
    assistant.booking = desk()
    ask = lambda m: asyncio.run(assistant.answer("u1", m))  # noqa: E731
    ask("Je veux un rendez-vous")
    reply = ask("Combien coûte la consultation ?")
    assert reply.startswith("echo: Combien") and "Vous pouvez écrire par exemple : samedi" in reply
    assert "Samedi 26/12" in ask("samedi")


def test_pain_and_booking_together_give_the_emergency_number():
    assistant, _ = make_assistant()
    assistant.booking, assistant.emergency_number = desk(), "190"
    reply = asyncio.run(assistant.answer("u1", "لدي ألم كبير في اسناني و أريد أن افحصهم"))
    assert reply.startswith("سلامتك") and "ما اليوم" in reply and "190" in reply


@pytest.mark.parametrize("message", ["Bonjour", "merci", "oui", "12"])
def test_these_are_not_names(message):
    assert "nom du patient" in chat(desk(), ["rdv", "samedi 10h", message])[2]


@pytest.mark.parametrize("message, name", [("Je m'appelle Ali", "Ali"), ("My name is John Smith.", "John Smith"), ("اسمي علي", "علي"), ("Zoé Ben Ali", "Zoé Ben Ali"), ("Anas", "Anas")])
def test_names_are_cleaned_and_do_not_change_the_language(message, name):
    booking = desk()
    replies = chat(booking, ["rdv", "samedi 10h"]) + [booking.handle("u1", message, "ar").text] + chat(booking, ["20123456"])
    assert replies[2].startswith("Merci.")
    assert f"pour {name}, téléphone" in replies[3]


@pytest.mark.parametrize("messages", [["rdv", "non merci"], ["rdv", "samedi", "non"], ["rdv", "samedi 10h", "لا"], ["rdv", "samedi 10h", "Ali", "non"]])
def test_no_stops_the_booking_at_every_step(messages):
    booking = desk()
    chat(booking, messages)
    assert not booking.active("u1") and booking.requests() == []


def test_afternoon_gets_afternoon_times():
    assert "14h30, 15h00, 15h30" in chat(desk(), ["rdv", "lundi", "l'après-midi"])[2]


@pytest.mark.parametrize("language, message", [("ar", "أريد أن أفحص أسناني في أقرب وقت"), ("ar", "أقرب موعد"), ("fr", "rendez-vous au plus tôt"), ("en", "earliest appointment")])
def test_the_soonest_appointment(language, message):
    booking = desk()
    reply = chat(booking, [message, "8h30"], language=language)
    assert "24/12" in reply[0] and ("8:30" in reply[0] or "8h30" in reply[0])
    assert "24/12" in reply[1]


def test_24_hours_notice_is_not_asked_for_an_appointment_tomorrow_morning():
    messages = ["Ali", "20123456", "oui"]
    assert "24 heures" not in chat(desk(), ["rdv demain 8h30", *messages])[3]
    assert "24 heures" in chat(desk(), ["rdv samedi 8h30", *messages])[3]


@pytest.mark.parametrize("text, kind, word", [("Hello, I have severe pain in My teeth", "sorry", "earliest"), ("J'ai très mal aux dents", "désolé", "au plus tôt"), ("عندي ألم في أسناني", "سلامتك", "أقرب موعد")])
def test_pain_gets_kind_words_and_the_way_to_an_appointment(text, kind, word):
    assistant, _ = make_assistant()
    assistant.booking, assistant.emergency_number = desk(), "190"
    reply = asyncio.run(assistant.answer("u1", text))
    assert kind in reply and "190" in reply and word in reply and CLINIC_PHONE in reply


def test_a_question_about_treatments_gets_no_sympathy():
    assistant, _ = make_assistant()
    assistant.booking = desk()
    for text in ("Do you treat abscesses?", "هل لديكم علاج للخراج؟", "Is an implant painful?"):
        assert asyncio.run(assistant.answer("u1", text)) == f"echo: {text}"


def test_reset_forgets_an_unfinished_booking():
    assistant, _ = make_assistant()
    assistant.booking = desk()
    asyncio.run(assistant.answer("u1", "rdv"))
    assistant.reset("u1")
    assert not assistant.booking.active("u1")
