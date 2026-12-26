from datetime import date, timedelta

import pytest

from app.governance import rules
from app.governance.rules import RuleViolation
from tests.helpers import CATALOGUE, NOW


@pytest.mark.parametrize("score,rating", [(1, "low"), (4, "low"), (5, "medium"), (9, "medium"),
                                           (10, "high"), (14, "high"), (15, "critical"), (25, "critical")])
def test_rating_bands_have_exact_boundaries(score, rating):
    assert rules.rating_for(score) == rating


@pytest.mark.parametrize("bad", [0, 26, -3])
def test_rating_rejects_out_of_range_scores(bad):
    with pytest.raises(RuleViolation):
        rules.rating_for(bad)


@pytest.mark.parametrize("likelihood,impact", [(0, 3), (6, 3), (3, 0), (3, 6)])
def test_inherent_score_rejects_out_of_range_inputs(likelihood, impact):
    with pytest.raises(RuleViolation):
        rules.inherent_score(likelihood, impact)


def test_inherent_score_is_the_product_and_material_starts_at_high():
    assert rules.inherent_score(3, 4) == 12
    assert rules.is_material(rules.rating_for(12)) is True
    assert rules.is_material(rules.rating_for(9)) is False


@pytest.mark.parametrize("criticality,expected", [("low", 5), ("medium", 8), ("high", 10), ("critical", 10)])
def test_required_controls_follow_criticality(criticality, expected):
    required = rules.required_controls_for(criticality, CATALOGUE)
    assert len(required) == expected
    assert required == sorted(required)


def test_unknown_criticality_is_refused():
    with pytest.raises(RuleViolation):
        rules.required_controls_for("extreme", CATALOGUE)


def test_legal_lifecycle_path_is_accepted_step_by_step():
    path = ["draft", "assessing", "evidence_pending", "in_review", "approved", "live"]
    for current, target in zip(path, path[1:]):
        rules.validate_transition(current, target)


@pytest.mark.parametrize("current,target", [("draft", "live"), ("evidence_pending", "live"), ("retired", "draft"),
                                             ("live", "approved"), ("in_review", "live")])
def test_illegal_lifecycle_jumps_are_refused(current, target):
    with pytest.raises(RuleViolation):
        rules.validate_transition(current, target)


def test_retired_is_terminal():
    with pytest.raises(RuleViolation):
        rules.validate_transition("retired", "live")


def test_reassessment_map_only_names_catalogue_controls():
    known = {c["control_id"] for c in CATALOGUE}
    for change_type in rules.CHANGE_TYPES:
        assert set(rules.reassessments_for(change_type)) <= known
        assert "CTL-CHG-01" in rules.reassessments_for(change_type)


def test_unknown_change_type_is_refused():
    with pytest.raises(RuleViolation):
        rules.reassessments_for("pricing")


def test_risk_needs_owner_and_treatment():
    with pytest.raises(RuleViolation, match="owner"):
        rules.validate_risk_fields(owner_id="", treatment="mitigate", due_date=date(2027, 1, 1), material=False)
    with pytest.raises(RuleViolation, match="treatment"):
        rules.validate_risk_fields(owner_id="x", treatment="ignore", due_date=date(2027, 1, 1), material=False)


def test_material_risk_needs_a_review_date_but_low_risk_may_omit_it():
    with pytest.raises(RuleViolation, match="review date"):
        rules.validate_risk_fields(owner_id="x", treatment="accept", due_date=None, material=True)
    rules.validate_risk_fields(owner_id="x", treatment="accept", due_date=None, material=False)


def test_risk_overdue_boundary_and_closed_risks():
    today = date(2026, 12, 26)
    assert rules.risk_is_overdue(today, "open", today) is False          # due today is not yet overdue
    assert rules.risk_is_overdue(today - timedelta(days=1), "open", today) is True
    assert rules.risk_is_overdue(today - timedelta(days=30), "accepted", today) is False
    assert rules.risk_is_overdue(today - timedelta(days=30), "closed", today) is False


def test_exception_expiry_window_limits():
    rules.validate_exception_window(90, False, [])                   # maximum is allowed
    with pytest.raises(RuleViolation, match="90"):
        rules.validate_exception_window(91, False, [])
    with pytest.raises(RuleViolation, match="future"):
        rules.validate_exception_window(0, False, [])
    with pytest.raises(RuleViolation, match="compensating"):
        rules.validate_exception_window(30, True, [])
    rules.validate_exception_window(30, True, ["CTL-INC-01"])


def test_exception_is_active_only_before_expiry_instant():
    assert rules.exception_is_active("approved", NOW + timedelta(seconds=1), NOW) is True
    assert rules.exception_is_active("approved", NOW, NOW) is False       # expires exactly now
    assert rules.exception_is_active("expired", NOW + timedelta(days=5), NOW) is False
    assert rules.exception_is_active("requested", NOW + timedelta(days=5), NOW) is False
