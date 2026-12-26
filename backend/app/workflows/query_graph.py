"""LangGraph workflow for one governed question:

    identity -> gate -> retrieval -> generation -> citation verification -> audit

Any step that sets allowed=False short-circuits to audit, so every question, answered or refused, leaves
one audit row (without the question text). Each node delegates to one agent module in app/agents/.
"""

from __future__ import annotations

from typing import Any, TypedDict

from langgraph.graph import END, StateGraph

from app.agents import audit_agent, citation_verifier_agent, gate_agent, generation_agent, identity_agent, retrieval_agent


class QueryState(TypedDict, total=False):
    request_id: str
    token: str
    product_id: str
    question: str
    top_k: int
    claims: dict[str, Any]
    product: dict[str, Any] | None
    gate: dict[str, Any] | None
    allowed: bool
    reason_code: str
    error: str
    passages: list[dict[str, Any]]
    citations: list[dict[str, Any]]
    answer: str | None
    model_id: str | None
    audited: bool
    audit_id: int


def _continue_if_allowed(next_node: str):
    def route(state: QueryState) -> str:
        return next_node if state.get("allowed") else "audit"

    return route


def build_query_graph(deps):
    async def identity(state: QueryState) -> dict:
        return identity_agent.run(state, deps)

    async def gate(state: QueryState) -> dict:
        return gate_agent.run(state, deps)

    async def retrieve(state: QueryState) -> dict:
        return retrieval_agent.run(state, deps)

    async def generate(state: QueryState) -> dict:
        return await generation_agent.run(state, deps)

    async def verify(state: QueryState) -> dict:
        return citation_verifier_agent.run(state, deps)

    async def audit(state: QueryState) -> dict:
        return audit_agent.run(state, deps)

    graph = StateGraph(QueryState)
    graph.add_node("identity", identity)
    graph.add_node("gate", gate)
    graph.add_node("retrieval", retrieve)
    graph.add_node("generation", generate)
    graph.add_node("verification", verify)
    graph.add_node("audit", audit)
    graph.set_entry_point("identity")
    graph.add_conditional_edges("identity", _continue_if_allowed("gate"), {"gate": "gate", "audit": "audit"})
    graph.add_conditional_edges("gate", _continue_if_allowed("retrieval"), {"retrieval": "retrieval", "audit": "audit"})
    graph.add_conditional_edges("retrieval", _continue_if_allowed("generation"), {"generation": "generation", "audit": "audit"})
    graph.add_edge("generation", "verification")
    graph.add_conditional_edges("verification", _continue_if_allowed("audit"), {"audit": "audit"})
    graph.add_edge("audit", END)
    return graph.compile()
