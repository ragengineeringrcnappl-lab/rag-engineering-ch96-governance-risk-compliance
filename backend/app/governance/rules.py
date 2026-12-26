"""Governance rules as pure functions. No database access, so every rule is unit-testable.

* Risk rating: inherent score = likelihood x impact (1..25), banded into low/medium/high/critical.
* Material risk: inherent rating high or critical. Material risks need an independent acceptor.
* Change reassessment map: which controls must be re-tested when a model, prompt, retriever,
  index, corpus or access policy changes.
* Lifecycle: the only legal state transitions for a RAG product.
"""

from __future__ import annotations

from datetime import date, datetime

CRITICALITY_LEVELS = ("low", "medium", "high", "critical")
CHANGE_TYPES = ("model", "prompt", "retriever", "index", "corpus", "access_policy")
TREATMENTS = ("mitigate", "accept", "transfer", "avoid")
EXCEPTION_MAX_DAYS = 90
EVIDENCE_TYPES = (
    "approval",
    "source_lineage",
    "evaluation_run",
    "access_test",
    "security_review",
    "slo_report",
    "incident_record",
    "policy_version",
)

# Change type -> control ids that must be re-assessed before the change can go live.
REASSESSMENT_MAP: dict[str, tuple[str, ...]] = {
    "model": ("CTL-EVAL-01", "CTL-CHG-01"),
    "prompt": ("CTL-EVAL-01", "CTL-CHG-01"),
    "retriever": ("CTL-DATA-02", "CTL-CHG-01"),
    "index": ("CTL-DATA-02", "CTL-CHG-01"),
    "corpus": ("CTL-DATA-01", "CTL-DATA-02", "CTL-CHG-01"),
    "access_policy": ("CTL-ACC-01", "CTL-CHG-01"),
}

LIFECYCLE_TRANSITIONS: dict[str, frozenset[str]] = {
    "draft": frozenset({"assessing", "retired"}),
    "assessing": frozenset({"evidence_pending", "retired"}),
    "evidence_pending": frozenset({"in_review", "retired"}),
    "in_review": frozenset({"approved", "evidence_pending", "retired"}),
    "approved": frozenset({"live", "in_review", "retired"}),
    "live": frozenset({"in_review", "retired"}),
    "retired": frozenset(),
}


class RuleViolation(ValueError):
    """A governance rule was broken. The message is user-facing and safe to show."""


def rating_for(score: int) -> str:
    if not 1 <= score <= 25:
        raise RuleViolation("score must be between 1 and 25")
    if score >= 15:
        return "critical"
    if score >= 10:
        return "high"
    if score >= 5:
        return "medium"
    return "low"


def inherent_score(likelihood: int, impact: int) -> int:
    for name, value in (("likelihood", likelihood), ("impact", impact)):
        if not isinstance(value, int) or not 1 <= value <= 5:
            raise RuleViolation(f"{name} must be an integer from 1 to 5")
    return likelihood * impact


def is_material(rating: str) -> bool:
    return rating in ("high", "critical")


def validate_transition(current: str, target: str) -> None:
    allowed = LIFECYCLE_TRANSITIONS.get(current)
    if allowed is None:
        raise RuleViolation(f"unknown lifecycle state '{current}'")
    if target not in allowed:
        raise RuleViolation(f"cannot move a product from '{current}' to '{target}'")


def required_controls_for(criticality: str, catalogue: list[dict]) -> list[str]:
    """Select the control ids whose `applies_to` list includes this criticality."""
    if criticality not in CRITICALITY_LEVELS:
        raise RuleViolation(f"criticality must be one of {', '.join(CRITICALITY_LEVELS)}")
    return sorted(c["control_id"] for c in catalogue if criticality in c["applies_to"])


def reassessments_for(change_type: str) -> list[str]:
    if change_type not in REASSESSMENT_MAP:
        raise RuleViolation(f"change_type must be one of {', '.join(CHANGE_TYPES)}")
    return list(REASSESSMENT_MAP[change_type])


def validate_risk_fields(*, owner_id: str | None, treatment: str | None, due_date: date | None, material: bool) -> None:
    """Every material risk must have an owner, a treatment and a review date (acceptance criterion)."""
    if not owner_id:
        raise RuleViolation("every risk needs an owner")
    if treatment not in TREATMENTS:
        raise RuleViolation(f"treatment must be one of {', '.join(TREATMENTS)}")
    if due_date is None and material:
        raise RuleViolation("a material risk needs a review date")


def risk_is_overdue(due: date, status: str, today: date) -> bool:
    return status not in ("closed", "accepted") and due < today


def exception_is_active(status: str, expires_at: datetime, now: datetime) -> bool:
    """An approved exception waives its control only until its expiry instant (exclusive)."""
    return status == "approved" and expires_at > now


def validate_exception_window(expires_in_days: int, material: bool, compensating: list[str]) -> None:
    if expires_in_days <= 0:
        raise RuleViolation("an exception must expire in the future")
    if expires_in_days > EXCEPTION_MAX_DAYS:
        raise RuleViolation(f"exceptions expire within {EXCEPTION_MAX_DAYS} days")
    if material and not compensating:
        raise RuleViolation("a material exception needs at least one compensating control")
