"""Telegram front end for the assistant.

Run: python telegram_bot.py   (needs TELEGRAM_BOT_TOKEN in .env)
"""

from __future__ import annotations

import asyncio
import logging

from telegram import Update
from telegram.constants import ChatAction
from telegram.error import NetworkError
from telegram.ext import Application, CallbackQueryHandler, CommandHandler, ContextTypes, MessageHandler, filters

from assistant import Assistant, create_assistant
from config import settings
from staff import CALLBACK_PATTERN, on_decision, watch_requests

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
logging.getLogger("httpx").setLevel(logging.WARNING)
log = logging.getLogger("telegram_bot")

# Telegram's default timeouts (5 s) are too short on slow or unstable connections.
TELEGRAM_TIMEOUT = 30.0

WELCOME = (
    "👋 Bonjour ! Hello! مرحبا!\n\n"
    "I'm the virtual assistant of Clinique Dentaire Yasmine (demo).\n"
    "Je suis l'assistant virtuel de la Clinique Dentaire Yasmine (démo).\n"
    "أنا المساعد الافتراضي لعيادة ياسمين لطب الأسنان (نسخة تجريبية).\n\n"
    "Ask me about opening hours, prices, insurance or appointments, in French, English or Arabic.\n"
    "/reset starts a new conversation."
)

RESET_DONE = "🔄 New conversation. / Nouvelle conversation. / محادثة جديدة."


def _assistant(context: ContextTypes.DEFAULT_TYPE) -> Assistant:
    return context.application.bot_data["assistant"]


async def post_init(application: Application) -> None:
    assistant = application.bot_data["assistant"] = await create_assistant(settings)
    if not settings.staff_chat_id:
        log.warning("STAFF_CHAT_ID is empty: requests are saved, but nobody receives them. Send /id to the bot to get the number.")
        return
    application.bot_data |= {"desk": assistant.booking, "staff_chat": int(settings.staff_chat_id)}
    application.bot_data["watcher"] = asyncio.create_task(watch_requests(application.bot, assistant.booking, int(settings.staff_chat_id)))
    log.info("Appointment requests go to the staff chat")


async def post_stop(application: Application) -> None:
    if watcher := application.bot_data.get("watcher"):
        watcher.cancel()


async def show_id(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await update.message.reply_text(f"STAFF_CHAT_ID={update.effective_chat.id}")


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await update.message.reply_text(WELCOME)


async def reset(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    _assistant(context).reset(f"tg:{update.effective_user.id}")
    await update.message.reply_text(RESET_DONE)


async def on_message(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    try:
        await context.bot.send_chat_action(update.effective_chat.id, ChatAction.TYPING)
    except NetworkError:
        pass  # The "typing…" indicator is optional; the answer still goes out.
    reply = await _assistant(context).answer(f"tg:{update.effective_user.id}", update.message.text)
    if reply:
        await update.message.reply_text(reply)


async def on_error(update: object, context: ContextTypes.DEFAULT_TYPE) -> None:
    if isinstance(context.error, NetworkError):
        log.warning("Telegram network problem (will keep running): %s", context.error)
    else:
        log.error("Unexpected error", exc_info=context.error)


def main() -> None:
    if not settings.telegram_token:
        raise SystemExit("TELEGRAM_BOT_TOKEN is missing: add it to backend/.env")
    if settings.staff_chat_id and not settings.staff_chat_id.lstrip("-").isdigit():
        raise SystemExit("STAFF_CHAT_ID must be a number: send /id to the bot to get it")
    application = (
        Application.builder()
        .token(settings.telegram_token)
        .connect_timeout(TELEGRAM_TIMEOUT)
        .read_timeout(TELEGRAM_TIMEOUT)
        .write_timeout(TELEGRAM_TIMEOUT)
        .pool_timeout(TELEGRAM_TIMEOUT)
        .get_updates_connect_timeout(TELEGRAM_TIMEOUT)
        .get_updates_read_timeout(TELEGRAM_TIMEOUT)
        .get_updates_write_timeout(TELEGRAM_TIMEOUT)
        .get_updates_pool_timeout(TELEGRAM_TIMEOUT)
        .post_init(post_init)
        .post_stop(post_stop)
        .build()
    )
    application.add_handler(CommandHandler("start", start))
    application.add_handler(CommandHandler("reset", reset))
    application.add_handler(CommandHandler("id", show_id))
    if settings.staff_chat_id:
        application.add_handler(CallbackQueryHandler(on_decision, pattern=CALLBACK_PATTERN))
    application.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, on_message))
    application.add_error_handler(on_error)
    application.run_polling(allowed_updates=Update.ALL_TYPES)


if __name__ == "__main__":
    main()
