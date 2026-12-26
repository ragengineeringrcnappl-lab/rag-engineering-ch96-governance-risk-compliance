"""Agent 3 - Evidence. Attaches immutable evidence to controls, checks the evidence type against the
control catalogue, records control-owner review (pass or fail) and resolves artifact references.

Evidence is content-addressed: artifact://sha256/<hex> points at a row that cannot be changed, and
resolving it re-computes the hash so tampering is detected.
"""

from __future__ import annotations

from app.audit.store import canonical
from app.governance import repository as repo
from app.governance.core import Actor, GovError, governed, require
from app.governance.sod import can_review_evidence


def submit(deps, request_id: str, actor: Actor, data: dict) -> dict:
    product_id, control_id = data["product_id"], data["control_id"]
    with governed(deps.audit, request_id=request_id, service="control-plane", actor=actor,
                  action="evidence.submit", resource=f"control:{control_id}", product_id=product_id) as out:
        require(actor, "evidence.submit")
        with deps.pool.connection() as conn:
            product = repo.get_product(conn, product_id)
            if product is None:
                raise GovError(404, "PRODUCT_NOT_FOUND", f"product {product_id} is not registered")
            if actor.user_id != product["owner"] and "data_steward" not in actor.roles:
                raise GovError(403, "NOT_PRODUCT_TEAM", "only the product owner or a data steward submits evidence")
            if control_id not in product["required_controls"]:
                raise GovError(422, "CONTROL_NOT_REQUIRED", f"{control_id} is not required for {product['criticality']} products")
            spec = repo.control_map(conn)[control_id]
            if data["evidence_type"] != spec["evidence_type"]:
                raise GovError(422, "EVIDENCE_TYPE_MISMATCH", f"{control_id} requires evidence_type '{spec['evidence_type']}'")
            row = repo.insert_evidence(conn, data, collected_by=actor.user_id)
            out.detail.update({"evidence_id": row["evidence_id"], "artifact_ref": row["artifact_ref"], "version": data["version"]})
            return _out(row)


def review(deps, request_id: str, actor: Actor, evidence_id: str, result: str, note: str) -> dict:
    with governed(deps.audit, request_id=request_id, service="control-plane", actor=actor,
                  action=f"evidence.review.{result}", resource=f"evidence:{evidence_id}") as out:
        require(actor, "evidence.review")
        with deps.pool.connection() as conn:
            row = repo.get_evidence(conn, evidence_id)
            if row is None:
                raise GovError(404, "EVIDENCE_NOT_FOUND", f"evidence {evidence_id} does not exist")
            out.detail["product_id"] = row["product_id"]
            verdict = can_review_evidence(reviewer_id=actor.user_id, reviewer_roles=set(actor.roles), collector_id=row["collected_by"])
            if not verdict.allowed:
                raise GovError(403, verdict.reason_code, verdict.message)
            if row["result"] != "pending":
                raise GovError(409, "ALREADY_REVIEWED", "this evidence already has a review decision")
            updated = repo.review_evidence(conn, evidence_id, actor.user_id, result, note)
            if result == "fail":
                product = repo.get_product(conn, row["product_id"])
                severity = "high" if product["criticality"] in ("high", "critical") else "medium"
                repo.open_finding(conn, product_id=row["product_id"], source_type="evidence_failed",
                                  source_ref=evidence_id, title=f"{row['control_id']} evidence failed review",
                                  severity=severity, owner_id=product["owner"])
            out.detail.update({"result": result, "control_id": row["control_id"]})
            return _out(updated)


def resolve(deps, actor: Actor, evidence_id: str) -> dict:
    """Return the evidence plus its artifact, and whether the stored content still matches its hash."""
    require(actor, "control.read")
    with deps.pool.connection() as conn:
        row = repo.get_evidence(conn, evidence_id)
        if row is None:
            raise GovError(404, "EVIDENCE_NOT_FOUND", f"evidence {evidence_id} does not exist")
        artifact = repo.get_artifact(conn, row["artifact_ref"])
    recomputed = repo.sha256_hex(canonical(artifact["content"]))
    return {
        **_out(row),
        "artifact": artifact["content"],
        "stored_sha256": artifact["sha256"],
        "recomputed_sha256": recomputed,
        "integrity_ok": recomputed == artifact["sha256"] and artifact["artifact_ref"] == f"artifact://sha256/{recomputed}",
    }


def list_for(deps, actor: Actor, product_id: str | None) -> list[dict]:
    require(actor, "control.read")
    with deps.pool.connection() as conn:
        return [_out(r) for r in repo.list_evidence(conn, product_id)]


def _out(row: dict) -> dict:
    return {
        "evidence_id": row["evidence_id"],
        "product_id": row["product_id"],
        "control_id": row["control_id"],
        "evidence_type": row["evidence_type"],
        "artifact_ref": row["artifact_ref"],
        "version": row["version"],
        "collected_at": row["collected_at"],
        "collected_by": row["collected_by"],
        "result": row["result"],
        "reviewer": row["reviewer"],
        "reviewed_at": row["reviewed_at"],
        "review_note": row["review_note"],
        "superseded": row["superseded"],
    }
