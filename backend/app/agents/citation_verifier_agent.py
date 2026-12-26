"""Data-plane Agent 5 - Citation verifier. Defence in depth: keeps only passages whose source is approved
for the product and readable by the caller, and returns the citation list the answer may use.
An answer that cites a source outside the product's approved lineage is withheld.
"""

from __future__ import annotations

import re

from app.agents.retrieval_agent import allowed_classifications

_CITE = re.compile(r"\[(\d+)\]")


def run(state: dict, deps) -> dict:
    product = state["product"]
    approved = set(product["approved_sources"])
    classes = set(allowed_classifications((state.get("claims") or {}).get("clearance", "public")))
    passages = state.get("passages", [])
    kept = [p for p in passages if p["source_id"] in approved and p["classification"] in classes]
    citations = [
        {"source_id": p["source_id"], "title": p["title"], "classification": p["classification"],
         "chunk_index": p["chunk_index"], "score": p["score"]}
        for p in kept
    ]
    answer = state.get("answer")
    if answer:
        cited = {int(n) for n in _CITE.findall(answer)}
        if any(n < 1 or n > len(kept) for n in cited):
            return {"citations": [], "answer": None, "allowed": False, "reason_code": "CITATION_OUT_OF_SCOPE"}
    if answer and not kept:
        return {"citations": [], "answer": None, "allowed": False, "reason_code": "CITATION_OUT_OF_SCOPE"}
    return {"citations": citations, "passages": kept}
