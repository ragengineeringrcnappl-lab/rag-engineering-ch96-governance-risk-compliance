from datetime import timedelta

from app.governance.gate import check_control, evaluate_gate
from tests.helpers import NOW, control_spec, evidence, product


def _gate(required, evid, waivers=(), critical=0, pending=0, prod=None):
    return evaluate_gate(product=prod or product(), required_controls=required, evidence=evid, waivers=list(waivers),
                         open_critical_findings=critical, pending_changes=pending, now=NOW)


def test_fully_evidenced_product_passes():
    result = _gate([control_spec("CTL-DATA-01")], [evidence("CTL-DATA-01", days_ago=10)])
    assert result.passed and result.blockers == []
    assert result.checks[0].status == "pass"


def test_missing_evidence_blocks_with_reason():
    result = _gate([control_spec("CTL-DATA-01")], [])
    assert not result.passed
    assert result.checks[0].status == "missing"
    assert any("CTL-DATA-01" in b for b in result.blockers)


def test_failed_review_blocks():
    result = _gate([control_spec("CTL-EVAL-01")], [evidence("CTL-EVAL-01", result="fail")])
    assert result.checks[0].status == "failed"


def test_unreviewed_evidence_is_pending_not_pass():
    result = _gate([control_spec("CTL-EVAL-01")], [evidence("CTL-EVAL-01", result="pending", reviewer=None)])
    assert result.checks[0].status == "pending_review"


def test_evidence_reviewed_by_its_collector_does_not_count():
    result = _gate([control_spec("CTL-ACC-01")], [evidence("CTL-ACC-01", reviewer="prod-lin", collected_by="prod-lin")])
    assert result.checks[0].status == "pending_review"
    assert "collector" in result.checks[0].reason


def test_validity_window_boundary_is_inclusive_then_stale():
    spec = control_spec("CTL-SLO-01")                       # 30 day validity
    at_limit = evidence("CTL-SLO-01", days_ago=30)
    past_limit = {**evidence("CTL-SLO-01"), "collected_at": NOW - timedelta(days=30, seconds=1)}
    assert check_control(spec, [at_limit], [], NOW).status == "pass"
    assert check_control(spec, [past_limit], [], NOW).status == "stale"


def test_superseded_evidence_is_ignored_and_latest_current_row_wins():
    spec = control_spec("CTL-DATA-02")
    old_pass = evidence("CTL-DATA-02", days_ago=5, evidence_id="EV-old")
    newer_fail = evidence("CTL-DATA-02", days_ago=1, result="fail", evidence_id="EV-new")
    assert check_control(spec, [old_pass, {**newer_fail, "superseded": True}], [], NOW).status == "pass"
    assert check_control(spec, [old_pass, newer_fail], [], NOW).status == "failed"


def test_approved_waiver_counts_as_passing_until_it_expires():
    spec = control_spec("CTL-INC-01")
    waiver = {"exception_id": "EXC-1", "control_id": "CTL-INC-01", "status": "approved", "expires_at": NOW + timedelta(days=2)}
    expired = {**waiver, "expires_at": NOW}
    assert check_control(spec, [], [waiver], NOW).status == "waived"
    assert check_control(spec, [], [expired], NOW).status == "missing"


def test_waiver_for_another_control_does_not_help():
    waiver = {"exception_id": "EXC-2", "control_id": "CTL-SEC-01", "status": "approved", "expires_at": NOW + timedelta(days=2)}
    assert check_control(control_spec("CTL-INC-01"), [], [waiver], NOW).status == "missing"


def test_critical_finding_and_pending_change_block_even_when_controls_pass():
    required = [control_spec("CTL-DATA-01")]
    evid = [evidence("CTL-DATA-01")]
    assert not _gate(required, evid, critical=1).passed
    assert not _gate(required, evid, pending=1).passed
    assert any("critical" in b for b in _gate(required, evid, critical=1).blockers)


def test_product_without_owner_or_criticality_is_blocked():
    required = [control_spec("CTL-DATA-01")]
    evid = [evidence("CTL-DATA-01")]
    no_owner = _gate(required, evid, prod=product(owner=""))
    no_level = _gate(required, evid, prod=product(criticality=None))
    assert not no_owner.passed and "accountable owner" in " ".join(no_owner.blockers)
    assert not no_level.passed and "criticality" in " ".join(no_level.blockers)


def test_gate_result_serialises_for_the_api():
    data = _gate([control_spec("CTL-DATA-01")], []).as_dict()
    assert data["passed"] is False
    assert data["checks"][0]["control_id"] == "CTL-DATA-01"
