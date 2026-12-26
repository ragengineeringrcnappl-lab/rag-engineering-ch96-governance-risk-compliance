"""Data-plane Agent 7 - Audit. Writes one hash-chained row for every question, allowed or denied. The row holds
the product, the decision, the reason code, the gate summary and a SHA-256 of the question. It never holds
the question text, passages or answer, so the trail cannot leak restricted content.
"""

from __future__ import annotations


def run(state: dict, deps) -> dict:
    gate = state.get("gate") or {}
    record = deps.audit.record(
        request_id=state["request_id"],
        service="data-plane",
        action="question.answer" if state.get("allowed") else "question.refuse",
        resource=f"product:{state.get('product_id')}",
        decision="allow" if state.get("allowed") else "deny",
        actor_id=(state.get("claims") or {}).get("sub"),
        actor_roles=(state.get("claims") or {}).get("roles", []),
        reason_code=state.get("reason_code"),
        product_id=state.get("product_id"),
        question=state.get("question"),
        detail={
            "gate_passed": gate.get("passed"),
            "blockers": gate.get("blockers", []),
            "citations": [c["source_id"] for c in state.get("citations", [])],
            "model_id": state.get("model_id"),
            "product_criticality": (state.get("product") or {}).get("criticality"),
        },
    )
    return {"audited": True, "audit_id": record["id"]}
