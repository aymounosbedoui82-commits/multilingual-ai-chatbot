"""Settings, read from environment variables (and the optional .env file)."""

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")
BUSINESS = os.getenv("BUSINESS", "clinic").strip().lower()  # A file of the businesses folder


@dataclass(frozen=True)
class Settings:
    business: str = BUSINESS

    # "ollama" (free, local) or "openai" (any OpenAI-compatible API: OpenAI, Groq...)
    llm_provider: str = os.getenv("LLM_PROVIDER", "ollama").lower()

    ollama_url: str = os.getenv("OLLAMA_URL", "http://localhost:11434")
    ollama_model: str = os.getenv("OLLAMA_MODEL", "gemma3:4b")
    ollama_embed_model: str = os.getenv("OLLAMA_EMBED_MODEL", "bge-m3")
    # On a small GPU (6 GB) the two models do not fit together, and Ollama reloads them for every
    # message. The embedding model is small, so it runs on the CPU. Set to 0 on a larger GPU.
    ollama_embed_on_cpu: bool = os.getenv("OLLAMA_EMBED_ON_CPU", "1") == "1"

    openai_api_key: str = os.getenv("OPENAI_API_KEY", "")
    openai_base_url: str = os.getenv("OPENAI_BASE_URL", "https://api.openai.com/v1")
    openai_model: str = os.getenv("OPENAI_MODEL", "gpt-4o-mini")
    openai_embed_model: str = os.getenv("OPENAI_EMBED_MODEL", "text-embedding-3-small")

    # Each business can have its own bot: TELEGRAM_BOT_TOKEN_GARAGE is used before TELEGRAM_BOT_TOKEN.
    telegram_token: str = os.getenv(f"TELEGRAM_BOT_TOKEN_{BUSINESS.upper()}") or os.getenv("TELEGRAM_BOT_TOKEN", "")
    # The Telegram account or group that accepts or refuses the appointment requests. Empty = off.
    staff_chat_id: str = os.getenv("STAFF_CHAT_ID", "").strip()

    db_path: str = os.getenv("DB_PATH", str(BASE_DIR / "data" / ("conversations.db" if BUSINESS == "clinic" else f"{BUSINESS}.db")))
    knowledge_file: str = os.getenv("KNOWLEDGE_FILE", str(BASE_DIR / "knowledge" / f"{BUSINESS}.md"))

    # Added to the reply when the customer mentions pain, swelling or bleeding. Empty = off.
    emergency_number: str = os.getenv("EMERGENCY_NUMBER", "190")

    history_turns: int = int(os.getenv("HISTORY_TURNS", "6"))
    top_k: int = int(os.getenv("TOP_K", "4"))


settings = Settings()
