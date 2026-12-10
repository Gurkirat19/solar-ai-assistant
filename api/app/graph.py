"""LangGraph inspection agent.

Graph shape (conditional edge out of the confidence gate)::

    detect -> assess_severity -> retrieve_kb -> draft_report
           -> confidence_gate --+--> auto_close      (clean, high confidence)
                                +--> auto_approve    (defect, high confidence,
                                |                     low/medium severity)
                                +--> enqueue_review  (everything else)
           -> END

Gate policy (thresholds configurable via env, defaults in config.py):
human review when ANY of — detector is the stub heuristic; confidence
below the review threshold; top-1/top-2 margin below the minimum;
severity high/critical; no KB chunk retrieved. Auto routes additionally
require confidence >= auto threshold. The band between the two thresholds
therefore always lands in review: the agent only acts alone when it is
clearly confident, and a human decides everything borderline.

Checkpointing: SQLite via ``langgraph-checkpoint-sqlite`` (thread id =
inspection id), so a run's full state history survives restarts and can be
inspected with ``graph.get_state_history``. Tests inject ``MemorySaver``.
"""

from __future__ import annotations

import sqlite3
import time
from datetime import datetime, timezone
from pathlib import Path

from langgraph.graph import END, START, StateGraph

from .config import Settings
from .severity import assess_severity
from .state import InspectionState


def _trace(step: str, detail: str, started: float) -> list[dict]:
    return [
        {
            "step": step,
            "detail": detail,
            "duration_ms": round((time.perf_counter() - started) * 1000, 2),
            "at": datetime.now(timezone.utc).isoformat(),
        }
    ]


def make_sqlite_checkpointer(db_path: Path):
    from langgraph.checkpoint.sqlite import SqliteSaver

    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path), check_same_thread=False)
    saver = SqliteSaver(conn)
    saver.setup()
    return saver


def build_graph(detector, retriever, drafter, settings: Settings, checkpointer=None):
    def detect(state: InspectionState) -> dict:
        started = time.perf_counter()
        result = detector.predict(state["image_path"])
        return {
            "label": result["label"],
            "confidence": float(result["confidence"]),
            "class_probs": result["class_probs"],
            "saliency_png_base64": result.get("saliency_png_base64"),
            "detector_mode": result["detector_mode"],
            "detector_model": result.get("model", ""),
            "detector_disclaimer": result.get("disclaimer", ""),
            "detector_latency_ms": float(result.get("latency_ms", 0.0)),
            "trace": _trace(
                "detect",
                f"{result['label']} at {float(result['confidence']):.2f} "
                f"via {result['detector_mode']}",
                started,
            ),
        }

    def assess(state: InspectionState) -> dict:
        started = time.perf_counter()
        severity = assess_severity(
            state["label"],
            state["confidence"],
            state.get("part_criticality", "standard"),
            review_confidence=settings.review_confidence,
        )
        return {
            "severity": severity,
            "trace": _trace("assess_severity", severity["severity"], started),
        }

    def retrieve(state: InspectionState) -> dict:
        started = time.perf_counter()
        query = (
            f"{state['label']} defect severity {state['severity']['severity']} "
            f"{state.get('part_criticality', '')} maintenance handling repair "
            f"{state.get('operator_note', '')}"
        ).strip()
        retrieved = retriever.search(query, k=3)
        return {
            "retrieval_query": query,
            "retrieved": retrieved,
            "retrieval_mode": retriever.mode,
            "citations": sorted({item["doc_id"] for item in retrieved}),
            "trace": _trace(
                "retrieve_kb",
                f"{len(retrieved)} chunks via {retriever.mode}: "
                + ", ".join(item["doc_id"] for item in retrieved),
                started,
            ),
        }

    def draft(state: InspectionState) -> dict:
        started = time.perf_counter()
        result = drafter.draft(
            {
                "inspection_id": state["inspection_id"],
                "part_id": state.get("part_id", ""),
                "line_id": state.get("line_id", ""),
                "part_criticality": state.get("part_criticality", "standard"),
                "operator_note": state.get("operator_note", ""),
                "label": state["label"],
                "confidence": state["confidence"],
                "detector_mode": state["detector_mode"],
                "severity": state["severity"],
                "retrieved": state["retrieved"],
            }
        )
        return {
            "report_markdown": result["report_markdown"],
            "drafter_mode": result["drafter_mode"],
            "trace": _trace("draft_report", f"drafter: {result['drafter_mode']}", started),
        }

    def gate(state: InspectionState) -> dict:
        started = time.perf_counter()
        probs = sorted(state["class_probs"].values(), reverse=True)
        margin = probs[0] - probs[1] if len(probs) > 1 else probs[0]
        reasons: list[str] = []
        if state["detector_mode"] == "stub-heuristic":
            reasons.append("stub detector (no trained model) — human must confirm")
        if state["confidence"] < settings.review_confidence:
            reasons.append(
                f"confidence {state['confidence']:.2f} below review threshold "
                f"{settings.review_confidence:.2f}"
            )
        if margin < settings.min_margin:
            reasons.append(
                f"top-1/top-2 margin {margin:.2f} below {settings.min_margin:.2f} "
                "(ambiguous class)"
            )
        if state["severity"]["severity"] in ("high", "critical"):
            reasons.append(f"severity {state['severity']['severity']} requires human review")
        if not state["retrieved"]:
            reasons.append("no maintenance-KB chunk matched")

        if reasons:
            route = "human_review"
        elif state["confidence"] < settings.auto_confidence:
            route = "human_review"
            reasons.append(
                f"confidence {state['confidence']:.2f} in borderline band "
                f"[{settings.review_confidence:.2f}, {settings.auto_confidence:.2f})"
            )
        elif state["label"] in ("clean", "normal"):
            route = "auto_closed"
            reasons.append("clean panel at high confidence — no action needed")
        else:
            route = "auto_approved"
            reasons.append(
                f"{state['severity']['severity']} severity defect at high "
                "confidence — work order auto-approved"
            )
        return {
            "route": route,
            "gate_reasons": reasons,
            "trace": _trace("confidence_gate", f"{route}: {'; '.join(reasons)}", started),
        }

    def _terminal(route: str, detail: str):
        def node(state: InspectionState) -> dict:
            started = time.perf_counter()
            return {
                "status": route,
                "trace": _trace(route, detail, started),
            }

        return node

    graph = StateGraph(InspectionState)
    graph.add_node("detect", detect)
    graph.add_node("assess_severity", assess)
    graph.add_node("retrieve_kb", retrieve)
    graph.add_node("draft_report", draft)
    graph.add_node("confidence_gate", gate)
    graph.add_node("auto_close", _terminal("auto_closed", "panel stays in service, no work order"))
    graph.add_node("auto_approve", _terminal("auto_approved", "work order issued without review"))
    graph.add_node("enqueue_review", _terminal("pending_review", "queued for human review"))

    graph.add_edge(START, "detect")
    graph.add_edge("detect", "assess_severity")
    graph.add_edge("assess_severity", "retrieve_kb")
    graph.add_edge("retrieve_kb", "draft_report")
    graph.add_edge("draft_report", "confidence_gate")
    graph.add_conditional_edges(
        "confidence_gate",
        lambda state: state["route"],
        {
            "auto_closed": "auto_close",
            "auto_approved": "auto_approve",
            "human_review": "enqueue_review",
        },
    )
    graph.add_edge("auto_close", END)
    graph.add_edge("auto_approve", END)
    graph.add_edge("enqueue_review", END)
    return graph.compile(checkpointer=checkpointer)
