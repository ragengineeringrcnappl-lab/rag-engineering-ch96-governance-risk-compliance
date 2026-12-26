"""Append-only, hash-chained audit trail.

* The database trigger in db/schema.sql rejects UPDATE and DELETE.
* Each row stores row_hash = SHA-256(prev_hash + canonical row). Editing or removing a row
  anywhere breaks the chain, and `verify_chain` reports where.
* Restricted payloads are redacted before storage (question text, passages, tokens). Only a
  SHA-256 of a question is kept, so the trail itself cannot leak restricted material.
"""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from typing import Any

from psycopg.types.json import Jsonb

GENESIS = "GENESIS"
REDACT_KEYS = frozenset({"question", "answer", "passages", "content", "token", "password", "secret", "payload"})
_CHAIN_LOCK_KEY = 961096


def redact(value: Any) -> Any:
    """Remove restricted keys at any depth. Returns a new structure; the input is not modified."""
    if isinstance(value, dict):
        return {k: redact(v) for k, v in value.items() if k.lower() not in REDACT_KEYS}
    if isinstance(value, list):
        return [redact(v) for v in value]
    return value


def utc_iso(value: datetime) -> str:
    """ISO-8601 in UTC, so a value hashed at write time and read back from the database matches."""
    return value.astimezone(timezone.utc).isoformat()


def _default(value: Any) -> str:
    if isinstance(value, datetime):
        return utc_iso(value)
    return str(value)


def canonical(payload: Any) -> bytes:
    return json.dumps(payload, sort_keys=True, separators=(",", ":"), default=_default).encode("utf-8")


def row_hash(prev_hash: str, row: dict) -> str:
    fields = {
        "event_time": row["event_time"],
        "request_id": row["request_id"],
        "actor_id": row.get("actor_id"),
        "actor_roles": sorted(row.get("actor_roles") or []),
        "service": row["service"],
        "action": row["action"],
        "resource": row["resource"],
        "decision": row["decision"],
        "reason_code": row.get("reason_code"),
        "product_id": row.get("product_id"),
        "question_sha256": row.get("question_sha256"),
        "detail": row.get("detail") or {},
    }
    return hashlib.sha256((prev_hash + "|").encode("utf-8") + canonical(fields)).hexdigest()


def verify_chain(rows: list[dict]) -> dict:
    """Recompute the chain over rows ordered by id. Returns ok flag, count and the first broken id."""
    prev = GENESIS
    for position, row in enumerate(rows, start=1):
        if row["prev_hash"] != prev or row_hash(prev, row) != row["row_hash"]:
            return {"ok": False, "checked": position, "broken_at_id": row["id"]}
        prev = row["row_hash"]
    return {"ok": True, "checked": len(rows), "broken_at_id": None, "head": prev}


class AuditStore:
    def __init__(self, pool):
        self.pool = pool

    def record(
        self,
        *,
        request_id: str,
        service: str,
        action: str,
        resource: str,
        decision: str,
        actor_id: str | None = None,
        actor_roles: list[str] | None = None,
        reason_code: str | None = None,
        product_id: str | None = None,
        question: str | None = None,
        detail: dict | None = None,
        redact_detail: bool = True,
    ) -> dict:
        question_hash = hashlib.sha256(question.encode("utf-8")).hexdigest() if question else None
        clean = redact(detail or {}) if redact_detail else (detail or {})
        row = {
            "event_time": utc_iso(datetime.now(timezone.utc)),
            "request_id": request_id,
            "actor_id": actor_id,
            "actor_roles": list(actor_roles or []),
            "service": service,
            "action": action,
            "resource": resource,
            "decision": decision,
            "reason_code": reason_code,
            "product_id": product_id,
            "question_sha256": question_hash,
            "detail": clean,
        }
        with self.pool.connection() as conn:
            with conn.transaction():
                conn.execute("SELECT pg_advisory_xact_lock(%s)", (_CHAIN_LOCK_KEY,))
                head = conn.execute("SELECT row_hash FROM audit.events ORDER BY id DESC LIMIT 1").fetchone()
                prev = head["row_hash"] if head else GENESIS
                digest = row_hash(prev, row)
                inserted = conn.execute(
                    """INSERT INTO audit.events
                       (event_time, request_id, actor_id, actor_roles, service, action, resource, decision,
                        reason_code, product_id, question_sha256, detail, prev_hash, row_hash)
                       VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                       RETURNING id""",
                    (
                        row["event_time"], request_id, actor_id, row["actor_roles"], service, action, resource,
                        decision, reason_code, product_id, question_hash, Jsonb(clean), prev, digest,
                    ),
                ).fetchone()
        return {"id": inserted["id"], "row_hash": digest, "prev_hash": prev}

    def list_events(self, limit: int = 100, product_id: str | None = None) -> list[dict]:
        with self.pool.connection() as conn:
            if product_id:
                rows = conn.execute(
                    "SELECT * FROM audit.events WHERE product_id = %s ORDER BY id DESC LIMIT %s", (product_id, limit)
                ).fetchall()
            else:
                rows = conn.execute("SELECT * FROM audit.events ORDER BY id DESC LIMIT %s", (limit,)).fetchall()
        for row in rows:
            row["event_time"] = utc_iso(row["event_time"])
        return rows

    def all_events_upto(self, max_id: int) -> list[dict]:
        with self.pool.connection() as conn:
            rows = conn.execute("SELECT * FROM audit.events WHERE id <= %s ORDER BY id", (max_id,)).fetchall()
        for row in rows:
            row["event_time"] = utc_iso(row["event_time"])
        return rows

    def verify(self) -> dict:
        with self.pool.connection() as conn:
            rows = conn.execute("SELECT * FROM audit.events ORDER BY id").fetchall()
        for row in rows:
            row["event_time"] = utc_iso(row["event_time"])
        return verify_chain(rows)
