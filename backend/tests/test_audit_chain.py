from app.audit.store import GENESIS, canonical, redact, row_hash, utc_iso, verify_chain
from datetime import datetime, timedelta, timezone


def _chain(n=3):
    rows, prev = [], GENESIS
    base = datetime(2026, 12, 26, tzinfo=timezone.utc)
    for i in range(n):
        row = {"event_time": utc_iso(base + timedelta(seconds=i)), "request_id": f"r{i}", "actor_id": "prod-lin",
               "actor_roles": ["product_owner"], "service": "control-plane", "action": "a", "resource": "x",
               "decision": "allow", "reason_code": "ALLOWED", "product_id": "invops-assistant",
               "question_sha256": None, "detail": {"n": i}}
        row["prev_hash"] = prev
        row["row_hash"] = row_hash(prev, row)
        rows.append(row)
        prev = row["row_hash"]
    for i, r in enumerate(rows, start=1):
        r["id"] = i
    return rows


def test_intact_chain_verifies_and_reports_head():
    result = verify_chain(_chain(4))
    assert result["ok"] is True and result["checked"] == 4 and result["head"]


def test_empty_chain_is_trivially_intact():
    assert verify_chain([]) == {"ok": True, "checked": 0, "broken_at_id": None, "head": "GENESIS"}


def test_edited_detail_breaks_the_chain_at_the_edited_row():
    rows = _chain(3)
    rows[1]["detail"] = {"n": 999}
    result = verify_chain(rows)
    assert result["ok"] is False and result["broken_at_id"] == 2


def test_deleted_row_breaks_the_link_to_the_next_row():
    rows = _chain(3)
    del rows[1]
    result = verify_chain(rows)
    assert result["ok"] is False and result["broken_at_id"] == 3


def test_changed_decision_is_detected():
    rows = _chain(2)
    rows[0]["decision"] = "deny"
    assert verify_chain(rows)["broken_at_id"] == 1


def test_redaction_removes_restricted_keys_at_every_depth_without_mutating_input():
    original = {"question": "q", "meta": {"passages": [{"content": "c", "rank": 1}], "token": "t"}, "keep": 2}
    cleaned = redact(original)
    assert cleaned == {"meta": {}, "keep": 2}           # passages and token are restricted keys at depth
    assert original["question"] == "q"


def test_canonical_form_is_key_order_independent_and_utc_normalised():
    a = canonical({"b": 1, "a": {"y": 2, "x": 3}})
    b = canonical({"a": {"x": 3, "y": 2}, "b": 1})
    assert a == b
    local = datetime(2026, 12, 26, 13, 0, tzinfo=timezone(timedelta(hours=1)))
    assert canonical({"t": local}) == canonical({"t": datetime(2026, 12, 26, 12, 0, tzinfo=timezone.utc)})


def test_utc_iso_matches_between_write_and_read():
    t = datetime(2026, 12, 26, 9, 30, 15, 123456, tzinfo=timezone.utc)
    assert utc_iso(t) == "2026-12-26T09:30:15.123456+00:00"
