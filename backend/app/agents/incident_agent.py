"""Agent 7 - Incidents and near misses. Records events, opens a remediation finding for high or critical
incidents (the finding must be closed before the production gate passes), and records the residual
rating once an incident is resolved.
"""

from __future__ import annotations

from app.governance import repository as repo
from app.governance.core import Actor, GovError, governed, require


def _out(row: dict) -> dict:
    return {k: row[k] for k in ("incident_id", "product_id", "kind", "severity", "summary", "reported_by",
                                 "risk_id", "residual_rating", "status", "resolution", "opened_at", "resolved_at")}


def report(deps, request_id: str, actor: Actor, data: dict) -> dict:
    with governed(deps.audit, request_id=request_id, service="control-plane", actor=actor,
                  action=f"incident.{data['kind']}", resource=f"product:{data['product_id']}",
                  product_id=data["product_id"]) as out:
        require(actor, "incident.report")
        with deps.pool.connection() as conn:
            product = repo.get_product(conn, data["product_id"])
            if product is None:
                raise GovError(404, "PRODUCT_NOT_FOUND", f"product {data['product_id']} is not registered")
            if data.get("risk_id") and repo.get_risk(conn, data["risk_id"]) is None:
                raise GovError(422, "RISK_NOT_FOUND", f"risk {data['risk_id']} does not exist")
            incident_id = repo.insert_incident(conn, data, actor.user_id)
            if data["kind"] == "incident" and data["severity"] in ("high", "critical"):
                repo.open_finding(conn, product_id=data["product_id"], source_type="incident", source_ref=incident_id,
                                  title=f"Remediate incident {incident_id}: {data['summary'][:70]}",
                                  severity=data["severity"], owner_id=product["owner"])
            out.detail.update({"incident_id": incident_id, "severity": data["severity"]})
            return _out(repo.get_incident(conn, incident_id))


def resolve(deps, request_id: str, actor: Actor, incident_id: str, resolution: str, residual: str | None) -> dict:
    with governed(deps.audit, request_id=request_id, service="control-plane", actor=actor,
                  action="incident.resolve", resource=f"incident:{incident_id}") as out:
        require(actor, "incident.report")
        with deps.pool.connection() as conn:
            row = repo.get_incident(conn, incident_id)
            if row is None:
                raise GovError(404, "INCIDENT_NOT_FOUND", f"incident {incident_id} does not exist")
            out.detail.update({"product_id": row["product_id"], "residual_rating": residual})
            if row["status"] == "resolved":
                raise GovError(409, "ALREADY_RESOLVED", "incident is already resolved")
            return _out(repo.resolve_incident(conn, incident_id, resolution, residual))


def list_incidents(deps, actor: Actor, product_id: str | None) -> list[dict]:
    require(actor, "control.read")
    with deps.pool.connection() as conn:
        return [_out(r) for r in repo.list_incidents(conn, product_id)]


def list_findings(deps, actor: Actor, product_id: str | None, evaluate_at=None) -> list[dict]:
    """Findings with the overdue flag. Refreshing first turns expired exceptions into findings."""
    require(actor, "control.read")
    with deps.pool.connection() as conn:
        repo.refresh_findings(conn, evaluate_at)
        rows = repo.list_findings(conn, product_id, evaluate_at)
    return [
        {
            "finding_id": r["finding_id"], "product_id": r["product_id"], "source_type": r["source_type"],
            "source_ref": r["source_ref"], "title": r["title"], "severity": r["severity"], "owner_id": r["owner_id"],
            "due_date": r["due_date"], "status": r["status"], "overdue": r["overdue"],
        }
        for r in rows
    ]
