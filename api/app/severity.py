"""Deterministic severity policy for solar-panel defects.

Severity is a *policy* decision, not a model output, so it is an explicit,
auditable rule table instead of an LLM judgement. The eval set
(data/eval/cases.jsonl) tests this table against the written policy.

Base severity by defect label (aliases cover label names the sibling ml/
model may emit):
    clean/normal -> none
    dust/soiling/stain -> low        (generation loss, usually cleanable)
    scratch/discoloration -> medium  (surface damage, inspect + monitor)
    crack/hotspot -> high            (safety / failure risk)

Modifiers (each recorded in ``reasons``):
    1. Panel on a critical string (hospital/backup/critical load):
       bump one level (none stays none).
    2. Low detector confidence (< review threshold) on a defect: bump one
       level — the true defect may be worse than the predicted one.
"""

from __future__ import annotations

LEVELS = ["none", "low", "medium", "high", "critical"]
BASE = {
    "clean": "none",
    "normal": "none",
    "dust": "low",
    "soiling": "low",
    "stain": "low",
    "scratch": "medium",
    "discoloration": "medium",
    "crack": "high",
    "hotspot": "high",
    "hot_spot": "high",
}


def _bump(level: str) -> str:
    return LEVELS[min(LEVELS.index(level) + 1, len(LEVELS) - 1)]


def assess_severity(
    label: str,
    confidence: float,
    part_criticality: str = "standard",
    review_confidence: float = 0.70,
) -> dict:
    label = label.lower()
    if label not in BASE:
        raise ValueError(f"unknown defect label {label!r}; expected {sorted(BASE)}")
    level = BASE[label]
    reasons = [f"base severity for '{label}' is {level}"]
    if part_criticality == "critical_string" and level != "none":
        level = _bump(level)
        reasons.append(f"panel feeds a critical string: raised to {level}")
    if BASE[label] != "none" and confidence < review_confidence:
        level = _bump(level)
        reasons.append(
            f"detector confidence {confidence:.2f} below {review_confidence:.2f}: "
            f"precautionary raise to {level}"
        )
    action = {
        "none": "no action — panel stays in service, next scheduled inspection",
        "low": "schedule cleaning, then re-inspect and compare generation",
        "medium": "inspect panel and connectors on site, raise maintenance work order",
        "high": "isolate string if hotspot/crack confirmed, urgent technician visit",
        "critical": "isolate string immediately, escalate to O&M engineer, fire-risk check",
    }[level]
    return {"severity": level, "reasons": reasons, "recommended_action": action}
