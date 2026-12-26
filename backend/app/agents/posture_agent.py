"""Agent 9 - Compliance posture. Reports gate status by product, domain and control family, plus the PRD
evaluation measures: evidence completeness, overdue remediation, exception age, change-review coverage
and material-risk completeness.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timezone

from app.governance import repository as repo
from app.governance.core import Actor, require
from app.governance.rules import risk_is_overdue


def _age_days(start: datetime, end: datetime) -> float:
    return round((end - start).total_seconds() / 86400, 2)


def posture(deps, actor: Actor, product_id: str | None = None) -> dict:
    require(actor, "report.read")
    now = datetime.now(timezone.utc)
    today = now.date()
    with deps.pool.connection() as conn:
        repo.refresh_findings(conn, now)
        products = repo.list_products(conn)
        if product_id:
            products = [p for p in products if p["product_id"] == product_id]
        controls = repo.control_map(conn)
        per_product, by_domain, by_family = [], defaultdict(lambda: {"required": 0, "passing": 0, "products": 0}), defaultdict(lambda: {"required": 0, "passing": 0})
        total_required = total_passing = 0
        for product in products:
            facts = repo.gate_facts(conn, product["product_id"], now)
            gate = facts["gate"]
            findings = [f for f in repo.list_findings(conn, product["product_id"], now) if f["status"] == "open"]
            risks = repo.list_risks(conn, product["product_id"])
            material_gaps = [r["risk_id"] for r in risks if r["material"] and (not r["owner_id"] or r["due_date"] is None or not r["treatment"])]
            passing = sum(1 for c in gate.checks if c.status in ("pass", "waived"))
            total_required += len(gate.checks)
            total_passing += passing
            for c in gate.checks:
                family = controls[c.control_id]["family"]
                by_family[family]["required"] += 1
                by_family[family]["passing"] += 1 if c.status in ("pass", "waived") else 0
            domain = by_domain[product["domain"]]
            domain["products"] += 1
            domain["required"] += len(gate.checks)
            domain["passing"] += passing
            per_product.append({
                "product_id": product["product_id"],
                "name": product["name"],
                "domain": product["domain"],
                "criticality": product["criticality"],
                "lifecycle_state": product["lifecycle_state"],
                "gate_passed": gate.passed,
                "required_controls": len(gate.checks),
                "passing_controls": passing,
                "evidence_completeness": round(passing / len(gate.checks), 3) if gate.checks else 0.0,
                "open_findings": len(findings),
                "overdue_findings": sum(1 for f in findings if f["overdue"]),
                "open_risks": sum(1 for r in risks if r["status"] in ("open", "treating")),
                "overdue_risks": sum(1 for r in risks if risk_is_overdue(r["due_date"], r["status"], today)),
                "material_risks_missing_fields": material_gaps,
                "blockers": gate.blockers,
            })
        exceptions = [e for e in repo.list_exceptions(conn) if not product_id or e["product_id"] == product_id]
        changes = [c for c in repo.list_changes(conn) if not product_id or c["product_id"] == product_id]
        findings_all = repo.list_findings(conn, product_id, now)

    ages = [_age_days(e["requested_at"], now) for e in exceptions if e["status"] in ("approved", "requested")]
    decided = [c for c in changes if c["status"] in ("approved", "rejected", "deployed")]
    reviewed_with_reviewer = [c for c in decided if c["reviewer_id"]]
    return {
        "generated_at": now.isoformat(),
        "products": per_product,
        "by_domain": {k: {**v, "pass_rate": round(v["passing"] / v["required"], 3) if v["required"] else 0.0} for k, v in by_domain.items()},
        "by_family": {k: {**v, "pass_rate": round(v["passing"] / v["required"], 3) if v["required"] else 0.0} for k, v in sorted(by_family.items())},
        "measures": {
            "evidence_completeness": round(total_passing / total_required, 3) if total_required else 0.0,
            "overdue_findings": sum(1 for f in findings_all if f["overdue"] and f["status"] == "open"),
            "open_findings": sum(1 for f in findings_all if f["status"] == "open"),
            "mean_open_exception_age_days": round(sum(ages) / len(ages), 2) if ages else 0.0,
            "change_review_coverage": round(len(reviewed_with_reviewer) / len(decided), 3) if decided else 1.0,
            "products_live": sum(1 for p in per_product if p["lifecycle_state"] == "live"),
        },
    }
