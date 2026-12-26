# ADR-001: Governance architecture for the RAG workbench

Status: Accepted (demo scope)
Date: 2026-12-26

## Context

The assistant answers questions from policy documents. Before a product's assistant can answer, the organisation
needs evidence that its risks are owned, its controls are tested, exceptions are time-boxed and approved by someone
other than the requester, and every decision can be reconstructed later. Auditors must be able to verify that the
audit trail has not been edited.

Two baseline options were considered:

1. **Baseline (PRD-style): separate governance service with its own copy of product state.** The data plane calls
   the control plane over HTTP for every question to learn whether a product is live. This keeps services loosely
   coupled but adds a network hop per question, a cache-staleness risk (a product could be revoked and still answer
   until the cache expires), and a second source of truth for lifecycle state.
2. **Shared database, two services, one gate function.** Both services connect to the same PostgreSQL database
   (schemas `gov`, `audit`, `data`). The production gate is one pure function (`governance/gate.py`) that both
   services call on the same facts read from the database.

## Decision

Choose option 2.

- The gate is evaluated at question time from current facts, so revocation takes effect on the next question.
- The gate is a pure function fed by `gate_facts`, which makes it unit-testable without a database.
- `governed()` (`governance/core.py`) is the single place that writes audit rows, for allow and deny alike.
- Audit is append-only in PostgreSQL: a trigger rejects UPDATE and DELETE, and each row carries `prev_hash` and
  `row_hash`. `verify_chain` recomputes the chain. Restricted fields are redacted before hashing so that the chain
  can be verified without exposing them.
- Evidence artifacts are content-addressed and immutable, so an evidence record's hash remains valid over time.
- Evidence packs are canonical JSON with SHA-256 and record `as_of` and `max_audit_id`. Re-running the pack for the
  same inputs must give the same hash (checked by the live test and the evaluation).
- Agents are one module per responsibility. Each agent is a thin function over the governance core, which keeps
  rules out of HTTP handlers.
- The question path is a LangGraph `StateGraph`. A refusal at the identity or gate step short-circuits to audit, so
  a refused question still leaves a record.

## Consequences

Positive:
- One source of truth for lifecycle state; no stale-cache window in the gate.
- Audit and gate behaviour are testable as pure logic plus a small live suite.
- Auditors can verify the chain and reproduce packs independently.

Negative:
- Both services depend on the same schema. A schema change needs a coordinated migration (the `migrate` service
  runs first in Compose).
- Shared database coupling limits independent scaling of the two planes. Acceptable at this scale.
- The HMAC bearer tokens are a demo identity mechanism. Production would use the enterprise identity provider and
  short-lived tokens with rotation.
- Hash chaining detects tampering after the fact; it does not prevent a database superuser from rewriting the table.
  Production needs an external anchor (for example periodic head hashes written to WORM storage).

## Alternatives not chosen

- Event-sourced governance with a message bus: stronger replay, but more moving parts than the workbench needs.
- Gate as a sidecar or policy engine (OPA): good for enforcement at scale; the rules here are small and benefit from
  being readable in Python next to the tests.
