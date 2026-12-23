"""LLM clients: Ollama (local) and any OpenAI-compatible API."""

from __future__ import annotations

from typing import Protocol

import httpx

from config import Settings


class LLMError(Exception):
    """Raised when the language model or the embedding model cannot be reached."""


class LLMClient(Protocol):
    async def chat(self, messages: list[dict]) -> str: ...

    async def embed(self, texts: list[str]) -> list[list[float]]: ...


class OllamaClient:
    def __init__(self, url: str, model: str, embed_model: str, embed_on_cpu: bool = True, timeout: float = 180.0):
        self.url = url.rstrip("/")
        self.model = model
        self.embed_model = embed_model
        self.embed_on_cpu = embed_on_cpu
        self.timeout = timeout

    async def chat(self, messages: list[dict]) -> str:
        payload = {
            "model": self.model,
            "messages": messages,
            "stream": False,
            "options": {"temperature": 0.3},
        }
        data = await self._post("/api/chat", payload)
        try:
            return data["message"]["content"].strip()
        except (KeyError, TypeError) as exc:
            raise LLMError(f"Unexpected Ollama response: {data}") from exc

    async def embed(self, texts: list[str]) -> list[list[float]]:
        payload = {"model": self.embed_model, "input": texts}
        if self.embed_on_cpu:
            payload["options"] = {"num_gpu": 0}  # keep the GPU for the chat model
        data = await self._post("/api/embed", payload)
        try:
            return data["embeddings"]
        except (KeyError, TypeError) as exc:
            raise LLMError(f"Unexpected Ollama embed response: {data}") from exc

    async def _post(self, path: str, payload: dict) -> dict:
        try:
            async with httpx.AsyncClient(timeout=self.timeout) as client:
                response = await client.post(self.url + path, json=payload)
                response.raise_for_status()
                return response.json()
        except httpx.HTTPStatusError as exc:  # The body says why, for example "model not found"
            raise LLMError(f"Ollama request failed ({path}): {exc.response.status_code} {exc.response.text[:200]}") from exc
        except httpx.HTTPError as exc:
            raise LLMError(f"Ollama request failed ({path}): {exc}") from exc


class OpenAICompatibleClient:
    def __init__(self, api_key: str, base_url: str, model: str, embed_model: str, timeout: float = 60.0):
        if not api_key:
            raise ValueError("OPENAI_API_KEY is required when LLM_PROVIDER=openai")
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.embed_model = embed_model
        self.timeout = timeout
        self.headers = {"Authorization": f"Bearer {api_key}"}

    async def chat(self, messages: list[dict]) -> str:
        data = await self._post(
            "/chat/completions",
            {"model": self.model, "messages": messages, "temperature": 0.3},
        )
        try:
            return data["choices"][0]["message"]["content"].strip()
        except (KeyError, IndexError, TypeError) as exc:
            raise LLMError(f"Unexpected API response: {data}") from exc

    async def embed(self, texts: list[str]) -> list[list[float]]:
        data = await self._post("/embeddings", {"model": self.embed_model, "input": texts})
        try:
            return [item["embedding"] for item in data["data"]]
        except (KeyError, TypeError) as exc:
            raise LLMError(f"Unexpected embeddings response: {data}") from exc

    async def _post(self, path: str, payload: dict) -> dict:
        try:
            async with httpx.AsyncClient(timeout=self.timeout, headers=self.headers) as client:
                response = await client.post(self.base_url + path, json=payload)
                response.raise_for_status()
                return response.json()
        except httpx.HTTPError as exc:
            raise LLMError(f"API request failed ({path}): {exc}") from exc


def build_client(settings: Settings) -> LLMClient:
    if settings.llm_provider == "ollama":
        return OllamaClient(
            settings.ollama_url, settings.ollama_model, settings.ollama_embed_model, settings.ollama_embed_on_cpu
        )
    if settings.llm_provider == "openai":
        return OpenAICompatibleClient(
            settings.openai_api_key,
            settings.openai_base_url,
            settings.openai_model,
            settings.openai_embed_model,
        )
    raise ValueError(f"Unknown LLM_PROVIDER: {settings.llm_provider!r} (use 'ollama' or 'openai')")
