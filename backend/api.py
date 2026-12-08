"""REST API used by the Flutter app (and any website chat widget).

Run:  uvicorn api:app --host 0.0.0.0 --port 8000
Docs: http://localhost:8000/docs
"""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

from assistant import create_assistant
from config import settings

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")


@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.assistant = await create_assistant(settings)
    yield


app = FastAPI(title="Multilingual AI Assistant API", version="1.0.0", lifespan=lifespan)

# Open CORS so a demo web widget can call the API. Restrict the origins in production.
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])


class ChatRequest(BaseModel):
    user_id: str = Field(min_length=1, max_length=64, examples=["app-123"])
    message: str = Field(min_length=1, max_length=2000, examples=["Quels sont vos horaires ?"])


class ChatResponse(BaseModel):
    reply: str


class ResetRequest(BaseModel):
    user_id: str = Field(min_length=1, max_length=64)


@app.get("/health")
async def health() -> dict:
    return {"status": "ok", "provider": settings.llm_provider}


@app.post("/chat", response_model=ChatResponse)
async def chat(body: ChatRequest, request: Request) -> ChatResponse:
    reply = await request.app.state.assistant.answer(f"api:{body.user_id}", body.message)
    return ChatResponse(reply=reply)


@app.post("/reset")
async def reset(body: ResetRequest, request: Request) -> dict:
    request.app.state.assistant.reset(f"api:{body.user_id}")
    return {"status": "ok"}
