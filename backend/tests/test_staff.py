"""The clinic accepts or refuses a request, with a fake Telegram."""

import asyncio
import re
import sqlite3
from pathlib import Path
from types import SimpleNamespace

from telegram.error import TelegramError

from booking import BookingDesk
from staff import CALLBACK_PATTERN, buttons, on_decision, send_new_requests
from test_booking import NOW, chat, desk

STAFF, CUSTOMER = 999, 42


class FakeBot:
    def __init__(self, fails=False):
        self.sent, self.fails = [], fails

    async def send_message(self, chat_id, text, reply_markup=None):
        if self.fails:
            raise TelegramError("offline")
        self.sent.append((chat_id, text))


class FakeQuery:
    def __init__(self, data, chat_id=STAFF):
        self.data, self.message = data, SimpleNamespace(chat=SimpleNamespace(id=chat_id))
        self.from_user = SimpleNamespace(first_name="Aymen")
        self.answers, self.edited = [], ""

    async def answer(self, text):
        self.answers.append(text)

    async def edit_message_text(self, text, reply_markup=None):
        self.edited, self.keyboard = text, reply_markup


def tap(booking_desk, action, bot=None, chat_id=STAFF, booking_id=1):
    bot, query = bot or FakeBot(), FakeQuery(f"booking:{booking_id}:{action}", chat_id)
    context = SimpleNamespace(bot=bot, application=SimpleNamespace(bot_data={"desk": booking_desk, "staff_chat": STAFF}))
    asyncio.run(on_decision(SimpleNamespace(callback_query=query), context))
    return bot, query


def booked(messages=("rdv", "samedi 10h", "Ali", "20123456", "oui"), language="fr", user=f"tg:{CUSTOMER}"):
    booking_desk = desk()
    chat(booking_desk, messages, user=user, language=language)
    return booking_desk


def test_each_request_is_sent_once():
    booking_desk, bot = booked(), FakeBot()
    assert asyncio.run(send_new_requests(bot, booking_desk, STAFF)) == 1
    assert asyncio.run(send_new_requests(bot, booking_desk, STAFF)) == 0
    [(chat_id, text)] = bot.sent
    assert chat_id == STAFF
    assert "Demande n° 1" in text and "Samedi 26/12 à 10h00" in text and "Ali" in text and "20123456" in text


def test_a_request_is_sent_later_when_telegram_is_offline():
    booking_desk = booked()
    try:
        asyncio.run(send_new_requests(FakeBot(fails=True), booking_desk, STAFF))
    except TelegramError:
        pass
    assert asyncio.run(send_new_requests(FakeBot(), booking_desk, STAFF)) == 1


def test_buttons_match_the_handler():
    booking_desk = booked()
    for button in buttons(booking_desk.to_notify()[0]).inline_keyboard[0]:
        assert re.match(CALLBACK_PATTERN, button.callback_data)


def test_accept_tells_the_customer():
    booking_desk = booked()
    bot, query = tap(booking_desk, "accept")
    [(chat_id, text)] = bot.sent
    assert chat_id == CUSTOMER and "confirme votre rendez-vous n° 1" in text and "samedi 26/12 à 10h00" in text
    assert "✅ Acceptée par Aymen. Le client est prévenu." in query.edited
    assert booking_desk.requests()[0][5] == "accepted"


def test_the_customer_is_told_in_their_language():
    arabic = booked(["أريد موعدا", "السبت", "الساعة 10", "علي", "20123456", "نعم"], "ar")
    assert "العيادة تؤكد موعدك" in tap(arabic, "accept")[0].sent[0][1]
    english = booked(["I need an appointment", "Saturday 10 am", "Ali", "20123456", "yes"], "en")
    assert "Sorry, the clinic cannot see you" in tap(english, "refuse")[0].sent[0][1]


def test_after_a_refusal_the_customer_only_gives_another_time():
    booking_desk = booked()
    message = tap(booking_desk, "refuse")[0].sent[0][1]
    assert "9h30, 10h30, 11h00" in message or "9h00, 9h30, 10h30" in message
    replies = chat(booking_desk, ["10h", "10h30", "oui"], user=f"tg:{CUSTOMER}")
    assert "n'est pas disponible" in replies[0]
    assert "pour Ali, téléphone 20123456" in replies[1]
    assert "Demande n° 2" in replies[2]


def test_a_refused_time_is_free_for_other_customers():
    booking_desk = booked()
    tap(booking_desk, "refuse")
    assert "nom du patient" in chat(booking_desk, ["rdv samedi 10h"], user="tg:7")[0]


def test_a_refusal_does_not_disturb_a_request_in_progress():
    booking_desk = booked()
    chat(booking_desk, ["rdv", "lundi"], user=f"tg:{CUSTOMER}")
    tap(booking_desk, "refuse")
    assert "lundi 28/12 à 9h00" in chat(booking_desk, ["9h"], user=f"tg:{CUSTOMER}")[0]


def test_only_the_staff_can_decide():
    booking_desk = booked()
    bot, query = tap(booking_desk, "accept", chat_id=CUSTOMER)
    assert query.answers == ["Réservé à la clinique."] and bot.sent == []
    assert booking_desk.requests()[0][5] == "pending"


def test_a_second_tap_changes_nothing():
    booking_desk = booked()
    tap(booking_desk, "accept")
    bot, query = tap(booking_desk, "refuse")
    assert "Déjà traitée" in query.answers[0] and bot.sent == []
    assert booking_desk.requests()[0][5] == "accepted"


def test_the_staff_must_call_a_customer_who_cannot_be_told():
    for booking_desk, bot in ((booked(user="app-user"), FakeBot()), (booked(), FakeBot(fails=True))):
        assert "appelez le 20123456" in tap(booking_desk, "accept", bot)[1].edited


def test_a_database_from_the_previous_version_is_upgraded(tmp_path):
    path = str(tmp_path / "old.db")
    connection = sqlite3.connect(path)
    connection.execute(
        "CREATE TABLE bookings (id INTEGER PRIMARY KEY AUTOINCREMENT, user_id TEXT, language TEXT, day TEXT, time TEXT, name TEXT, phone TEXT, status TEXT DEFAULT 'pending', created_at TEXT)"
    )
    connection.execute("INSERT INTO bookings (user_id, language, day, time, name, phone, created_at) VALUES ('tg:1', 'fr', '2026-12-26', '10:00', 'Ali', '20123456', '')")
    connection.execute("INSERT INTO bookings (user_id, language, day, time, name, phone, created_at) VALUES ('tg:1', 'fr', '2026-12-22', '10:00', 'Past', '20123456', '')")
    connection.commit()
    assert [b.name for b in BookingDesk(path, now=lambda: NOW).to_notify()] == ["Ali"]


def test_the_example_settings_contain_no_secret():
    lines = (Path(__file__).parent.parent / ".env.example").read_text(encoding="utf-8").splitlines()
    for name in ("TELEGRAM_BOT_TOKEN", "OPENAI_API_KEY", "STAFF_CHAT_ID"):
        assert f"{name}=" in lines
