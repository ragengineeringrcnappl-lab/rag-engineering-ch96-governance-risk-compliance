from app.governance.sod import can_accept_risk, can_approve_change, can_approve_exception, can_review_evidence

APPROVER = {"risk_approver"}
COMPLIANCE = {"compliance_officer"}


def test_requester_cannot_approve_own_exception_even_if_authorised():
    v = can_approve_exception(approver_id="risk-novak", approver_roles=APPROVER, requester_id="risk-novak",
                              product_owner_id="prod-lin", material=True)
    assert not v.allowed and v.reason_code == "SOD_SELF_APPROVAL"


def test_product_owner_cannot_approve_own_material_exception():
    v = can_approve_exception(approver_id="prod-lin", approver_roles=APPROVER | {"product_owner"},
                              requester_id="ctl-owen", product_owner_id="prod-lin", material=True)
    assert not v.allowed and v.reason_code == "SOD_OWNER_APPROVAL"


def test_independent_risk_approver_can_approve_material_exception():
    v = can_approve_exception(approver_id="risk-novak", approver_roles=APPROVER, requester_id="ctl-owen",
                              product_owner_id="prod-lin", material=True)
    assert v.allowed and v.reason_code == "ALLOWED"


def test_compliance_officer_may_decide_only_non_material_exceptions():
    assert can_approve_exception(approver_id="comp-diaz", approver_roles=COMPLIANCE, requester_id="ctl-owen",
                                 product_owner_id="prod-lin", material=False).allowed
    denied = can_approve_exception(approver_id="comp-diaz", approver_roles=COMPLIANCE, requester_id="ctl-owen",
                                   product_owner_id="prod-lin", material=True)
    assert not denied.allowed and denied.reason_code == "SOD_AUTHORITY"


def test_product_owner_without_approver_role_cannot_approve_at_all():
    v = can_approve_exception(approver_id="prod-lin", approver_roles={"product_owner"}, requester_id="ctl-owen",
                              product_owner_id="prod-lin", material=False)
    assert not v.allowed and v.reason_code == "SOD_AUTHORITY"


def test_material_risk_acceptance_refuses_owner_and_risk_owner():
    by_risk_owner = can_accept_risk(approver_id="sec-reyes", approver_roles={"risk_approver"}, risk_owner_id="sec-reyes",
                                    product_owner_id="prod-lin", material=True)
    by_product_owner = can_accept_risk(approver_id="prod-lin", approver_roles={"risk_approver"}, risk_owner_id="x",
                                       product_owner_id="prod-lin", material=True)
    assert by_risk_owner.reason_code == "SOD_OWNER_APPROVAL"
    assert by_product_owner.reason_code == "SOD_OWNER_APPROVAL"


def test_non_material_risk_acceptance_by_risk_owner_is_not_a_sod_breach():
    assert can_accept_risk(approver_id="risk-novak", approver_roles={"risk_approver"}, risk_owner_id="risk-novak",
                           product_owner_id="prod-lin", material=False).allowed


def test_evidence_cannot_be_reviewed_by_its_collector():
    v = can_review_evidence(reviewer_id="ctl-owen", reviewer_roles={"control_owner"}, collector_id="ctl-owen")
    assert not v.allowed and v.reason_code == "SOD_SELF_REVIEW"


def test_evidence_review_needs_control_owner_or_approver_role():
    v = can_review_evidence(reviewer_id="steward-park", reviewer_roles={"data_steward"}, collector_id="prod-lin")
    assert not v.allowed and v.reason_code == "SOD_AUTHORITY"
    assert can_review_evidence(reviewer_id="ctl-owen", reviewer_roles={"control_owner"}, collector_id="prod-lin").allowed


def test_change_requester_and_material_owner_cannot_approve():
    assert can_approve_change(approver_id="prod-lin", approver_roles=APPROVER, requester_id="prod-lin",
                              product_owner_id="prod-lin", material=False).reason_code == "SOD_SELF_APPROVAL"
    assert can_approve_change(approver_id="prod-lin", approver_roles=APPROVER, requester_id="ctl-owen",
                              product_owner_id="prod-lin", material=True).reason_code == "SOD_OWNER_APPROVAL"
    assert can_approve_change(approver_id="risk-novak", approver_roles=APPROVER, requester_id="prod-lin",
                              product_owner_id="prod-lin", material=True).allowed
