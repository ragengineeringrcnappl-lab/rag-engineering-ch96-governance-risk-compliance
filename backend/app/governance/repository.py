"""Database access for the governance records. Agents call these functions; rules stay in rules.py,
gate.py and sod.py. Connections come from a psycopg pool whose rows are dicts (dict_row factory).
"""

from __future__ import annotations

import hashlib
import json
import secrets
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from psycopg.types.json import Jsonb

from app.audit.store import canonical
from app.governance.gate import evaluate_gate

FINDING_DUE_DAYS = {"critical": 7, "high": 14, "medium": 30, "low": 60}


def new_id(prefix: str) -> str:
    return f"{prefix}-{secrets.token_hex(4).upper()}"


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def artifact_ref_for(content: dict) -> tuple[str, str]:
    digest = sha256_hex(canonical(content))
    return f"artifact://sha256/{digest}", digest


# ----- seeding ------------------------------------------------------------
def seed_catalogue(conn, path: str) -> int:
    controls = json.loads(Path(path).read_text(encoding="utf-8"))["controls"]
    for c in controls:
        conn.execute(
            """INSERT INTO gov.controls (control_id, family, title, objective, owner_role, applies_to, test_procedure,
                   frequency, evidence_type, validity_days, escalation_route)
               VALUES (%(control_id)s, %(family)s, %(title)s, %(objective)s, %(owner_role)s, %(applies_to)s,
                   %(test_procedure)s, %(frequency)s, %(evidence_type)s, %(validity_days)s, %(escalation_route)s)
               ON CONFLICT (control_id) DO NOTHING""",
            c,
        )
    return len(controls)


def seed_fixtures(conn, products_path: str, evidence_path: str, corpus_sources: list[dict]) -> bool:
    """Load the synthetic products, risks and evidence once. Returns False when already seeded."""
    existing = conn.execute("SELECT count(*) AS n FROM gov.products").fetchone()["n"]
    if existing:
        return False
    from app.governance.rules import required_controls_for  # local import keeps module import cheap

    catalogue = conn.execute("SELECT control_id, applies_to FROM gov.controls").fetchall()
    products = json.loads(Path(products_path).read_text(encoding="utf-8"))["products"]
    for p in products:
        conn.execute(
            """INSERT INTO gov.products (product_id, name, domain, purpose, owner_id, user_cohort, criticality,
                   lifecycle_state, approved_sources, model_versions)
               VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)""",
            (p["product_id"], p["name"], p["domain"], p["purpose"], p["owner_id"], p["user_cohort"],
             p["criticality"], p["lifecycle_state"], p["approved_sources"], Jsonb(p["model_versions"])),
        )
        for control_id in required_controls_for(p["criticality"], catalogue):
            conn.execute("INSERT INTO gov.product_controls (product_id, control_id) VALUES (%s, %s)", (p["product_id"], control_id))
        for r in p.get("risks", []):
            insert_risk(conn, {**r, "product_id": p["product_id"]}, material_override=None)

    evidence = json.loads(Path(evidence_path).read_text(encoding="utf-8"))["evidence"]
    now = utcnow()
    for e in evidence:
        ref, digest = artifact_ref_for(e["artifact"])
        conn.execute(
            "INSERT INTO gov.artifacts (artifact_ref, sha256, content) VALUES (%s, %s, %s) ON CONFLICT DO NOTHING",
            (ref, digest, Jsonb(e["artifact"])),
        )
        reviewed = e["result"] != "pending"
        conn.execute(
            """INSERT INTO gov.evidence (evidence_id, product_id, control_id, evidence_type, artifact_ref, version,
                   collected_at, collected_by, result, reviewer, reviewed_at, review_note)
               VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)""",
            (e["evidence_id"], e["product_id"], e["control_id"], e["evidence_type"], ref, e["version"],
             now - timedelta(days=e["days_ago"]), e["collected_by"], e["result"],
             e.get("reviewer") if reviewed else None,
             (now - timedelta(days=e["days_ago"] - 1)) if reviewed else None,
             e.get("review_note") if reviewed else None),
        )
    for source in corpus_sources:
        conn.execute(
            """INSERT INTO data.sources (source_id, title, owner, classification, lawful_basis, retention_days, content_sha256)
               VALUES (%s, %s, %s, %s, %s, %s, %s) ON CONFLICT (source_id) DO NOTHING""",
            (source["source_id"], source["title"], source["owner"], source["classification"], source["lawful_basis"],
             source["retention_days"], sha256_hex(source["text"].encode("utf-8"))),
        )
    return True


# ----- products -------------------------------------------------------------
def _product_out(row: dict, required: list[str]) -> dict:
    return {
        "product_id": row["product_id"],
        "name": row["name"],
        "domain": row["domain"],
        "purpose": row["purpose"],
        "owner": row["owner_id"],
        "user_cohort": row["user_cohort"],
        "criticality": row["criticality"],
        "lifecycle_state": row["lifecycle_state"],
        "approved_sources": list(row["approved_sources"]),
        "model_versions": row["model_versions"],
        "required_controls": required,
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }


def required_for_product(conn, product_id: str) -> list[str]:
    rows = conn.execute(
        "SELECT control_id FROM gov.product_controls WHERE product_id = %s ORDER BY control_id", (product_id,)
    ).fetchall()
    return [r["control_id"] for r in rows]


def get_product(conn, product_id: str) -> dict | None:
    row = conn.execute("SELECT * FROM gov.products WHERE product_id = %s", (product_id,)).fetchone()
    if row is None:
        return None
    return _product_out(row, required_for_product(conn, product_id))


def list_products(conn) -> list[dict]:
    rows = conn.execute("SELECT * FROM gov.products ORDER BY product_id").fetchall()
    return [_product_out(r, required_for_product(conn, r["product_id"])) for r in rows]


def insert_product(conn, data: dict, owner_id: str) -> None:
    conn.execute(
        """INSERT INTO gov.products (product_id, name, domain, purpose, owner_id, user_cohort, criticality,
               lifecycle_state, approved_sources, model_versions)
           VALUES (%s, %s, %s, %s, %s, %s, NULL, 'draft', %s, %s)""",
        (data["product_id"], data["name"], data["domain"], data["purpose"], owner_id, data["user_cohort"],
         data.get("approved_sources", []), Jsonb(data.get("model_versions", {}))),
    )


def set_criticality(conn, product_id: str, criticality: str, required: list[str]) -> None:
    conn.execute("UPDATE gov.products SET criticality = %s, updated_at = now() WHERE product_id = %s", (criticality, product_id))
    conn.execute("DELETE FROM gov.product_controls WHERE product_id = %s", (product_id,))
    for control_id in required:
        conn.execute("INSERT INTO gov.product_controls (product_id, control_id) VALUES (%s, %s)", (product_id, control_id))


def set_lifecycle(conn, product_id: str, state: str) -> None:
    conn.execute("UPDATE gov.products SET lifecycle_state = %s, updated_at = now() WHERE product_id = %s", (state, product_id))


# ----- controls and evidence -----------------------------------------------
def list_controls(conn) -> list[dict]:
    return conn.execute("SELECT * FROM gov.controls ORDER BY control_id").fetchall()


def control_map(conn) -> dict[str, dict]:
    return {c["control_id"]: c for c in list_controls(conn)}


def store_artifact(conn, content: dict) -> tuple[str, str]:
    ref, digest = artifact_ref_for(content)
    conn.execute(
        "INSERT INTO gov.artifacts (artifact_ref, sha256, content) VALUES (%s, %s, %s) ON CONFLICT DO NOTHING",
        (ref, digest, Jsonb(content)),
    )
    return ref, digest


def get_artifact(conn, ref: str) -> dict | None:
    return conn.execute("SELECT * FROM gov.artifacts WHERE artifact_ref = %s", (ref,)).fetchone()


def insert_evidence(conn, data: dict, collected_by: str) -> dict:
    ref, _ = store_artifact(conn, data["artifact"])
    evidence_id = new_id("EV")
    # A new submission supersedes earlier evidence for the same product/control so the gate reads the latest one.
    conn.execute(
        "UPDATE gov.evidence SET superseded = TRUE WHERE product_id = %s AND control_id = %s AND NOT superseded",
        (data["product_id"], data["control_id"]),
    )
    conn.execute(
        """INSERT INTO gov.evidence (evidence_id, product_id, control_id, evidence_type, artifact_ref, version,
               collected_by, change_id)
           VALUES (%s, %s, %s, %s, %s, %s, %s, %s)""",
        (evidence_id, data["product_id"], data["control_id"], data["evidence_type"], ref, data["version"],
         collected_by, data.get("change_id")),
    )
    return get_evidence(conn, evidence_id)


def get_evidence(conn, evidence_id: str) -> dict | None:
    return conn.execute("SELECT * FROM gov.evidence WHERE evidence_id = %s", (evidence_id,)).fetchone()


def list_evidence(conn, product_id: str | None = None) -> list[dict]:
    if product_id:
        return conn.execute("SELECT * FROM gov.evidence WHERE product_id = %s ORDER BY collected_at DESC", (product_id,)).fetchall()
    return conn.execute("SELECT * FROM gov.evidence ORDER BY collected_at DESC").fetchall()


def review_evidence(conn, evidence_id: str, reviewer: str, result: str, note: str) -> dict:
    conn.execute(
        "UPDATE gov.evidence SET result = %s, reviewer = %s, reviewed_at = now(), review_note = %s WHERE evidence_id = %s",
        (result, reviewer, note, evidence_id),
    )
    return get_evidence(conn, evidence_id)


def mark_reassessment_required(conn, product_id: str, control_ids: list[str]) -> None:
    """A change supersedes the evidence for every control it reassesses, so the gate blocks until new evidence passes."""
    conn.execute(
        "UPDATE gov.evidence SET superseded = TRUE WHERE product_id = %s AND control_id = ANY(%s) AND NOT superseded",
        (product_id, control_ids),
    )


# ----- risks ---------------------------------------------------------------
def insert_risk(conn, data: dict, material_override: bool | None = None) -> str:
    from app.governance.rules import inherent_score, is_material, rating_for

    score = inherent_score(data["likelihood"], data["impact"])
    rating = rating_for(score)
    material = is_material(rating) if material_override is None else material_override
    risk_id = data.get("risk_id") or new_id("RSK")
    due = data["due_date"]
    if isinstance(due, str):
        due = date.fromisoformat(due)
    conn.execute(
        """INSERT INTO gov.risks (risk_id, product_id, scenario, category, likelihood, impact, inherent_score,
               inherent_rating, controls, owner_id, treatment, due_date, status, material, classification)
           VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, 'open', %s, %s)""",
        (risk_id, data["product_id"], data["scenario"], data["category"], data["likelihood"], data["impact"], score,
         rating, data.get("controls", []), data["owner_id"], data["treatment"], due, material,
         data.get("classification", "internal")),
    )
    return risk_id


def get_risk(conn, risk_id: str) -> dict | None:
    return conn.execute("SELECT * FROM gov.risks WHERE risk_id = %s", (risk_id,)).fetchone()


def list_risks(conn, product_id: str | None = None) -> list[dict]:
    if product_id:
        return conn.execute("SELECT * FROM gov.risks WHERE product_id = %s ORDER BY risk_id", (product_id,)).fetchall()
    return conn.execute("SELECT * FROM gov.risks ORDER BY risk_id").fetchall()


def accept_risk(conn, risk_id: str, accepted_by: str, residual: tuple[int, int] | None) -> dict:
    from app.governance.rules import inherent_score, rating_for

    residual_score = residual_rating = None
    if residual:
        residual_score = inherent_score(residual[0], residual[1])
        residual_rating = rating_for(residual_score)
    conn.execute(
        """UPDATE gov.risks SET status = 'accepted', accepted_by = %s, accepted_at = now(),
               residual_score = COALESCE(%s, residual_score), residual_rating = COALESCE(%s, residual_rating)
           WHERE risk_id = %s""",
        (accepted_by, residual_score, residual_rating, risk_id),
    )
    return get_risk(conn, risk_id)


# ----- exceptions -----------------------------------------------------------
def insert_exception(conn, data: dict, requested_by: str, material: bool, authority: str) -> str:
    exception_id = new_id("EXC")
    conn.execute(
        """INSERT INTO gov.exceptions (exception_id, product_id, control_id, requested_by, rationale,
               compensating_controls, material, expires_at, approval_authority, status)
           VALUES (%s, %s, %s, %s, %s, %s, %s, now() + make_interval(days => %s), %s, 'requested')""",
        (exception_id, data["product_id"], data["control_id"], requested_by, data["rationale"],
         data.get("compensating_controls", []), material, data["expires_in_days"], authority),
    )
    return exception_id


def get_exception(conn, exception_id: str) -> dict | None:
    return conn.execute("SELECT * FROM gov.exceptions WHERE exception_id = %s", (exception_id,)).fetchone()


def list_exceptions(conn, product_id: str | None = None) -> list[dict]:
    if product_id:
        return conn.execute("SELECT * FROM gov.exceptions WHERE product_id = %s ORDER BY requested_at DESC", (product_id,)).fetchall()
    return conn.execute("SELECT * FROM gov.exceptions ORDER BY requested_at DESC").fetchall()


def decide_exception(conn, exception_id: str, approver: str, status: str) -> dict:
    conn.execute(
        "UPDATE gov.exceptions SET status = %s, approver_id = %s, approved_at = now() WHERE exception_id = %s",
        (status, approver, exception_id),
    )
    return get_exception(conn, exception_id)


# ----- findings -------------------------------------------------------------
def open_finding(conn, *, product_id: str, source_type: str, source_ref: str, title: str, severity: str,
                 owner_id: str, due_in_days: int | None = None, now: datetime | None = None) -> None:
    now = now or utcnow()
    days = due_in_days if due_in_days is not None else FINDING_DUE_DAYS[severity]
    conn.execute(
        """INSERT INTO gov.findings (finding_id, product_id, source_type, source_ref, title, severity, owner_id,
               due_date, status, created_at)
           VALUES (%s, %s, %s, %s, %s, %s, %s, %s, 'open', %s)
           ON CONFLICT (source_type, source_ref) DO NOTHING""",
        (new_id("FND"), product_id, source_type, source_ref, title, severity, owner_id,
         (now + timedelta(days=days)).date(), now),
    )


def refresh_findings(conn, now: datetime | None = None) -> dict:
    """Turn expired exceptions and overdue risks into findings. Idempotent: each source yields one finding."""
    now = now or utcnow()
    expired = conn.execute(
        """UPDATE gov.exceptions SET status = 'expired'
           WHERE status = 'approved' AND expires_at <= %s RETURNING exception_id, product_id, control_id""",
        (now,),
    ).fetchall()
    for row in expired:
        product = conn.execute("SELECT owner_id FROM gov.products WHERE product_id = %s", (row["product_id"],)).fetchone()
        open_finding(conn, product_id=row["product_id"], source_type="exception_expired", source_ref=row["exception_id"],
                     title=f"Exception {row['exception_id']} for {row['control_id']} expired; control must be evidenced again",
                     severity="high", owner_id=product["owner_id"], now=now)
    overdue = conn.execute(
        """SELECT r.risk_id, r.product_id, r.scenario, r.inherent_rating, r.owner_id FROM gov.risks r
           WHERE r.status IN ('open', 'treating') AND r.due_date < %s""",
        (now.date(),),
    ).fetchall()
    for row in overdue:
        severity = "high" if row["inherent_rating"] in ("high", "critical") else "medium"
        open_finding(conn, product_id=row["product_id"], source_type="risk_overdue", source_ref=row["risk_id"],
                     title=f"Risk review overdue: {row['scenario'][:80]}", severity=severity,
                     owner_id=row["owner_id"], now=now)
    return {"expired_exceptions": len(expired), "overdue_risks_checked": len(overdue)}


def list_findings(conn, product_id: str | None = None, as_of: datetime | None = None) -> list[dict]:
    as_of = as_of or utcnow()
    if product_id:
        rows = conn.execute("SELECT * FROM gov.findings WHERE product_id = %s ORDER BY created_at DESC", (product_id,)).fetchall()
    else:
        rows = conn.execute("SELECT * FROM gov.findings ORDER BY created_at DESC").fetchall()
    for row in rows:
        row["overdue"] = row["status"] == "open" and row["due_date"] < as_of.date()
    return rows


def close_finding(conn, finding_id: str) -> None:
    conn.execute("UPDATE gov.findings SET status = 'closed', closed_at = now() WHERE finding_id = %s", (finding_id,))


# ----- changes ----------------------------------------------------------------
def insert_change(conn, data: dict, requested_by: str, reassessments: list[str]) -> str:
    change_id = new_id("CHG")
    conn.execute(
        """INSERT INTO gov.changes (change_id, product_id, change_type, description, requested_by,
               required_reassessments, status)
           VALUES (%s, %s, %s, %s, %s, %s, 'submitted')""",
        (change_id, data["product_id"], data["change_type"], data["description"], requested_by, reassessments),
    )
    return change_id


def get_change(conn, change_id: str) -> dict | None:
    return conn.execute("SELECT * FROM gov.changes WHERE change_id = %s", (change_id,)).fetchone()


def list_changes(conn, product_id: str | None = None) -> list[dict]:
    if product_id:
        return conn.execute("SELECT * FROM gov.changes WHERE product_id = %s ORDER BY created_at DESC", (product_id,)).fetchall()
    return conn.execute("SELECT * FROM gov.changes ORDER BY created_at DESC").fetchall()


def set_change_status(conn, change_id: str, status: str, reviewer: str | None) -> dict:
    column = "deployed_at" if status == "deployed" else "decided_at"
    conn.execute(
        f"UPDATE gov.changes SET status = %s, reviewer_id = COALESCE(%s, reviewer_id), {column} = now() WHERE change_id = %s",
        (status, reviewer, change_id),
    )
    return get_change(conn, change_id)


def approved_change_reassessed(conn, change: dict) -> dict:
    """For a deploy: each reassessed control must have passing evidence collected after the change was approved."""
    result = {}
    for control_id in change["required_reassessments"]:
        row = conn.execute(
            """SELECT evidence_id, result, reviewer, collected_by FROM gov.evidence
               WHERE product_id = %s AND control_id = %s AND change_id = %s AND NOT superseded
               ORDER BY collected_at DESC LIMIT 1""",
            (change["product_id"], control_id, change["change_id"]),
        ).fetchone()
        ok = bool(row and row["result"] == "pass" and row["reviewer"] and row["reviewer"] != row["collected_by"])
        result[control_id] = {"passed": ok, "evidence_id": row["evidence_id"] if row else None}
    return result


# ----- incidents --------------------------------------------------------------
def insert_incident(conn, data: dict, reported_by: str) -> str:
    incident_id = new_id("INC")
    conn.execute(
        """INSERT INTO gov.incidents (incident_id, product_id, kind, severity, summary, reported_by, risk_id, status)
           VALUES (%s, %s, %s, %s, %s, %s, %s, 'open')""",
        (incident_id, data["product_id"], data["kind"], data["severity"], data["summary"], reported_by, data.get("risk_id")),
    )
    return incident_id


def get_incident(conn, incident_id: str) -> dict | None:
    return conn.execute("SELECT * FROM gov.incidents WHERE incident_id = %s", (incident_id,)).fetchone()


def list_incidents(conn, product_id: str | None = None) -> list[dict]:
    if product_id:
        return conn.execute("SELECT * FROM gov.incidents WHERE product_id = %s ORDER BY opened_at DESC", (product_id,)).fetchall()
    return conn.execute("SELECT * FROM gov.incidents ORDER BY opened_at DESC").fetchall()


def resolve_incident(conn, incident_id: str, resolution: str, residual_rating: str | None) -> dict:
    conn.execute(
        """UPDATE gov.incidents SET status = 'resolved', resolution = %s, residual_rating = %s, resolved_at = now()
           WHERE incident_id = %s""",
        (resolution, residual_rating, incident_id),
    )
    return get_incident(conn, incident_id)


# ----- gate inputs ------------------------------------------------------------
def gate_facts(conn, product_id: str, now: datetime | None = None) -> dict | None:
    """Everything evaluate_gate needs, read in one place so control plane and data plane agree."""
    now = now or utcnow()
    refresh_findings(conn, now)
    product = get_product(conn, product_id)
    if product is None:
        return None
    catalogue = control_map(conn)
    required = [dict(catalogue[c], control_id=c) for c in product["required_controls"] if c in catalogue]
    evidence = conn.execute(
        """SELECT evidence_id, control_id, result, collected_at, collected_by, reviewer, superseded
           FROM gov.evidence WHERE product_id = %s""",
        (product_id,),
    ).fetchall()
    waivers = conn.execute(
        """SELECT exception_id, control_id, status, expires_at FROM gov.exceptions
           WHERE product_id = %s AND status = 'approved'""",
        (product_id,),
    ).fetchall()
    critical = conn.execute(
        "SELECT count(*) AS n FROM gov.findings WHERE product_id = %s AND status = 'open' AND severity = 'critical'",
        (product_id,),
    ).fetchone()["n"]
    pending = conn.execute(
        "SELECT count(*) AS n FROM gov.changes WHERE product_id = %s AND status = 'submitted'", (product_id,)
    ).fetchone()["n"]
    result = evaluate_gate(
        product=product, required_controls=required, evidence=evidence, waivers=waivers,
        open_critical_findings=critical, pending_changes=pending, now=now,
    )
    return {"product": product, "gate": result}


# ----- approval queue ---------------------------------------------------------
def approval_queue(conn, product_id: str | None = None) -> list[dict]:
    items: list[dict] = []
    filt = " AND product_id = %s" if product_id else ""
    args: tuple = (product_id,) if product_id else ()
    for row in conn.execute(f"SELECT exception_id, product_id, control_id, requested_by, rationale, material, requested_at FROM gov.exceptions WHERE status = 'requested'{filt}", args).fetchall():
        items.append({"kind": "exception", "item_id": row["exception_id"], "product_id": row["product_id"],
                      "summary": f"Exception for {row['control_id']}: {row['rationale'][:90]}", "requested_by": row["requested_by"],
                      "material": row["material"], "created_at": row["requested_at"]})
    for row in conn.execute(f"SELECT change_id, product_id, change_type, description, requested_by, created_at FROM gov.changes WHERE status = 'submitted'{filt}", args).fetchall():
        items.append({"kind": "change", "item_id": row["change_id"], "product_id": row["product_id"],
                      "summary": f"{row['change_type']} change: {row['description'][:90]}", "requested_by": row["requested_by"],
                      "material": True, "created_at": row["created_at"]})
    for row in conn.execute(f"SELECT risk_id, product_id, scenario, owner_id, created_at FROM gov.risks WHERE material AND status = 'open'{filt}", args).fetchall():
        items.append({"kind": "risk_acceptance", "item_id": row["risk_id"], "product_id": row["product_id"],
                      "summary": f"Material risk awaiting acceptance: {row['scenario'][:90]}", "requested_by": row["owner_id"],
                      "material": True, "created_at": row["created_at"]})
    for row in conn.execute(f"SELECT evidence_id, product_id, control_id, collected_by, collected_at FROM gov.evidence WHERE result = 'pending' AND NOT superseded{filt}", args).fetchall():
        items.append({"kind": "evidence_review", "item_id": row["evidence_id"], "product_id": row["product_id"],
                      "summary": f"Evidence for {row['control_id']} awaiting review", "requested_by": row["collected_by"],
                      "material": False, "created_at": row["collected_at"]})
    return items


def json_default(value: Any) -> Any:
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    return str(value)
