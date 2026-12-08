"""Telegram front end for the assistant.

Run: python telegram_bot.py   (needs TELEGRAM_BOT_TOKEN in .env)
"""

from __future__ import annotations

import logging

from telegram import Update
from telegram.constants import ChatAction
from telegram.error import NetworkError
from telegram.ext import Application, CommandHandler, ContextTypes, MessageHandler, filters

from assistant import Assistant, create_assistant
from config import settings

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
    application.bot_data["assistant"] = await create_assistant(settings)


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
        .build()
    )
    application.add_handler(CommandHandler("start", start))
    application.add_handler(CommandHandler("reset", reset))
    application.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, on_message))
    application.add_error_handler(on_error)
    application.run_polling(allowed_updates=Update.ALL_TYPES)


if __name__ == "__main__":
    main()
