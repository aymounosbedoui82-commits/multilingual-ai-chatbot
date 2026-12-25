# Multilingual AI Assistant: Telegram bot + REST API + Flutter app

An AI customer-service assistant that answers in **Arabic, French and English** from a business's own information. It comes with two demos, a **dental clinic** and a **car workshop** (both fictional), built on the same engine: each business is one settings file and one Markdown file.

## Demo

<p align="center">
  <img src="docs/telegram.jpg" alt="Telegram bot answering in Arabic" width="300">
  &nbsp;&nbsp;
  <img src="docs/app.jpg" alt="Flutter app answering in Arabic, French and English" width="300">
</p>
<p align="center"><em>Left: the Telegram bot answers in Arabic. Right: the Flutter app switches between Arabic, French and English in one conversation.</em></p>

## How it works

One Python core serves two front ends:

```mermaid
flowchart LR
    TG["Telegram users"] --> BOT["telegram_bot.py"]
    APP["Flutter app"] --> API["api.py<br/>FastAPI"]
    BOT --> CORE["assistant.py<br/>language detection · booking · RAG · memory"]
    API --> CORE
    CORE --> LLM["LLM<br/>Ollama (local) or<br/>OpenAI-compatible API"]
    CORE --> BIZ["businesses/<br/>clinic.py · garage.py"]
    CORE --> KB["knowledge/<br/>clinic.md · garage.md"]
    CORE --> DB[("SQLite<br/>conversations · requests")]
```

## Features

- **Three languages**: each message is answered in its own language, even when the customer switches mid-conversation. Arabic means standard Arabic: dialects are not supported yet.
- **Answers from your own data (RAG)**: the knowledge file is split into sections, embedded, and only the relevant sections are sent to the model.
- **Appointment requests**: day, time, name, phone, confirmation, in the three languages. The code decides every step, not the model: closed days, times outside opening hours and full slots are refused. Questions asked in the middle are answered, then the booking continues.
- **Staff side on Telegram**: each request reaches the clinic with two buttons, Accept and Refuse. The customer is told in their own language; after a refusal, they only have to choose another time.
- **One engine, several businesses**: opening hours, booking questions, wording, safety rules and staff buttons are in one file per business. The workshop also asks for the car and the problem.
- **"Is my car ready?"**: the workshop announces "being repaired" and "ready" with one tap, and the customer is told in their own language. If they ask, the answer comes from the database, not from the model.
- **Conversation memory**: each user keeps their own short history in SQLite.
- **Local or cloud model**: free local models with Ollama, or OpenAI / Groq / any OpenAI-compatible API by changing one setting.
- **Two channels, one brain**: a Telegram bot and a REST API used by the Flutter app (and usable by a website widget).
- **Flutter app**: chat UI with right-to-left display for Arabic, suggestions and conversation reset.
- **Safety advice in the code**: pain or bleeding at the clinic, failing brakes, smoke or a fuel smell at the workshop. The advice is added even if the model forgets it or is offline.
- **Greetings and thanks** get an instant fixed reply in the right language, without calling the model.
- **Tested**: 276 backend tests run with a fake model, no API key needed.
- **Evaluated**: 24 questions for the clinic and 20 for the workshop, in Arabic, French and English, measure the real models (see [Evaluation](#evaluation)).

## Project structure

```
backend/
  assistant.py      prompt, language handling, history, fallback
  booking.py        appointment requests; run it to list the saved ones
  emergency.py      adds the safety advice of the business
  staff.py          Accept / Refuse and progress buttons for the team on Telegram
  small_talk.py     fixed replies to greetings and thanks
  rag.py            knowledge sections + embedding search
  llm.py            Ollama and OpenAI-compatible clients
  memory.py         SQLite conversation store
  api.py            FastAPI: POST /chat, POST /reset, GET /health
  telegram_bot.py   Telegram bot (/start, /reset, /id, free text)
  businesses/       one settings file per business: clinic.py, garage.py
  knowledge/        the facts of each business: clinic.md, garage.md
  eval/             questions of each business, scoring rules, evaluation script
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

ollama pull gemma3:4b       # chat model (multilingual)
ollama pull bge-m3          # multilingual embedding model

python -m pytest -q         # optional: run the tests
uvicorn api:app --host 0.0.0.0 --port 8000     # API, docs at http://localhost:8000/docs
python telegram_bot.py                         # Telegram bot (needs TELEGRAM_BOT_TOKEN)
```

The demo is the clinic. For the workshop, set `BUSINESS=garage` in `.env`; with its own bot in `TELEGRAM_BOT_TOKEN_GARAGE`, both can run at the same time.

To receive the appointment requests, send `/id` to the bot from the staff account (or group), copy the line into `.env`, and restart the bot.

### 2. Flutter app

```bash
cd app
flutter create --project-name smartdesk_app --platforms android .
flutter pub get
flutter run                                         # Android emulator
flutter run --dart-define=API_URL=http://YOUR_PC_IP:8000   # real phone on the same Wi-Fi
```

## Evaluation

`backend/eval` asks the real models 24 questions about the clinic (11 in Arabic, 7 in French, 6 in English) and 20 about the workshop (7, 7 and 6), including conversations where the customer changes language, and checks four things: the right section was found, the expected facts are in the answer, the language is right, and nothing known to be false was added.

```bash
cd backend
python eval/run_eval.py --runs 3         # full evaluation, needs Ollama
python eval/run_eval.py --retrieval-only # search only, fast
```

Results on 24 December 2026, 3 runs per question, RTX 3050 laptop GPU (6 GB):

| Gemma 3 4B + BGE-M3 | Clinic | Workshop |
|---|---|---|
| Right section in the top 4 | 22/22 | 17/17 |
| **Correct answers** | **68/72 (94%)** | **58/60 (97%)** |
| First try on new questions | not measured | 45/60 (75%) |
| Average time per answer | 1.3 s | 0.9 s |

The same clinic questions gave 69/72 an hour earlier: the model does not write the same answer every time, so one point up or down means nothing.

The workshop went from 45 to 58 by correcting its data, the code and the scorer on these same 20 questions. The first try is the honest estimate for questions it has never seen.

Gemma replaced Qwen 2.5 7B after a comparison on the first 20 questions: 57/60 against 50/60.

What the evaluation showed:

- **The first score was wrong.** Reviewing the answers one by one showed that the scorer accepted Arabic answers with Korean or Russian words in them, so the rules were made stricter. The instructions and the rules were adjusted on these same questions, so expect a lower score on new ones.
- **The smaller model won.** Qwen mixes Chinese, Russian or English words into Arabic answers. Gemma does not.
- **A score does not replace a real user.** The bot had 95% when its first try on a phone failed on "Bonjour": it answered in Arabic, with the opening hours. Greetings moved to the code, and conversations were added to the questions.
- **Sometimes the data is the problem.** A French customer asking about Saturday was told about Sunday. The instructions were fine: the days were written in English only. Writing them in three languages fixed it.
- **More data is not always better.** One extra sentence about booking in the knowledge file lowered the score from 69 to 63: the model forgot the 24-hour notice and the free braces assessment. The sentence was removed, because the code already handles booking.
- **A passing score can hide a wrong answer.** On the first try of the workshop, the scorer counted 51/60. Reading the 60 answers and correcting the scorer gave 45: among others, it had accepted the price of a timing belt for a clutch three times, and "we do not pray motorcycles" (one wrong letter in Arabic) twice.
- **The language of the data leaks into the answers.** After a few Arabic sentences were added to the workshop file, a French question got an Arabic answer. The code now detects this and asks again, with the language written next to the question.
- **Safety belongs in the code.** One change in the instructions made the model forget the emergency number for a patient in pain at night. The number is now added by `emergency.py`.
- **A 12x speed-up.** The chat and embedding models did not fit together in 6 GB, so Ollama reloaded them for every message. Running the embedding model on the CPU cut the average answer from 22.5 s to 1.9 s (Qwen, 20 questions). On a larger GPU, set `OLLAMA_EMBED_ON_CPU=0`.

Known limits: a vague question ("the price of a repair") does not always get prices, and the model sometimes invents an upper age limit for children (1 of 3 answers in the last run) or forgets that the first braces assessment is free (1 of 3). The workshop bot sometimes says it does not paint cars, although nothing in its data says so (2 of 3 answers): list the services you do not offer. Tunisian dialect was tested too, and was not reliable enough to keep. Customers of the Flutter app are not told about the decision: the staff message asks to call them. The prices and repair times of the workshop are invented for the demo. The Flutter app still shows the texts of the clinic. The calendar knows the fixed public holidays but not the religious ones, whose dates move every year. The evaluation does not cover booking, which has its own tests.

## Adapt it to another business

1. Copy `backend/businesses/garage.py` and `backend/knowledge/garage.md` under a new name, and change their content.
2. Add the business to `backend/businesses/__init__.py`.
3. Set `BUSINESS=<name>` in `.env` and restart.
4. Write 20 questions in `backend/eval/dataset_<name>.json` and read every answer.

## Tech stack

Python · FastAPI · python-telegram-bot · Ollama (Gemma 3, BGE-M3) · OpenAI-compatible APIs · SQLite · Flutter / Dart

## Author

**Aymen Bedoui**, AI chatbot developer (Arabic · French · English).
Available for freelance projects on [Upwork](https://www.upwork.com/freelancers/~01bc657b95df9fccfb).

## License

MIT
