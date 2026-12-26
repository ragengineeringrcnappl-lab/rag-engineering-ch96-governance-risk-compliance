"""Contract checks: validation boundaries on the request models, and documentation of every operation."""

import pytest
from pydantic import ValidationError

from app.models import ExceptionCreate, LifecycleIn, ProductCreate, RiskCreate


def _risk(**overrides):
    base = dict(product_id="invops-assistant", scenario="A sample scenario that is long enough", category="model",
                likelihood=3, impact=3, owner_id="prod-lin", treatment="mitigate", due_date="2027-01-31")
    base.update(overrides)
    return base


@pytest.mark.parametrize("likelihood,impact", [(0, 3), (6, 3), (3, 0), (3, 9)])
def test_risk_scores_outside_one_to_five_are_rejected_by_the_contract(likelihood, impact):
    with pytest.raises(ValidationError):
        RiskCreate(**_risk(likelihood=likelihood, impact=impact))


def test_risk_scenario_must_be_descriptive():
    with pytest.raises(ValidationError):
        RiskCreate(**_risk(scenario="short"))


def test_exception_expiry_contract_caps_at_ninety_days():
    ExceptionCreate(product_id="p", control_id="CTL-INC-01", rationale="A rationale that is long enough", expires_in_days=90)
    with pytest.raises(ValidationError):
        ExceptionCreate(product_id="p", control_id="CTL-INC-01", rationale="A rationale that is long enough", expires_in_days=91)
    with pytest.raises(ValidationError):
        ExceptionCreate(product_id="p", control_id="CTL-INC-01", rationale="A rationale that is long enough", expires_in_days=0)


def test_product_id_pattern_rejects_spaces_and_capitals():
    ProductCreate(product_id="fx-desk-2", name="FX desk", domain="markets", purpose="A purpose of some length", user_cohort="markets")
    for bad in ["Has Spaces", "UPPER", "ab"]:
        with pytest.raises(ValidationError):
            ProductCreate(product_id=bad, name="FX desk", domain="markets", purpose="A purpose of some length", user_cohort="markets")


def test_lifecycle_contract_only_accepts_known_states():
    LifecycleIn(target_state="live")
    with pytest.raises(ValidationError):
        LifecycleIn(target_state="launched")


def test_control_plane_openapi_documents_every_operation():
    from app.control_plane.api import app
    schema = app.openapi()
    assert schema["info"]["title"].startswith("Financial Services RAG Governance")
    for path, ops in schema["paths"].items():
        for method, op in ops.items():
            assert op.get("summary"), (method, path)
            assert op.get("tags"), (method, path)
            assert op.get("responses"), (method, path)
    assert "/v1/audit/packs" in schema["paths"] and "/v1/posture" in schema["paths"]


def test_data_plane_openapi_documents_the_question_path():
    from app.data_plane.api import app
    schema = app.openapi()
    assert "/v1/ask" in schema["paths"]
    post = schema["paths"]["/v1/ask"]["post"]
    assert post["summary"] and post["description"] and "403" in post["responses"]
    for path, ops in schema["paths"].items():
        for method, op in ops.items():
            assert op.get("summary"), (method, path)
