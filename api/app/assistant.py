"""Solar assistant chat: RAG Q&A over the maintenance KB.

Keyless mode composes an extractive answer from the top retrieved chunks
with citations — it cannot hallucinate procedures because every sentence
comes from the KB. With GEMINI_API_KEY, Gemini writes the answer from the
same chunks and the output is rejected (extractive fallback) if it cites
nothing retrieved. Weak retrieval returns an honest "not in the KB"
answer instead of guessing, especially for safety questions.
"""

from __future__ import annotations

import httpx

MIN_TFIDF_SCORE = 0.05


class Assistant:
    def __init__(self, retriever, gemini_api_key: str = "", model: str = "gemini-2.0-flash",
                 transport: httpx.BaseTransport | None = None) -> None:
        self.retriever = retriever
        self._api_key = gemini_api_key
        self._model = model
        self._client = (
            httpx.Client(
                base_url="https://generativelanguage.googleapis.com",
                timeout=30.0,
                transport=transport,
            )
            if gemini_api_key
            else None
        )

    @property
    def mode(self) -> str:
        return "gemini-rag" if self._client else "extractive-rag"

    def answer(self, message: str) -> dict:
        retrieved = self.retriever.search(message, k=3)
        strong = [
            item for item in retrieved
            if self.retriever.mode != "tfidf" or item["score"] >= MIN_TFIDF_SCORE
        ]
        if not strong:
            return {
                "answer_markdown": (
                    "I don't have a reliable answer for that in the maintenance "
                    "knowledge base, so I won't guess — especially on electrical "
                    "safety. Try asking about cleaning/soiling, hotspots, cracks, "
                    "inverter faults, generation loss, connectors, or safety "
                    "procedures, or escalate to a qualified solar technician."
                ),
                "citations": [],
                "retrieved": retrieved,
                "assistant_mode": self.mode,
                "retrieval_mode": self.retriever.mode,
            }
        if self._client:
            generated = self._gemini_answer(message, strong)
            if generated:
                return {
                    "answer_markdown": generated,
                    "citations": sorted({i["doc_id"] for i in strong}),
                    "retrieved": strong,
                    "assistant_mode": self.mode,
                    "retrieval_mode": self.retriever.mode,
                }
        return {
            "answer_markdown": self._extractive_answer(strong),
            "citations": sorted({i["doc_id"] for i in strong}),
            "retrieved": strong,
            "assistant_mode": "extractive-rag",
            "retrieval_mode": self.retriever.mode,
        }

    @staticmethod
    def _extractive_answer(retrieved: list[dict]) -> str:
        lines = ["Based on the maintenance knowledge base:", ""]
        for item in retrieved:
            # Strip the "Title. Tags: ..." prefix added for retrieval.
            text = item["text"]
            text = text.split(". ", 2)[-1] if text.count(". ") >= 2 else text
            lines.append(f"**{item['title']} — {item['section']}** {item['citation']}")
            lines.append(text.strip())
            lines.append("")
        lines.append(
            "_Extractive answer: quoted from the KB above. For live faults or "
            "anything involving DC wiring, use a qualified technician [KB-SAFETY-005]._"
        )
        return "\n".join(lines)

    def _gemini_answer(self, message: str, retrieved: list[dict]) -> str | None:
        kb_text = "\n\n".join(
            f"{i['citation']} {i['title']} — {i['section']}\n{i['text']}" for i in retrieved
        )
        prompt = (
            "You are a solar O&M assistant. Answer ONLY from the knowledge-base "
            "excerpts below, citing sources inline as [KB-...]. If the excerpts "
            "do not answer the question, say so. Never give instructions that "
            "contradict electrical-safety practice. Markdown, under 200 words.\n\n"
            f"Question: {message}\n\nKnowledge base:\n{kb_text}"
        )
        try:
            response = self._client.post(
                f"/v1beta/models/{self._model}:generateContent",
                headers={"x-goog-api-key": self._api_key},
                json={"contents": [{"parts": [{"text": prompt}]}]},
            )
            response.raise_for_status()
            text = response.json()["candidates"][0]["content"]["parts"][0]["text"].strip()
        except Exception:
            return None
        valid = {i["doc_id"] for i in retrieved}
        return text if any(f"[{doc}]" in text for doc in valid) else None
