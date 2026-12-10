"""Maintenance knowledge-base retrieval (RAG over local docs).

Corpus: Markdown files in ``data/kb/`` with ``id/title/tags`` frontmatter,
chunked by section. Two interchangeable retrievers behind one interface:

* ``GeminiEmbeddingRetriever`` — used when ``GEMINI_API_KEY`` is set.
  Embeddings via the Gemini ``embedContent`` REST endpoint (httpx, no SDK).
* ``TfidfRetriever`` — scikit-learn TF-IDF cosine similarity. The keyless
  default, and the fallback if Gemini calls fail. The active mode is
  always reported (health endpoint + UI) so nobody mistakes TF-IDF
  results for embedding search.

Retrieved chunks carry stable citation ids (``KB-CRACK-002``) that the
report drafter must cite.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass
from pathlib import Path

import httpx


@dataclass
class Chunk:
    doc_id: str
    title: str
    section: str
    text: str

    @property
    def citation(self) -> str:
        return f"[{self.doc_id}]"

    def as_dict(self, score: float) -> dict:
        return {
            "doc_id": self.doc_id,
            "title": self.title,
            "section": self.section,
            "text": self.text,
            "score": round(float(score), 4),
            "citation": self.citation,
        }


def load_chunks(kb_dir: Path) -> list[Chunk]:
    chunks: list[Chunk] = []
    for path in sorted(Path(kb_dir).glob("*.md")):
        raw = path.read_text(encoding="utf-8")
        meta: dict[str, str] = {}
        body = raw
        if raw.startswith("---"):
            _, front, body = raw.split("---", 2)
            for line in front.strip().splitlines():
                if ":" in line:
                    key, value = line.split(":", 1)
                    meta[key.strip()] = value.strip()
        doc_id = meta.get("id", path.stem)
        title = meta.get("title", path.stem)
        tags = meta.get("tags", "")
        section = "overview"
        buffer: list[str] = []

        def flush() -> None:
            text = "\n".join(buffer).strip()
            if len(text) > 40:
                chunks.append(
                    Chunk(doc_id, title, section, f"{title}. Tags: {tags}. {text}")
                )

        for line in body.splitlines():
            if line.startswith("## "):
                flush()
                buffer = []
                section = line[3:].strip()
            elif line.startswith("# "):
                continue
            else:
                buffer.append(line)
        flush()
    if not chunks:
        raise RuntimeError(f"no KB chunks found in {kb_dir}")
    return chunks


class TfidfRetriever:
    mode = "tfidf"

    def __init__(self, chunks: list[Chunk], note: str = "") -> None:
        from sklearn.feature_extraction.text import TfidfVectorizer

        self.chunks = chunks
        self.note = note or "local TF-IDF cosine retrieval (no embedding API key)"
        self._vectorizer = TfidfVectorizer(stop_words="english", ngram_range=(1, 2))
        self._matrix = self._vectorizer.fit_transform([c.text for c in chunks])

    def search(self, query: str, k: int = 3) -> list[dict]:
        from sklearn.metrics.pairwise import cosine_similarity

        scores = cosine_similarity(
            self._vectorizer.transform([query]), self._matrix
        )[0]
        ranked = sorted(range(len(self.chunks)), key=lambda i: -scores[i])[:k]
        return [self.chunks[i].as_dict(scores[i]) for i in ranked if scores[i] > 0]


class GeminiEmbeddingRetriever:
    mode = "gemini-embeddings"

    def __init__(
        self,
        chunks: list[Chunk],
        api_key: str,
        model: str = "text-embedding-004",
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self.chunks = chunks
        self.note = f"Gemini embeddings ({model}) over local KB docs"
        self._api_key = api_key
        self._model = model
        self._client = httpx.Client(
            base_url="https://generativelanguage.googleapis.com",
            timeout=20.0,
            transport=transport,
        )
        self._vectors = [self._embed(c.text) for c in chunks]

    def _embed(self, text: str) -> list[float]:
        response = self._client.post(
            f"/v1beta/models/{self._model}:embedContent",
            headers={"x-goog-api-key": self._api_key},
            json={"content": {"parts": [{"text": text[:8000]}]}},
        )
        response.raise_for_status()
        return response.json()["embedding"]["values"]

    def search(self, query: str, k: int = 3) -> list[dict]:
        query_vec = self._embed(query)

        def cosine(a: list[float], b: list[float]) -> float:
            dot = sum(x * y for x, y in zip(a, b))
            norm = math.sqrt(sum(x * x for x in a)) * math.sqrt(sum(y * y for y in b))
            return dot / norm if norm else 0.0

        scored = sorted(
            ((cosine(query_vec, vec), chunk) for vec, chunk in zip(self._vectors, self.chunks)),
            key=lambda pair: -pair[0],
        )[:k]
        return [chunk.as_dict(score) for score, chunk in scored]


def build_retriever(kb_dir: Path, gemini_api_key: str = "", embed_model: str = "text-embedding-004"):
    """Gemini embeddings when a key is configured, else labelled TF-IDF."""
    chunks = load_chunks(kb_dir)
    if gemini_api_key:
        try:
            return GeminiEmbeddingRetriever(chunks, gemini_api_key, embed_model)
        except Exception as exc:  # network/quota/bad key -> honest fallback
            return TfidfRetriever(
                chunks,
                note=f"TF-IDF fallback (Gemini embeddings failed: {type(exc).__name__})",
            )
    return TfidfRetriever(chunks)
