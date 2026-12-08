"""A small retrieval layer: split the knowledge file into sections and find the relevant ones."""

from __future__ import annotations

import logging
import math
from dataclasses import dataclass
from pathlib import Path

from llm import LLMClient, LLMError

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class Chunk:
    title: str
    text: str

    def as_context(self) -> str:
        return f"### {self.title}\n{self.text}"


def load_chunks(path: str | Path) -> list[Chunk]:
    """Split a Markdown file into one chunk per '## ' section."""
    chunks: list[Chunk] = []
    title, lines = None, []
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        if line.startswith("## "):
            if title and "".join(lines).strip():
                chunks.append(Chunk(title, "\n".join(lines).strip()))
            title, lines = line[3:].strip(), []
        elif title is not None:
            lines.append(line)
    if title and "".join(lines).strip():
        chunks.append(Chunk(title, "\n".join(lines).strip()))
    if not chunks:
        raise ValueError(f"No '## ' sections found in {path}")
    return chunks


def _normalize(vector: list[float]) -> list[float]:
    norm = math.sqrt(sum(x * x for x in vector)) or 1.0
    return [x / norm for x in vector]


class KnowledgeBase:
    def __init__(self, chunks: list[Chunk], llm: LLMClient):
        self.chunks = chunks
        self.llm = llm
        self.vectors: list[list[float]] | None = None

    async def build(self) -> None:
        """Embed every chunk once. Without embeddings, search() returns all chunks."""
        try:
            texts = [f"{c.title}\n{c.text}" for c in self.chunks]
            self.vectors = [_normalize(v) for v in await self.llm.embed(texts)]
            log.info("Knowledge base ready: %d sections embedded", len(self.chunks))
        except LLMError as exc:
            self.vectors = None
            log.warning("Embeddings unavailable, using the whole knowledge base: %s", exc)

    async def search(self, query: str, k: int) -> list[Chunk]:
        if self.vectors is None or len(self.chunks) <= k:
            return list(self.chunks)
        try:
            query_vector = _normalize((await self.llm.embed([query]))[0])
        except LLMError as exc:
            log.warning("Query embedding failed, using the whole knowledge base: %s", exc)
            return list(self.chunks)
        scores = [sum(a * b for a, b in zip(query_vector, v)) for v in self.vectors]
        best = sorted(range(len(scores)), key=scores.__getitem__, reverse=True)[:k]
        return [self.chunks[i] for i in sorted(best)]
