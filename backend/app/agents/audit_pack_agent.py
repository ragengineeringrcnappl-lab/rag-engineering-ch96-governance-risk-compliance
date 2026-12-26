"""Agent 10 - Audit pack. Exports a versioned, hash-stamped evidence pack for auditors.

The pack is built from a snapshot time (`as_of`) and the highest audit-row id at that time, so the
same request reproduces the same content and the same SHA-256 (verify endpoint). Evidence rows carry
their artifact hashes. Access requires the auditor's pack.export permission, and the export is itself
recorded in the audit trail.
"""

from __future__ import annotations

import secrets
from datetime import datetime, timezone

from app.audit.store import canonical
from app.governance import repository as repo
from app.governance.core import Actor, GovError, governed, require


def _snapshot_max_audit_id(conn, as_of: datetime) -> int:
    row = conn.execute("SELECT COALESCE(MAX(id), 0) AS m FROM audit.events WHERE event_time <= %s", (as_of,)).fetchone()
    return int(row["m"])


def build_content(deps, as_of: datetime, product_id: str | None, max_audit_id: int) -> dict:
    with deps.pool.connection() as conn:
        products = [p for p in repo.list_products(conn) if not product_id or p["product_id"] == product_id]
        ids = {p["product_id"] for p in products}
        evidence = []
        for e in repo.list_evidence(conn, product_id):
            if e["collected_at"] > as_of or e["product_id"] not in ids:
                continue
            artifact = repo.get_artifact(conn, e["artifact_ref"])
            evidence.append({
                "evidence_id": e["evidence_id"], "product_id": e["product_id"], "control_id": e["control_id"],
                "evidence_type": e["evidence_type"], "artifact_ref": e["artifact_ref"],
                "artifact_sha256": artifact["sha256"], "artifact": artifact["content"], "version": e["version"],
                "collected_at": e["collected_at"], "collected_by": e["collected_by"], "result": e["result"],
                "reviewer": e["reviewer"], "reviewed_at": e["reviewed_at"], "superseded": e["superseded"],
            })
        risks = [r for r in repo.list_risks(conn) if r["product_id"] in ids and r["created_at"] <= as_of]
        exceptions = [x for x in repo.list_exceptions(conn) if x["product_id"] in ids and x["requested_at"] <= as_of]
        changes = [c for c in repo.list_changes(conn) if c["product_id"] in ids and c["created_at"] <= as_of]
        incidents = [i for i in repo.list_incidents(conn) if i["product_id"] in ids and i["opened_at"] <= as_of]
        findings = [f for f in repo.list_findings(conn, None, as_of) if f["product_id"] in ids and f["created_at"] <= as_of]
        controls = repo.list_controls(conn)
        events = deps.audit.all_events_upto(max_audit_id)
    if product_id:
        events = [e for e in events if e["product_id"] in (product_id, None)]
    return {
        "pack_format": "chapter96-evidence-pack/1",
        "as_of": as_of.astimezone(timezone.utc),
        "max_audit_id": max_audit_id,
        "scope": product_id or "all-products",
        "controls": controls,
        "products": products,
        "evidence": evidence,
        "risks": risks,
        "exceptions": exceptions,
        "changes": changes,
        "incidents": incidents,
        "findings": findings,
        "audit_events": events,
    }


def digest(content: dict) -> str:
    return repo.sha256_hex(canonical(content))


def create(deps, request_id: str, actor: Actor, product_id: str | None, as_of: datetime | None) -> dict:
    with governed(deps.audit, request_id=request_id, service="control-plane", actor=actor,
                  action="audit.pack.create", resource=f"scope:{product_id or 'all'}", product_id=product_id) as out:
        require(actor, "pack.export")
        as_of = as_of or datetime.now(timezone.utc)
        with deps.pool.connection() as conn:
            if product_id and repo.get_product(conn, product_id) is None:
                raise GovError(404, "PRODUCT_NOT_FOUND", f"product {product_id} is not registered")
            max_id = _snapshot_max_audit_id(conn, as_of)
        content = build_content(deps, as_of, product_id, max_id)
        sha = digest(content)
        pack_id = f"PACK-{secrets.token_hex(4).upper()}"
        with deps.pool.connection() as conn:
            conn.execute(
                "INSERT INTO gov.audit_packs (pack_id, as_of, max_audit_id, product_id, sha256, created_by) VALUES (%s, %s, %s, %s, %s, %s)",
                (pack_id, as_of, max_id, product_id, sha, actor.user_id),
            )
            row = conn.execute("SELECT * FROM gov.audit_packs WHERE pack_id = %s", (pack_id,)).fetchone()
        out.detail.update({"pack_id": pack_id, "sha256": sha, "events_included": len(content["audit_events"])})
        return {**_pack_out(row), "content": content}


def verify(deps, actor: Actor, pack_id: str) -> dict:
    require(actor, "audit.read")
    with deps.pool.connection() as conn:
        row = conn.execute("SELECT * FROM gov.audit_packs WHERE pack_id = %s", (pack_id,)).fetchone()
    if row is None:
        raise GovError(404, "PACK_NOT_FOUND", f"pack {pack_id} does not exist")
    content = build_content(deps, row["as_of"], row["product_id"], row["max_audit_id"])
    recomputed = digest(content)
    return {"pack_id": pack_id, "stored_sha256": row["sha256"], "recomputed_sha256": recomputed,
            "reproducible": recomputed == row["sha256"]}


def list_packs(deps, actor: Actor) -> list[dict]:
    require(actor, "audit.read")
    with deps.pool.connection() as conn:
        rows = conn.execute("SELECT * FROM gov.audit_packs ORDER BY created_at DESC").fetchall()
    return [_pack_out(r) for r in rows]


def _pack_out(row: dict) -> dict:
    return {"pack_id": row["pack_id"], "as_of": row["as_of"], "product_id": row["product_id"], "sha256": row["sha256"],
            "created_by": row["created_by"], "created_at": row["created_at"]}
