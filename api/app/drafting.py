"""Work-order / inspection-report drafting with citations.

Two drafters behind one interface:

* ``GeminiDrafter`` — when ``GEMINI_API_KEY`` is set. The prompt contains
  ONLY the detector verdict, severity policy output and retrieved KB
  chunks, and requires ``[KB-...]`` citations. Output is validated: if it
  cites nothing from the retrieved set, it is rejected and the template
  drafter is used instead (recorded in the trace).
* ``TemplateDrafter`` — deterministic, keyless default. Same structure,
  same citations, no invented facts.
"""

from __future__ import annotations

import httpx


def _citations_block(retrieved: list[dict]) -> str:
    seen: dict[str, dict] = {}
    for item in retrieved:
        seen.setdefault(item["doc_id"], item)
    return "\n".join(
        f"- {item['citation']} {item['title']} (section: {item['section']})"
        for item in seen.values()
    )


class TemplateDrafter:
    mode = "template"

    def draft(self, ctx: dict) -> dict:
        retrieved = ctx["retrieved"]
        primary = retrieved[0]["citation"] if retrieved else "[no KB match]"
        severity = ctx["severity"]
        lines = [
            f"# Inspection report — {ctx['inspection_id']}",
            "",
            f"**Panel:** {ctx['part_id']} · **Site/array:** {ctx['line_id']} · "
            f"**Criticality:** {ctx['part_criticality']}",
            f"**Verdict:** {ctx['label']} "
            f"(confidence {ctx['confidence']:.2f}, detector: {ctx['detector_mode']})",
            f"**Severity:** {severity['severity']} — {severity['recommended_action']}",
            "",
            "## Assessment",
            f"The detector classified this surface as **{ctx['label']}**. "
            + " ".join(severity["reasons"]).capitalize()
            + f". Handling guidance is taken from the maintenance knowledge base {primary}.",
        ]
        if ctx.get("operator_note"):
            lines += ["", f"Operator note: {ctx['operator_note']}"]
        lines += [
            "",
            "## Recommended actions",
            f"1. {severity['recommended_action'].capitalize()} {primary}.",
            "2. Record disposition (rework / scrap / approved release) in the "
            "review queue before the panel returns to service [KB-SAFETY-005].",
            "3. If this defect repeats, check the causes "
            f"listed in {primary} and log the trend for preventive maintenance "
            "[KB-GENERATION-006].",
            "",
            "## Sources",
            _citations_block(retrieved) or "- No KB chunk matched; human review required.",
        ]
        return {"report_markdown": "\n".join(lines), "drafter_mode": self.mode}


class GeminiDrafter:
    mode = "gemini"

    def __init__(
        self,
        api_key: str,
        model: str = "gemini-2.0-flash",
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self._api_key = api_key
        self._model = model
        self._client = httpx.Client(
            base_url="https://generativelanguage.googleapis.com",
            timeout=30.0,
            transport=transport,
        )
        self._fallback = TemplateDrafter()

    def draft(self, ctx: dict) -> dict:
        kb_text = "\n\n".join(
            f"{item['citation']} {item['title']} — {item['section']}\n{item['text']}"
            for item in ctx["retrieved"]
        )
        prompt = (
            "You are drafting a solar panel inspection work order. Use ONLY the "
            "facts and knowledge-base excerpts below; do not invent part "
            "numbers, measurements or procedures. Cite KB sources inline as "
            "[KB-...] for every handling recommendation. Keep it under 220 "
            "words, Markdown, with sections: Assessment, Recommended actions, "
            "Sources.\n\n"
            f"Inspection: {ctx['inspection_id']}, part {ctx['part_id']}, "
            f"line {ctx['line_id']}, criticality {ctx['part_criticality']}.\n"
            f"Detector verdict: {ctx['label']} at confidence "
            f"{ctx['confidence']:.2f} ({ctx['detector_mode']}).\n"
            f"Severity policy: {ctx['severity']['severity']} — "
            f"{ctx['severity']['recommended_action']}. "
            f"Reasons: {'; '.join(ctx['severity']['reasons'])}.\n"
            f"Operator note: {ctx.get('operator_note') or 'none'}.\n\n"
            f"Knowledge base:\n{kb_text}"
        )
        try:
            response = self._client.post(
                f"/v1beta/models/{self._model}:generateContent",
                headers={"x-goog-api-key": self._api_key},
                json={"contents": [{"parts": [{"text": prompt}]}]},
            )
            response.raise_for_status()
            text = response.json()["candidates"][0]["content"]["parts"][0]["text"]
        except Exception:
            result = self._fallback.draft(ctx)
            result["drafter_mode"] = "template-fallback-after-gemini-error"
            return result
        valid_ids = {item["doc_id"] for item in ctx["retrieved"]}
        if not any(f"[{doc_id}]" in text for doc_id in valid_ids):
            result = self._fallback.draft(ctx)
            result["drafter_mode"] = "template-fallback-uncited-gemini-output"
            return result
        return {"report_markdown": text.strip(), "drafter_mode": self.mode}


def build_drafter(gemini_api_key: str = "", model: str = "gemini-2.0-flash"):
    if gemini_api_key:
        return GeminiDrafter(gemini_api_key, model)
    return TemplateDrafter()
