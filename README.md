# Multilingual AI Assistant: Telegram bot + REST API + Flutter app

An AI customer-service assistant that answers in **Arabic, French and English** from a business's own information. The demo plays the receptionist of a fictional dental clinic; swap one Markdown file to adapt it to any business.

## Demo

<p align="center">
  <img src="docs/telegram.jpg" alt="Telegram bot answering a question written in Tunisian Arabic" width="300">
  &nbsp;&nbsp;
  <img src="docs/app.jpg" alt="Flutter app answering in Arabic, French and English" width="300">
</p>
<p align="center"><em>Left: the Telegram bot understands a question in Tunisian dialect. Right: the Flutter app switches between Arabic, French and English in one conversation.</em></p>

## How it works

One Python core serves two front ends:

```mermaid
flowchart LR
    TG["Telegram users"] --> BOT["telegram_bot.py"]
    APP["Flutter app"] --> API["api.py<br/>FastAPI"]
    BOT --> CORE["assistant.py<br/>language detection · RAG · memory"]
    API --> CORE
    CORE --> LLM["LLM<br/>Ollama (local) or<br/>OpenAI-compatible API"]
    CORE --> KB["knowledge/clinic.md"]
    CORE --> DB[("SQLite<br/>conversations")]
```

## Features

- **Three languages**: each message is answered in its own language, even when the customer switches mid-conversation. Tunisian and other Arabic dialects are understood and answered in simple Arabic.
- **Answers from your own data (RAG)**: the knowledge file is split into sections, embedded, and only the relevant sections are sent to the model. No invented prices or opening hours.
- **Conversation memory**: each user keeps their own short history in SQLite.
- **Local or cloud model**: free local models with Ollama, or OpenAI / Groq / any OpenAI-compatible API by changing one setting.
- **Two channels, one brain**: a Telegram bot and a REST API used by the Flutter app (and usable by a website widget).
- **Flutter app**: chat UI with right-to-left display for Arabic, suggestions and conversation reset.
- **Tested**: 23 backend tests run with a fake model, no API key needed.

## Project structure

```
backend/
  assistant.py      prompt, language handling, history, fallback
  rag.py            knowledge sections + embedding search
  llm.py            Ollama and OpenAI-compatible clients
  memory.py         SQLite conversation store
  api.py            FastAPI: POST /chat, POST /reset, GET /health
  telegram_bot.py   Telegram bot (/start, /reset, free text)
  knowledge/clinic.md
  tests/
app/                Flutter client (lib/, test/)
```

## Run it

### 1. Backend

```bash
cd backend
python -m venv .venv
# Windows: .venv\Scripts\activate    macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env        # then edit .env

ollama pull qwen2.5:7b      # chat model (multilingual)
ollama pull bge-m3          # multilingual embedding model

python -m pytest -q         # optional: run the tests
uvicorn api:app --host 0.0.0.0 --port 8000     # API, docs at http://localhost:8000/docs
python telegram_bot.py                         # Telegram bot (needs TELEGRAM_BOT_TOKEN)
```

### 2. Flutter app

```bash
cd app
flutter create --project-name smartdesk_app --platforms android .
flutter pub get
flutter run                                         # Android emulator
flutter run --dart-define=API_URL=http://YOUR_PC_IP:8000   # real phone on the same Wi-Fi
```

## Adapt it to another business

Edit `backend/knowledge/clinic.md` (one `## ` section per topic) and the first line of `SYSTEM_PROMPT` in `assistant.py`. Restart the bot and the API.

## Tech stack

Python · FastAPI · python-telegram-bot · Ollama (Qwen 2.5, BGE-M3) · OpenAI-compatible APIs · SQLite · Flutter / Dart

## Author

**Aymen Bedoui**, AI chatbot developer (Arabic · French · English).
Available for freelance projects on [Upwork](https://www.upwork.com/freelancers/~01bc657b95df9fccfb).

## License

MIT
