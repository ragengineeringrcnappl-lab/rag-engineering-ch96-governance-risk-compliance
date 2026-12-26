"""Data-integrity checks on the synthetic fixtures. They keep the seed data consistent with the rules."""

import json

from app.governance.rules import required_controls_for, REASSESSMENT_MAP
from tests.helpers import CATALOGUE, CATALOGUE_BY_ID, FIXTURES, load


def test_catalogue_has_ten_controls_with_all_required_fields():
    assert len(CATALOGUE) == 10
    for c in CATALOGUE:
        for key in ("owner_role", "objective", "test_procedure", "frequency", "evidence_type", "validity_days", "escalation_route"):
            assert c.get(key), (c["control_id"], key)


def test_seed_evidence_matches_catalogue_type_and_control_exists():
    for e in load("evidence_seed.json")["evidence"]:
        spec = CATALOGUE_BY_ID[e["control_id"]]
        assert e["evidence_type"] == spec["evidence_type"], e["evidence_id"]


def test_live_product_has_passing_fresh_reviewed_evidence_for_every_required_control():
    products = {p["product_id"]: p for p in load("products_seed.json")["products"]}
    evidence = load("evidence_seed.json")["evidence"]
    live = products["invops-assistant"]
    assert live["lifecycle_state"] == "live"
    required = required_controls_for(live["criticality"], CATALOGUE)
    for control_id in required:
        rows = [e for e in evidence if e["product_id"] == "invops-assistant" and e["control_id"] == control_id]
        assert rows, control_id
        latest = rows[0]
        assert latest["result"] == "pass", control_id
        assert latest["reviewer"] != latest["collected_by"], control_id
        assert latest["days_ago"] <= CATALOGUE_BY_ID[control_id]["validity_days"], control_id


def test_evidence_ids_are_unique_and_reviewers_hold_review_roles():
    identities = {i["user_id"]: i for i in load("identities.json")["identities"]}
    ids = [e["evidence_id"] for e in load("evidence_seed.json")["evidence"]]
    assert len(ids) == len(set(ids))
    for e in load("evidence_seed.json")["evidence"]:
        if e.get("reviewer"):
            roles = set(identities[e["reviewer"]]["roles"])
            assert roles & {"control_owner", "risk_approver"}, e["evidence_id"]


def test_material_risks_have_owner_treatment_and_review_date():
    for product in load("products_seed.json")["products"]:
        for risk in product.get("risks", []):
            assert risk["owner_id"] and risk["treatment"] and risk["due_date"], risk["risk_id"]
            assert set(risk.get("controls", [])) <= set(CATALOGUE_BY_ID), risk["risk_id"]


def test_corpus_sources_are_synthetic_unique_and_classified():
    sources = load("policy_corpus.json")["sources"]
    ids = [s["source_id"] for s in sources]
    assert len(ids) == len(set(ids))
    assert {s["classification"] for s in sources} <= {"public", "internal", "restricted"}
    assert all("synthetic" in s["title"].lower() for s in sources)


def test_products_only_reference_known_sources():
    sources = {s["source_id"] for s in load("policy_corpus.json")["sources"]}
    for product in load("products_seed.json")["products"]:
        assert set(product["approved_sources"]) <= sources


def test_evaluation_queries_reference_known_users_and_products():
    identities = {i["user_id"] for i in load("identities.json")["identities"]}
    products = {p["product_id"] for p in load("products_seed.json")["products"]} | {"no-such-product"}
    queries = load("eval_queries.json")["queries"]
    assert len(queries) >= 12
    for q in queries:
        assert q["user"] in identities and q["product"] in products, q["id"]


def test_reassessment_map_covers_every_change_type_in_the_catalogue():
    assert set(REASSESSMENT_MAP) == {"model", "prompt", "retriever", "index", "corpus", "access_policy"}


def test_json_fixtures_parse():
    for path in FIXTURES.glob("*.json"):
        json.loads(path.read_text(encoding="utf-8"))
