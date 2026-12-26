"""Production gate. Pure function: given the facts about a product, decide whether it may go live
or answer questions. The control plane uses it before a lifecycle move to `live`; the data plane
uses the same function on every governed question, so the two cannot drift apart.

A required control passes when its latest non-superseded evidence is `pass`, reviewed by someone
other than the collector, and still inside its validity window. An approved, unexpired exception
(waiver with compensating controls) is the only way to pass a control without fresh evidence.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime, timedelta

from app.governance.rules import exception_is_active


@dataclass
class ControlCheck:
    control_id: str
    status: str  # pass | waived | missing | failed | pending_review | stale
    reason: str
    evidence_id: str | None = None


@dataclass
class GateResult:
    passed: bool
    checks: list[ControlCheck] = field(default_factory=list)
    blockers: list[str] = field(default_factory=list)

    def as_dict(self) -> dict:
        return {"passed": self.passed, "checks": [asdict(c) for c in self.checks], "blockers": list(self.blockers)}


def _latest(rows: list[dict]) -> dict | None:
    current = [r for r in rows if not r.get("superseded")]
    if not current:
        return None
    return max(current, key=lambda r: (r["collected_at"], r["evidence_id"]))


def _active_waiver(waivers: list[dict], control_id: str, now: datetime) -> dict | None:
    for waiver in waivers:
        if waiver["control_id"] == control_id and exception_is_active(waiver["status"], waiver["expires_at"], now):
            return waiver
    return None


def check_control(
    control: dict,
    evidence: list[dict],
    waivers: list[dict],
    now: datetime,
) -> ControlCheck:
    control_id = control["control_id"]
    rows = [e for e in evidence if e["control_id"] == control_id]
    latest = _latest(rows)

    if latest is None:
        status, reason, evidence_id = "missing", "no evidence has been submitted", None
    elif latest["result"] == "fail":
        status, reason, evidence_id = "failed", "latest evidence failed its control test", latest["evidence_id"]
    elif latest["result"] == "pending" or not latest.get("reviewer"):
        status, reason, evidence_id = "pending_review", "evidence is waiting for a control-owner review", latest["evidence_id"]
    elif latest["reviewer"] == latest["collected_by"]:
        status, reason, evidence_id = "pending_review", "evidence was reviewed by its own collector", latest["evidence_id"]
    elif now - latest["collected_at"] > timedelta(days=control["validity_days"]):
        status, reason, evidence_id = "stale", "evidence is older than the control validity window", latest["evidence_id"]
    else:
        status, reason, evidence_id = "pass", "fresh, reviewed, passing evidence", latest["evidence_id"]

    if status != "pass":
        waiver = _active_waiver(waivers, control_id, now)
        if waiver is not None:
            return ControlCheck(control_id, "waived", f"approved exception {waiver['exception_id']} until {waiver['expires_at'].date().isoformat()}", evidence_id)
    return ControlCheck(control_id, status, reason, evidence_id)


def evaluate_gate(
    *,
    product: dict,
    required_controls: list[dict],
    evidence: list[dict],
    waivers: list[dict],
    open_critical_findings: int,
    pending_changes: int,
    now: datetime,
) -> GateResult:
    checks = [check_control(c, evidence, waivers, now) for c in required_controls]
    blockers: list[str] = []
    if not product.get("owner"):
        blockers.append("product has no accountable owner")
    if not product.get("criticality"):
        blockers.append("criticality has not been classified")
    for check in checks:
        if check.status not in ("pass", "waived"):
            blockers.append(f"{check.control_id}: {check.reason}")
    if open_critical_findings:
        blockers.append(f"{open_critical_findings} critical finding(s) are open")
    if pending_changes:
        blockers.append(f"{pending_changes} change(s) await reassessment")
    return GateResult(passed=not blockers, checks=checks, blockers=blockers)
