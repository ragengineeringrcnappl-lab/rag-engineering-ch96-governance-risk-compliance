import hashlib

import pytest

from app.audit.store import canonical
from app.governance.repository import artifact_ref_for
from app.governance.rules import CHANGE_TYPES, REASSESSMENT_MAP, reassessments_for
from tests.helpers import CATALOGUE_BY_ID


def test_artifact_reference_is_the_hash_of_canonical_content():
    content = {"kind": "evaluation_run", "leakage_count": 0}
    ref, digest = artifact_ref_for(content)
    assert digest == hashlib.sha256(canonical(content)).hexdigest()
    assert ref == f"artifact://sha256/{digest}"


def test_key_order_does_not_change_the_reference_but_content_does():
    assert artifact_ref_for({"a": 1, "b": 2})[0] == artifact_ref_for({"b": 2, "a": 1})[0]
    assert artifact_ref_for({"a": 1})[0] != artifact_ref_for({"a": 2})[0]


def test_tampered_artifact_no_longer_matches_its_reference():
    original = {"sources": ["src-mrm-policy"], "result": "pass"}
    ref, _ = artifact_ref_for(original)
    tampered = {"sources": ["src-mrm-policy"], "result": "fail"}
    assert artifact_ref_for(tampered)[0] != ref


@pytest.mark.parametrize("change_type", CHANGE_TYPES)
def test_every_change_type_requires_the_change_risk_review(change_type):
    assert "CTL-CHG-01" in reassessments_for(change_type)


def test_model_change_reassesses_regression_not_lineage():
    assert set(reassessments_for("model")) == {"CTL-EVAL-01", "CTL-CHG-01"}


def test_corpus_change_reassesses_source_classification_too():
    assert "CTL-DATA-01" in REASSESSMENT_MAP["corpus"]
    assert "CTL-DATA-01" not in REASSESSMENT_MAP["prompt"]


def test_access_policy_change_reassesses_entitlement_tests():
    assert "CTL-ACC-01" in reassessments_for("access_policy")


def test_reassessed_controls_exist_in_the_catalogue_with_matching_frequency():
    for change_type in CHANGE_TYPES:
        for control_id in reassessments_for(change_type):
            assert control_id in CATALOGUE_BY_ID
    assert CATALOGUE_BY_ID["CTL-CHG-01"]["frequency"] == "per_change"
