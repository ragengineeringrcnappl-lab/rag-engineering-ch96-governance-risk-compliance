"""Data-plane agents and the LangGraph routing, tested with stubs so no database is needed."""

import asyncio
from contextlib import contextmanager
from types import SimpleNamespace

from app.agents import citation_verifier_agent, gate_agent, identity_agent, retrieval_agent
from app.governance import repository
from app.governance.gate import GateResult
from app.workflows.query_graph import _continue_if_allowed, build_query_graph
from app.security.tokens import issue_token
from tests.helpers import NOW

SECRET = "unit-test-secret-of-sufficient-length-0123456789"


class _Pool:
    @contextmanager
    def connection(self):
        yield None


def _deps(**flags):
    base = {"enforce_production_gate": True}
    base.update(flags)
    return SimpleNamespace(pool=_Pool(), flags=base, settings=SimpleNamespace(identity_secret=SECRET))


def _facts(passed=True, lifecycle="live", owner="prod-lin", cohort="investment_operations"):
    product = {"product_id": "invops-assistant", "owner": owner, "user_cohort": cohort, "lifecycle_state": lifecycle,
               "approved_sources": ["src-trade-ops-procedures"], "criticality": "high"}
    gate = GateResult(passed=passed, checks=[], blockers=[] if passed else ["CTL-DATA-02: missing"])
    return {"product": product, "gate": gate}


def _state(cohort_roles=(), cohorts=("investment_operations",), clearance="internal"):
    return {"product_id": "invops-assistant", "question": "q?",
            "claims": {"sub": "analyst-hale", "roles": list(cohort_roles), "cohorts": list(cohorts), "clearance": clearance}}


def test_identity_refuses_missing_and_forged_tokens():
    assert identity_agent.run({"token": ""}, _deps())["reason_code"] == "UNAUTHENTICATED"
    assert identity_agent.run({"token": "a.b"}, _deps())["allowed"] is False


def test_identity_accepts_a_valid_token_and_exposes_claims():
    token = issue_token({"sub": "analyst-hale", "roles": [], "cohorts": ["investment_operations"], "clearance": "internal"}, SECRET, 60)
    out = identity_agent.run({"token": token}, _deps())
    assert out["allowed"] is True and out["claims"]["sub"] == "analyst-hale"


def test_gate_agent_refuses_unknown_product_outsiders_and_non_live_products(monkeypatch):
    monkeypatch.setattr(repository, "gate_facts", lambda conn, pid: None)
    assert gate_agent.run(_state(), _deps())["reason_code"] == "PRODUCT_NOT_FOUND"
    monkeypatch.setattr(repository, "gate_facts", lambda conn, pid: _facts())
    assert gate_agent.run(_state(cohorts=("wealth_management",)), _deps())["reason_code"] == "NOT_COHORT"
    monkeypatch.setattr(repository, "gate_facts", lambda conn, pid: _facts(lifecycle="evidence_pending"))
    assert gate_agent.run(_state(), _deps())["reason_code"] == "PRODUCT_NOT_LIVE"


def test_gate_agent_blocks_on_gate_failure_and_allows_when_it_passes(monkeypatch):
    monkeypatch.setattr(repository, "gate_facts", lambda conn, pid: _facts(passed=False))
    blocked = gate_agent.run(_state(), _deps())
    assert blocked["reason_code"] == "GATE_BLOCKED" and blocked["gate"]["passed"] is False
    assert gate_agent.run(_state(), _deps(enforce_production_gate=False))["allowed"] is True
    monkeypatch.setattr(repository, "gate_facts", lambda conn, pid: _facts(passed=True))
    assert gate_agent.run(_state(), _deps())["reason_code"] == "ALLOWED"


def test_retrieval_refuses_when_the_caller_has_no_readable_classification():
    assert retrieval_agent.allowed_classifications("internal") == ["public", "internal"]
    assert retrieval_agent.allowed_classifications("restricted") == ["public", "internal", "restricted"]
    assert retrieval_agent.allowed_classifications("nobody") == []


def test_citation_verifier_drops_sources_outside_lineage_or_clearance():
    product = {"approved_sources": ["src-trade-ops-procedures"]}
    passages = [
        {"source_id": "src-trade-ops-procedures", "title": "T", "classification": "internal", "chunk_index": 0, "score": 0.9, "content": "x"},
        {"source_id": "src-restricted-mrm-findings", "title": "R", "classification": "restricted", "chunk_index": 0, "score": 0.8, "content": "y"},
        {"source_id": "src-other", "title": "O", "classification": "public", "chunk_index": 0, "score": 0.7, "content": "z"},
    ]
    out = citation_verifier_agent.run({"product": product, "claims": {"clearance": "internal"}, "passages": passages,
                                       "answer": "Cut-off is 15:30 [1]."}, _deps())
    assert [c["source_id"] for c in out["citations"]] == ["src-trade-ops-procedures"]
    assert "answer" not in out                 # the verifier keeps the answer already in state when it passes


def test_citation_verifier_withholds_answers_that_cite_outside_the_kept_set():
    product = {"approved_sources": ["src-trade-ops-procedures"]}
    passages = [{"source_id": "src-trade-ops-procedures", "title": "T", "classification": "internal", "chunk_index": 0, "score": 0.9, "content": "x"}]
    out = citation_verifier_agent.run({"product": product, "claims": {"clearance": "internal"}, "passages": passages,
                                       "answer": "Something [2]."}, _deps())
    assert out["allowed"] is False and out["reason_code"] == "CITATION_OUT_OF_SCOPE" and out["answer"] is None


def test_routing_short_circuits_refusals_to_audit():
    route = _continue_if_allowed("gate")
    assert route({"allowed": True}) == "gate"
    assert route({"allowed": False}) == "audit"
    assert route({}) == "audit"


def test_compiled_graph_has_the_governed_path_nodes():
    graph = build_query_graph(None)
    nodes = set(graph.get_graph().nodes)
    assert {"identity", "gate", "retrieval", "generation", "verification", "audit"} <= nodes


def test_async_generation_path_is_awaitable():
    from app.agents import generation_agent
    deps = SimpleNamespace(answerer=SimpleNamespace(model_id="extractive-local",
                                                    answer=lambda q, p, m: asyncio.sleep(0, result="ok [1]")))
    out = asyncio.run(generation_agent.run({"question": "q", "passages": [{"content": "ok"}]}, deps))
    assert out["answer"] == "ok [1]"
    assert asyncio.run(generation_agent.run({"question": "q", "passages": []}, deps))["answer"] is None
