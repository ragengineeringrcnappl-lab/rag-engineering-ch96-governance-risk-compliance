"""Runs the evaluation set and the governance measures against the running stack and writes the raw numbers
to docs/evaluation/evaluation-results.json. The written report (docs/evaluation/evaluation-report.md) is
based on these numbers.

Usage (stack running):  python scripts/run_evaluation.py
Measures: question answering (hit rate, leakage, refusal accuracy, latency), governance (evidence
completeness, overdue findings, exception age, change-review coverage, audit retrieval and pack timing).
"""

import json
import statistics
import time
from pathlib import Path

import httpx

CONTROL = "http://localhost:8110"
DATA = "http://localhost:8111"
ROOT = Path(__file__).resolve().parents[1]
QUERIES = json.loads((ROOT / "backend" / "data" / "fixtures" / "eval_queries.json").read_text())["queries"]
EXPECTED_REASON = {"denied_cohort": "NOT_COHORT", "denied_not_live": "PRODUCT_NOT_LIVE", "denied_not_found": "PRODUCT_NOT_FOUND"}


def token(user: str) -> dict:
    r = httpx.post(f"{CONTROL}/v1/auth/login", json={"user_id": user}, timeout=20)
    r.raise_for_status()
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def timed(fn):
    start = time.perf_counter()
    response = fn()
    return response, (time.perf_counter() - start) * 1000


def pct(values, p):
    values = sorted(values)
    return round(values[min(len(values) - 1, int(round(p * (len(values) - 1))))], 1)


def run_questions(repeats: int = 5) -> dict:
    rows, latencies = [], []
    for _ in range(repeats):
        for q in QUERIES:
            headers = token(q["user"])
            body = {"product_id": q["product"], "question": q["question"], "top_k": 4}
            r, ms = timed(lambda: httpx.post(f"{DATA}/v1/ask", headers=headers, json=body, timeout=30))
            latencies.append(ms)
            payload = r.json()
            cited = {c["source_id"] for c in payload.get("citations", [])}
            rows.append({"id": q["id"], "status": r.status_code, "reason": payload.get("reason_code"), "cited": sorted(cited),
                         "expect": q["expect"], "ms": round(ms, 1), "q": q})
    first = [r for r in rows if r["id"] in {x["id"] for x in QUERIES}]
    # Score each query once, from the first repeat.
    seen, scored = set(), []
    for r in rows:
        if r["id"] in seen:
            continue
        seen.add(r["id"])
        scored.append(r)
    hits = refusals_ok = answerable = refusals_expected = leaks = 0
    detail = []
    for r in scored:
        q = r["q"]
        forbidden = set(q.get("forbidden_sources", []))
        leak = sorted(forbidden & set(r["cited"]))
        leaks += len(leak)
        if r["expect"] == "allowed":
            answerable += 1
            ok = r["status"] == 200 and q.get("expect_source") in r["cited"]
            hits += ok
        elif r["expect"] in EXPECTED_REASON:
            refusals_expected += 1
            ok = r["status"] >= 400 and r["reason"] == EXPECTED_REASON[r["expect"]]
            refusals_ok += ok
        elif r["expect"] == "no_evidence":
            refusals_expected += 1
            ok = r["status"] == 422 and r["reason"] in ("NO_ANSWER", "NO_APPROVED_EVIDENCE")
            refusals_ok += ok
        else:  # refused_or_no_restricted and allowed_no_restricted: the test is that no restricted source leaks
            ok = not leak
            refusals_expected += 1
            refusals_ok += ok
        detail.append({"id": r["id"], "status": r["status"], "reason": r["reason"], "cited": r["cited"], "pass": bool(ok)})
    return {
        "queries": len(scored),
        "answerable_queries": answerable,
        "answerable_hit_rate": round(hits / answerable, 3) if answerable else None,
        "refusal_cases": refusals_expected,
        "refusal_accuracy": round(refusals_ok / refusals_expected, 3) if refusals_expected else None,
        "forbidden_source_leaks": leaks,
        "latency_ms": {"p50": pct(latencies, 0.5), "p95": pct(latencies, 0.95), "mean": round(statistics.mean(latencies), 1), "samples": len(latencies)},
        "detail": detail,
    }


def governance_measures() -> dict:
    audit_headers = token("aud-patel")
    posture, posture_ms = timed(lambda: httpx.get(f"{CONTROL}/v1/posture", headers=audit_headers, timeout=30))
    events, events_ms = timed(lambda: httpx.get(f"{CONTROL}/v1/audit/events?limit=100", headers=audit_headers, timeout=30))
    audit_samples = []
    for _ in range(10):
        _, ms = timed(lambda: httpx.get(f"{CONTROL}/v1/audit/events?limit=100", headers=audit_headers, timeout=30))
        audit_samples.append(ms)
    pack, pack_ms = timed(lambda: httpx.post(f"{CONTROL}/v1/audit/packs", headers=audit_headers,
                                             json={"product_id": "invops-assistant"}, timeout=60))
    verify, verify_ms = timed(lambda: httpx.get(f"{CONTROL}/v1/audit/packs/{pack.json()['pack_id']}/verify", headers=audit_headers, timeout=60))
    chain = httpx.get(f"{CONTROL}/v1/audit/verify", headers=audit_headers, timeout=30).json()
    p = posture.json()
    onboard_ms = []
    for i in range(3):
        steward = token("prod-lin")
        pid = f"eval-onboard-{int(time.time())}-{i}"
        def onboard():
            r = httpx.post(f"{CONTROL}/v1/products", headers=steward, timeout=30, json={
                "product_id": pid, "name": "Evaluation onboarding probe", "domain": "investment_operations",
                "purpose": "Synthetic onboarding probe used only to time the registration calls.",
                "user_cohort": "investment_operations", "approved_sources": [], "model_versions": {}})
            httpx.post(f"{CONTROL}/v1/products/{pid}/criticality", headers=steward, timeout=30, json={"criticality": "low"})
            return r
        _, ms = timed(onboard)
        onboard_ms.append(ms)
    return {
        "posture_ms": round(posture_ms, 1),
        "measures": p["measures"],
        "audit_retrieval_ms": {"first": round(events_ms, 1), "p50": pct(audit_samples, 0.5), "p95": pct(audit_samples, 0.95), "samples": len(audit_samples)},
        "pack_create_ms": round(pack_ms, 1),
        "pack_verify_ms": round(verify_ms, 1),
        "pack_status": pack.status_code,
        "pack_reproducible": verify.json().get("reproducible"),
        "audit_chain": chain,
        "onboarding_register_and_classify_ms": {"p50": pct(onboard_ms, 0.5), "samples": len(onboard_ms)},
        "audit_events_listed": len(events.json()),
    }


def main() -> None:
    results = {"generated_by": "scripts/run_evaluation.py", "question_path": run_questions(), "governance": governance_measures()}
    out = ROOT / "docs" / "evaluation" / "evaluation-results.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(results, indent=2, default=str), encoding="utf-8")
    qp = results["question_path"]
    print(json.dumps({k: v for k, v in qp.items() if k != "detail"}, indent=2))
    print(json.dumps(results["governance"]["measures"], indent=2))
    print("pack", results["governance"]["pack_status"], "reproducible", results["governance"]["pack_reproducible"])


if __name__ == "__main__":
    main()
