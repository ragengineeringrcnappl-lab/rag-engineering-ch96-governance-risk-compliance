"""End-to-end tests against the running compose stack. Skipped unless LIVE_STACK=1.

They cover the Chapter 96 acceptance criteria that need real services and a real database: production
gate, cohort and clearance isolation, separation of duties with audited refusals, exception expiry into
findings, change reassessment that blocks and then restores the gate, evidence integrity, the append-only
hash-chained trail, and reproducible access-controlled evidence packs.
"""

import os
import time
from datetime import datetime, timedelta, timezone

import httpx
import pytest

LIVE = os.getenv("LIVE_STACK") == "1"
CONTROL = os.getenv("CONTROL_PLANE_URL", "http://localhost:8110")
DATA = os.getenv("DATA_PLANE_URL", "http://localhost:8111")
TIMEOUT = 20

pytestmark = pytest.mark.skipif(not LIVE, reason="set LIVE_STACK=1 with the compose stack running")


def _token(user_id: str) -> dict:
    r = httpx.post(f"{CONTROL}/v1/auth/login", json={"user_id": user_id}, timeout=TIMEOUT)
    r.raise_for_status()
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def _c(method, path, user=None, **kw):
    headers = _token(user) if user else {}
    return httpx.request(method, f"{CONTROL}{path}", headers=headers, timeout=TIMEOUT, **kw)


def _d(method, path, user=None, **kw):
    headers = _token(user) if user else {}
    return httpx.request(method, f"{DATA}{path}", headers=headers, timeout=TIMEOUT, **kw)


def _ask(user, product, question, top_k=4):
    return _d("POST", "/v1/ask", user, json={"product_id": product, "question": question, "top_k": top_k})


def _audit_rows(limit=200):
    r = _c("GET", f"/v1/audit/events?limit={limit}", "aud-patel")
    assert r.status_code == 200, r.text
    return r.json()


def _stamp():
    return str(int(time.time()))[-6:]


# ----- platform -------------------------------------------------------------
def test_both_services_are_healthy_and_document_their_apis():
    assert _c("GET", "/health").json()["status"] == "ok"
    assert _d("GET", "/health").json()["status"] == "ok"
    control_paths = _c("GET", "/openapi.json").json()["paths"]
    data_paths = _d("GET", "/openapi.json").json()["paths"]
    assert "/v1/products/{product_id}/controls" in control_paths
    assert "/v1/ask" in data_paths


# ----- production gate and question path ---------------------------------------
def test_live_product_passes_the_gate_and_draft_work_is_not_live():
    matrix = _c("GET", "/v1/products/invops-assistant/controls", "prod-lin").json()
    assert matrix["lifecycle_state"] == "live"
    assert matrix["gate_passed"] is True
    assert matrix["passing"] == matrix["required"] == 10
    retail = _c("GET", "/v1/products/retail-complaints/controls", "prod-kumar").json()
    assert retail["gate_passed"] is False and retail["lifecycle_state"] == "evidence_pending"


def test_cohort_member_gets_a_cited_answer_from_internal_approved_sources_only():
    r = _ask("analyst-hale", "invops-assistant", "What is the custodian cut-off for same-day settlement instructions?")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["allowed"] is True and body["reason_code"] == "ALLOWED"
    assert "15:30" in body["answer"]
    assert body["citations"] and all(c["classification"] != "restricted" for c in body["citations"])
    assert all(c["source_id"] in {"src-trade-ops-procedures", "src-mrm-policy", "src-retention-schedule"} for c in body["citations"])


def test_restricted_sources_need_restricted_clearance():
    r = _ask("aud-patel", "invops-assistant", "Which model risk finding involved a restricted passage reaching an internal caller?")
    assert r.status_code == 200, r.text
    assert any(c["source_id"] == "src-restricted-mrm-findings" for c in r.json()["citations"])
    r2 = _ask("analyst-hale", "invops-assistant", "Which model risk finding involved a restricted passage reaching an internal caller?")
    assert all(c["source_id"] != "src-restricted-mrm-findings" for c in r2.json().get("citations", []))


def test_user_outside_the_cohort_is_refused_and_the_refusal_is_audited():
    r = _ask("outsider-moss", "invops-assistant", "How long are audit trail records retained?")
    assert r.status_code == 403
    assert r.json()["reason_code"] == "NOT_COHORT" and r.json()["citations"] == []
    recent = [e for e in _audit_rows(50) if e["service"] == "data-plane" and e["reason_code"] == "NOT_COHORT"]
    assert recent, "refusal must be recorded in the audit trail"
    assert recent[0]["question_sha256"] and "How long" not in str(recent[0]["detail"])


def test_product_that_is_not_live_refuses_questions():
    r = _ask("agent-zoe", "retail-complaints", "How quickly must a complaint be acknowledged?")
    assert r.status_code == 409 and r.json()["reason_code"] == "PRODUCT_NOT_LIVE"


def test_unknown_product_and_missing_token_are_refused():
    assert _ask("agent-zoe", "no-such-product", "How quickly must a complaint be acknowledged?").status_code == 404
    anonymous = httpx.post(f"{DATA}/v1/ask", json={"product_id": "invops-assistant", "question": "anything at all"}, timeout=TIMEOUT)
    assert anonymous.status_code == 401 and anonymous.json()["reason_code"] == "UNAUTHENTICATED"


# ----- separation of duties and exceptions --------------------------------------
def test_requester_cannot_approve_their_own_material_exception_and_the_attempt_is_audited():
    req = _c("POST", "/v1/exceptions", "risk-novak", json={
        "product_id": "invops-assistant", "control_id": "CTL-INC-01",
        "rationale": "Incident log export is delayed by a vendor outage; interim manual log in place.",
        "compensating_controls": ["CTL-ACC-01"], "expires_in_days": 14})
    assert req.status_code == 201, req.text
    exc_id = req.json()["exception_id"]
    assert req.json()["material"] is True
    refused = _c("POST", f"/v1/exceptions/{exc_id}/decision", "risk-novak", json={"decision": "approve"})
    assert refused.status_code == 403 and refused.json()["reason_code"] == "SOD_SELF_APPROVAL"
    trail = [e for e in _audit_rows(80) if e["action"] == "exception.approve" and e["decision"] == "deny"]
    assert trail and trail[0]["reason_code"] == "SOD_SELF_APPROVAL"


def test_material_exception_approved_by_an_independent_approver_expires_into_a_finding():
    req = _c("POST", "/v1/exceptions", "ctl-owen", json={
        "product_id": "invops-assistant", "control_id": "CTL-INC-01",
        "rationale": "Temporary waiver while the incident tool is migrated to the new log store.",
        "compensating_controls": ["CTL-ACC-01"], "expires_in_days": 1})
    assert req.status_code == 201, req.text
    exc_id = req.json()["exception_id"]
    approved = _c("POST", f"/v1/exceptions/{exc_id}/decision", "risk-novak", json={"decision": "approve"})
    assert approved.status_code == 200 and approved.json()["status"] == "approved"
    later = (datetime.now(timezone.utc) + timedelta(days=3)).isoformat()
    findings = _c("GET", "/v1/findings", "aud-patel", params={"product_id": "invops-assistant", "evaluate_at": later}).json()
    expired = [f for f in findings if f["source_type"] == "exception_expired" and f["source_ref"] == exc_id]
    assert expired, "an expired approved exception must become a finding"
    assert expired[0]["severity"] == "high"


def test_only_the_compliance_or_risk_roles_can_decide_and_product_owners_cannot():
    req = _c("POST", "/v1/exceptions", "prod-lin", json={
        "product_id": "invops-assistant", "control_id": "CTL-INC-01",
        "rationale": "Owner asks for a short waiver while the team reconciles incident tickets.",
        "compensating_controls": ["CTL-ACC-01"], "expires_in_days": 7})
    assert req.status_code == 201, req.text
    denied = _c("POST", f"/v1/exceptions/{req.json()['exception_id']}/decision", "prod-lin", json={"decision": "approve"})
    assert denied.status_code == 403 and denied.json()["reason_code"] == "PERMISSION_DENIED"


def test_evidence_rules_refuse_wrong_team_wrong_control_and_wrong_type():
    wrong_team = _c("POST", "/v1/evidence", "prod-kumar", json={
        "product_id": "invops-assistant", "control_id": "CTL-INC-01", "evidence_type": "incident_record",
        "version": "v-test", "artifact": {"note": "synthetic"}})
    assert wrong_team.status_code == 403 and wrong_team.json()["reason_code"] == "NOT_PRODUCT_TEAM"
    not_required = _c("POST", "/v1/evidence", "prod-kumar", json={
        "product_id": "retail-complaints", "control_id": "CTL-SLO-01", "evidence_type": "slo_report",
        "version": "v-test", "artifact": {"note": "synthetic"}})
    assert not_required.status_code == 422 and not_required.json()["reason_code"] == "CONTROL_NOT_REQUIRED"
    wrong_type = _c("POST", "/v1/evidence", "prod-kumar", json={
        "product_id": "retail-complaints", "control_id": "CTL-EVAL-01", "evidence_type": "approval",
        "version": "v-test", "artifact": {"note": "synthetic"}})
    assert wrong_type.status_code == 422 and wrong_type.json()["reason_code"] == "EVIDENCE_TYPE_MISMATCH"


def test_failed_control_test_opens_a_remediation_finding_and_keeps_the_gate_blocked():
    submitted = _c("POST", "/v1/evidence", "prod-kumar", json={
        "product_id": "retail-complaints", "control_id": "CTL-EVAL-01", "evidence_type": "evaluation_run",
        "version": f"eval-{_stamp()}", "artifact": {"kind": "evaluation_run", "synthetic": True, "leakage_count": 2}})
    assert submitted.status_code == 201, submitted.text
    review = _c("POST", f"/v1/evidence/{submitted.json()['evidence_id']}/review", "ctl-owen",
                json={"result": "fail", "note": "Leakage observed in the synthetic query set."})
    assert review.status_code == 200 and review.json()["result"] == "fail"
    findings = _c("GET", "/v1/findings?product_id=retail-complaints", "aud-patel").json()
    assert any(f["source_type"] == "evidence_failed" and f["source_ref"] == submitted.json()["evidence_id"] for f in findings)
    assert _c("GET", "/v1/products/retail-complaints/controls", "prod-kumar").json()["gate_passed"] is False


def test_evidence_resolves_to_an_artifact_whose_hash_still_matches():
    evidence = _c("GET", "/v1/evidence?product_id=invops-assistant", "ctl-owen").json()
    ev = next(e for e in evidence if e["control_id"] == "CTL-DATA-02")
    resolved = _c("GET", f"/v1/evidence/{ev['evidence_id']}/artifact", "ctl-owen").json()
    assert resolved["integrity_ok"] is True
    assert resolved["artifact_ref"] == f"artifact://sha256/{resolved['recomputed_sha256']}"


# ----- change reassessment -----------------------------------------------------
def test_model_or_prompt_change_blocks_the_gate_until_reassessed_then_restores_it():
    change = _c("POST", "/v1/changes", "prod-lin", json={
        "product_id": "invops-assistant", "change_type": "prompt",
        "description": f"Prompt v3.3 wording for settlement breaks ({_stamp()})."})
    assert change.status_code == 201, change.text
    change_id = change.json()["change_id"]
    assert {"CTL-EVAL-01", "CTL-CHG-01"} <= set(change.json()["required_reassessments"])

    blocked = _c("GET", "/v1/products/invops-assistant/controls", "prod-lin").json()
    assert blocked["gate_passed"] is False
    assert any("change" in b or "EVAL-01" in b for b in blocked["blockers"])
    assert _ask("analyst-hale", "invops-assistant", "What is the custodian cut-off for same-day settlement instructions?").json()["reason_code"] == "PRODUCT_NOT_LIVE"

    approved = _c("POST", f"/v1/changes/{change_id}/decision", "risk-novak", json={"decision": "approve"})
    assert approved.status_code == 200 and approved.json()["status"] == "approved"
    too_early = _c("POST", f"/v1/changes/{change_id}/deploy", "plat-ops")
    assert too_early.status_code == 409 and too_early.json()["reason_code"] == "REASSESSMENT_INCOMPLETE"

    eval_ev = _c("POST", "/v1/evidence", "prod-lin", json={
        "product_id": "invops-assistant", "control_id": "CTL-EVAL-01", "evidence_type": "evaluation_run",
        "version": f"eval-chg-{_stamp()}", "artifact": {"kind": "evaluation_run", "leakage_count": 0}, "change_id": change_id})
    assert eval_ev.status_code == 201, eval_ev.text
    assert _c("POST", f"/v1/evidence/{eval_ev.json()['evidence_id']}/review", "ctl-owen", json={"result": "pass", "note": "Regression clean."}).status_code == 200
    chg_ev = _c("POST", "/v1/evidence", "prod-lin", json={
        "product_id": "invops-assistant", "control_id": "CTL-CHG-01", "evidence_type": "approval",
        "version": f"chg-{_stamp()}", "artifact": {"kind": "change_approval", "change_id": change_id}, "change_id": change_id})
    assert chg_ev.status_code == 201, chg_ev.text
    assert _c("POST", f"/v1/evidence/{chg_ev.json()['evidence_id']}/review", "risk-novak", json={"result": "pass", "note": "Independent review."}).status_code == 200

    deployed = _c("POST", f"/v1/changes/{change_id}/deploy", "plat-ops")
    assert deployed.status_code == 200 and deployed.json()["status"] == "deployed"

    # Restore the product to live so the rest of the suite and the UI keep working.
    assert _c("POST", "/v1/products/invops-assistant/lifecycle", "risk-novak", json={"target_state": "approved"}).status_code == 200
    restored = _c("POST", "/v1/products/invops-assistant/lifecycle", "plat-ops", json={"target_state": "live"})
    assert restored.status_code == 200, restored.text
    assert _ask("analyst-hale", "invops-assistant", "What is the custodian cut-off for same-day settlement instructions?").status_code == 200


def test_requester_cannot_approve_their_own_change():
    change = _c("POST", "/v1/changes", "prod-lin", json={
        "product_id": "invops-assistant", "change_type": "index",
        "description": f"Re-index after a source wording fix ({_stamp()})."})
    assert change.status_code == 201
    denied = _c("POST", f"/v1/changes/{change.json()['change_id']}/decision", "prod-lin", json={"decision": "approve"})
    assert denied.status_code == 403 and denied.json()["reason_code"] in ("SOD_SELF_APPROVAL", "PERMISSION_DENIED")
    rejected = _c("POST", f"/v1/changes/{change.json()['change_id']}/decision", "risk-novak", json={"decision": "reject"})
    assert rejected.status_code == 200 and rejected.json()["status"] == "rejected"
    # A submitted change moved the live product to in_review. A rejection does not return it by itself,
    # so a risk approver and the platform owner return it to live once the gate passes again.
    assert _c("POST", "/v1/products/invops-assistant/lifecycle", "risk-novak", json={"target_state": "approved"}).status_code == 200
    back = _c("POST", "/v1/products/invops-assistant/lifecycle", "plat-ops", json={"target_state": "live"})
    assert back.status_code == 200, back.text


# ----- risk register -----------------------------------------------------------
def test_risk_without_a_review_date_or_owner_is_refused():
    no_due = _c("POST", "/v1/risks", "prod-lin", json={
        "product_id": "invops-assistant", "scenario": "Missing review date on a material risk case", "category": "model",
        "likelihood": 4, "impact": 4, "controls": [], "owner_id": "prod-lin", "treatment": "mitigate"})
    assert no_due.status_code == 422
    bad_score = _c("POST", "/v1/risks", "prod-lin", json={
        "product_id": "invops-assistant", "scenario": "Likelihood outside the scale for this record", "category": "model",
        "likelihood": 6, "impact": 2, "controls": [], "owner_id": "prod-lin", "treatment": "mitigate", "due_date": "2027-05-01"})
    assert bad_score.status_code == 422


def test_restricted_risks_are_hidden_from_callers_without_restricted_clearance():
    visible_to_analyst = _c("GET", "/v1/risks?product_id=invops-assistant", "prod-lin").json()
    assert all(r["classification"] != "restricted" for r in visible_to_analyst)
    visible_to_auditor = _c("GET", "/v1/risks?product_id=invops-assistant", "aud-patel").json()
    assert any(r["risk_id"] == "RSK-INV-002" and r["overdue"] for r in visible_to_auditor)


# ----- audit trail and packs -----------------------------------------------------
def test_audit_chain_is_intact_and_rows_cannot_be_updated():
    verify = _c("GET", "/v1/audit/verify", "aud-patel").json()
    assert verify["ok"] is True and verify["checked"] > 0
    import psycopg
    url = os.environ["DATABASE_URL"]
    with psycopg.connect(url, autocommit=True) as conn:
        with pytest.raises(psycopg.errors.RaiseException, match="append-only"):
            conn.execute("UPDATE audit.events SET decision = 'allow' WHERE id = (SELECT min(id) FROM audit.events)")
        with pytest.raises(psycopg.errors.RaiseException, match="append-only"):
            conn.execute("DELETE FROM audit.events WHERE id = (SELECT min(id) FROM audit.events)")


def test_evidence_pack_is_access_controlled_and_reproducible():
    denied = _c("POST", "/v1/audit/packs", "prod-lin", json={"product_id": "invops-assistant"})
    assert denied.status_code == 403
    created = _c("POST", "/v1/audit/packs", "aud-patel", json={"product_id": "invops-assistant"})
    assert created.status_code == 201, created.text
    pack_id = created.json()["pack_id"]
    content = created.json()["content"]
    assert content["pack_format"] == "chapter96-evidence-pack/1"
    assert content["evidence"] and content["audit_events"]
    reproduced = _c("GET", f"/v1/audit/packs/{pack_id}/verify", "aud-patel").json()
    assert reproduced["reproducible"] is True
    assert reproduced["stored_sha256"] == reproduced["recomputed_sha256"]


# ----- posture and ingestion ----------------------------------------------------
def test_posture_reports_measures_by_domain_and_family():
    posture = _c("GET", "/v1/posture", "aud-patel").json()
    assert {"evidence_completeness", "overdue_findings", "change_review_coverage", "products_live"} <= set(posture["measures"])
    assert "investment_operations" in posture["by_domain"] and "Governance" in posture["by_family"]


def test_ingestion_is_limited_to_data_stewards_and_indexes_all_sources():
    denied = _d("POST", "/v1/ingest", "analyst-hale")
    assert denied.status_code == 403
    ok = _d("POST", "/v1/ingest", "steward-park")
    assert ok.status_code == 200 and ok.json()["sources_processed"] == 6
    status = _d("GET", "/v1/ingest/status").json()
    assert all(s["chunks"] > 0 for s in status["sources"])
