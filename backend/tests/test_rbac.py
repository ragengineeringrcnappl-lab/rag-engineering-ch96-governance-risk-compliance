import pytest

from app.security.rbac import can_read_classification, cohort_allowed, has_permission, load_identities, permissions_for
from tests.helpers import FIXTURES


def test_everyone_may_ask_but_not_approve():
    assert has_permission([], "ask")
    assert not has_permission([], "exception.decide")


def test_product_owner_cannot_decide_exceptions_or_export_packs():
    assert not has_permission(["product_owner"], "exception.decide")
    assert not has_permission(["product_owner"], "pack.export")
    assert has_permission(["product_owner"], "evidence.submit")


def test_only_auditors_export_packs():
    assert has_permission(["auditor"], "pack.export")
    for role in ["product_owner", "control_owner", "risk_approver", "compliance_officer", "platform_owner"]:
        assert not has_permission([role], "pack.export"), role


def test_combined_roles_accumulate_permissions():
    granted = permissions_for(["control_owner", "infosec_lead"])
    assert {"evidence.review", "risk.create", "control.read"} <= granted


@pytest.mark.parametrize("clearance,classification,expected", [
    ("public", "public", True), ("public", "internal", False), ("internal", "restricted", False),
    ("internal", "internal", True), ("restricted", "restricted", True), ("restricted", "public", True),
    ("unknown", "public", False), ("internal", "unlisted", False),
])
def test_clearance_matrix(clearance, classification, expected):
    assert can_read_classification(clearance, classification) is expected


def test_cohort_membership_or_oversight_role_is_required():
    assert cohort_allowed({"cohorts": ["investment_operations"], "roles": []}, "investment_operations")
    assert not cohort_allowed({"cohorts": ["retail_banking"], "roles": []}, "investment_operations")
    assert cohort_allowed({"cohorts": [], "roles": ["auditor"]}, "investment_operations")
    assert not cohort_allowed({"cohorts": [], "roles": ["product_owner"]}, "investment_operations")


def test_identity_fixture_has_the_documented_personas():
    identities = load_identities(str(FIXTURES / "identities.json"))
    assert len(identities) == 12
    assert identities["aud-patel"]["roles"] == ["auditor"]
    assert identities["outsider-moss"]["cohorts"] == ["wealth_management"]
