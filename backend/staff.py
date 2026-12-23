"""The clinic's side on Telegram: each request arrives with two buttons, Accept and Refuse.

Requests are read from the database, so they also arrive when they were made in the Flutter app,
or while the bot was stopped or offline. The staff texts are in French.
"""

from __future__ import annotations

import asyncio
import logging

from telegram import Bot, InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.error import TelegramError
from telegram.ext import ContextTypes

from booking import Booking, BookingDesk, format_day, format_time

log = logging.getLogger("staff")

CHECK_SECONDS = 3
RETRY_SECONDS = 60
CALLBACK_PATTERN = r"^booking:\d+:(?:accept|refuse)$"
_LANGUAGES = {"fr": "français", "en": "anglais", "ar": "arabe"}


def telegram_chat(user_id: str) -> int | None:
    """The customer's chat, or None when they used another channel (the Flutter app)."""
    return int(user_id[3:]) if user_id.startswith("tg:") else None


def request_text(booking: Booking) -> str:
    return (
        f"🦷 Demande n° {booking.id}\n"
        f"📅 {format_day(booking.day, 'fr').capitalize()} à {format_time(booking.time, 'fr')}\n"
        f"👤 {booking.name}\n"
        f"📞 {booking.phone}\n"
        f"💬 Parle {_LANGUAGES[booking.language]}"
    )


def buttons(booking: Booking) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([[
        InlineKeyboardButton("✅ Accepter", callback_data=f"booking:{booking.id}:accept"),
        InlineKeyboardButton("❌ Refuser", callback_data=f"booking:{booking.id}:refuse"),
    ]])


async def send_new_requests(bot: Bot, desk: BookingDesk, staff_chat: int) -> int:
    requests = desk.to_notify()
    for booking in requests:
        await bot.send_message(staff_chat, request_text(booking), reply_markup=buttons(booking))
        desk.mark_notified(booking.id)
    return len(requests)


async def watch_requests(bot: Bot, desk: BookingDesk, staff_chat: int) -> None:
    while True:
        try:
            await send_new_requests(bot, desk, staff_chat)
            await asyncio.sleep(CHECK_SECONDS)
        except TelegramError as exc:
            log.error("Request not sent to the staff, next try in %s s: %s (has this account sent /start to the bot?)", RETRY_SECONDS, exc)
            await asyncio.sleep(RETRY_SECONDS)


async def on_decision(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    staff_chat, desk = context.application.bot_data["staff_chat"], context.application.bot_data["desk"]
    if not query.message or query.message.chat.id != staff_chat:
        await query.answer("Réservé à la clinique.")
        return

    _, booking_id, action = query.data.split(":")
    booking, changed = desk.decide(int(booking_id), accept=action == "accept")
    if not booking:
        await query.answer("Demande introuvable.")
        return
    status = "✅ Acceptée" if booking.status == "accepted" else "❌ Refusée"
    if not changed:  # A second tap, or a colleague was faster
        await query.answer(f"Déjà traitée : {status}")
        return

    chat, told = telegram_chat(booking.user_id), False
    message = desk.outcome(booking)
    if chat is not None:
        try:
            await context.bot.send_message(chat, message)
            told = True
        except TelegramError as exc:
            log.error("Customer of request %s not told: %s", booking.id, exc)
    note = "Le client est prévenu." if told else f"⚠️ Client non prévenu : appelez le {booking.phone}."
    try:
        await query.answer(status)
        await query.edit_message_text(f"{request_text(booking)}\n\n{status} par {query.from_user.first_name}. {note}")
    except TelegramError as exc:
        log.warning("Staff message of request %s not updated: %s", booking.id, exc)
