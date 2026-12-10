"""LangGraph state for one inspection run.

Image bytes deliberately stay OUT of state (they would bloat every
checkpoint); state carries the uploaded file's path + SHA-256 instead.
``trace`` uses an additive reducer so each node appends its own step
record — the API returns it verbatim as the agent step trace.
"""

from __future__ import annotations

import operator
from typing import Annotated, TypedDict


class InspectionState(TypedDict, total=False):
    # inputs
    inspection_id: str
    image_path: str
    image_sha256: str
    filename: str
    line_id: str
    part_id: str
    part_criticality: str  # standard | critical_string
    operator_note: str
    # detect
    label: str
    confidence: float
    class_probs: dict
    saliency_png_base64: str | None
    detector_mode: str
    detector_model: str
    detector_disclaimer: str
    detector_latency_ms: float
    # severity
    severity: dict
    # retrieval
    retrieval_query: str
    retrieved: list
    retrieval_mode: str
    # drafting
    report_markdown: str
    drafter_mode: str
    citations: list
    # gate
    route: str  # auto_closed | auto_approved | human_review
    gate_reasons: list
    status: str  # mirrors route until a reviewer acts
    # bookkeeping
    trace: Annotated[list, operator.add]
