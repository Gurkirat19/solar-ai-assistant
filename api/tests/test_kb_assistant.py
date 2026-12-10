import httpx

from app.assistant import Assistant
from app.drafting import GeminiDrafter, TemplateDrafter
from app.kb import GeminiEmbeddingRetriever, load_chunks


def test_tfidf_retrieves_relevant_docs(retriever):
    hits = retriever.search("hotspot overheating bypass diode fire risk", k=3)
    assert hits and hits[0]["doc_id"] == "KB-HOTSPOT-002"
    hits = retriever.search("dust soiling cleaning generation loss", k=3)
    assert "KB-CLEANING-001" in [h["doc_id"] for h in hits]
    assert retriever.mode == "tfidf"


def test_assistant_extractive_answer_cites(retriever):
    assistant = Assistant(retriever)
    result = assistant.answer("How should I clean dusty panels safely?")
    assert result["assistant_mode"] == "extractive-rag"
    assert "KB-CLEANING-001" in result["citations"]
    assert "[KB-CLEANING-001]" in result["answer_markdown"]


def test_assistant_refuses_out_of_kb_question(retriever):
    assistant = Assistant(retriever)
    result = assistant.answer("What is the capital of France and best pizza recipe?")
    assert result["citations"] == []
    assert "won't guess" in result["answer_markdown"]


def _ctx(retrieved):
    return {
        "inspection_id": "insp-test", "part_id": "P-1", "line_id": "array-1",
        "part_criticality": "standard", "operator_note": "",
        "label": "hotspot", "confidence": 0.95, "detector_mode": "fake-test",
        "severity": {"severity": "high", "reasons": ["base severity"],
                     "recommended_action": "isolate string"},
        "retrieved": retrieved,
    }


def test_template_drafter_cites(retriever):
    retrieved = retriever.search("hotspot repair", k=3)
    result = TemplateDrafter().draft(_ctx(retrieved))
    assert result["drafter_mode"] == "template"
    assert any(f"[{r['doc_id']}]" in result["report_markdown"] for r in retrieved)


def test_gemini_drafter_mocked_and_citation_validated(retriever):
    retrieved = retriever.search("hotspot repair", k=3)

    def handler(request):
        return httpx.Response(200, json={"candidates": [{"content": {"parts": [
            {"text": "Isolate the string and replace the panel [KB-HOTSPOT-002]."}
        ]}}]})

    drafter = GeminiDrafter("test-key", transport=httpx.MockTransport(handler))
    result = drafter.draft(_ctx(retrieved))
    assert result["drafter_mode"] == "gemini"
    assert "[KB-HOTSPOT-002]" in result["report_markdown"]


def test_gemini_uncited_output_falls_back_to_template(retriever):
    retrieved = retriever.search("hotspot repair", k=3)

    def handler(request):
        return httpx.Response(200, json={"candidates": [{"content": {"parts": [
            {"text": "Just hose it down, trust me."}
        ]}}]})

    drafter = GeminiDrafter("test-key", transport=httpx.MockTransport(handler))
    result = drafter.draft(_ctx(retrieved))
    assert result["drafter_mode"] == "template-fallback-uncited-gemini-output"


def test_gemini_embeddings_mocked(settings):
    chunks = load_chunks(settings.kb_dir)[:4]

    def handler(request):
        # Deterministic pseudo-embedding from text length buckets.
        import json as _json
        text = _json.loads(request.content)["content"]["parts"][0]["text"].lower()
        vec = [float(text.count(w)) for w in ("hotspot", "dust", "crack", "inverter")]
        return httpx.Response(200, json={"embedding": {"values": vec}})

    retriever = GeminiEmbeddingRetriever(
        chunks, "test-key", transport=httpx.MockTransport(handler)
    )
    assert retriever.mode == "gemini-embeddings"
    hits = retriever.search("hotspot hotspot", k=2)
    assert hits and "score" in hits[0]
