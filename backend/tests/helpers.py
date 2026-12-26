"""Shared fixtures for the unit tests. Pure data only: no database and no network."""

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

FIXTURES = Path(__file__).resolve().parents[1] / "data" / "fixtures"
NOW = datetime(2026, 12, 26, 12, 0, tzinfo=timezone.utc)


def load(name: str):
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


CATALOGUE = load("control_catalogue.json")["controls"]
CATALOGUE_BY_ID = {c["control_id"]: c for c in CATALOGUE}


def control_spec(control_id: str, validity_days: int | None = None) -> dict:
    spec = dict(CATALOGUE_BY_ID[control_id])
    if validity_days is not None:
        spec["validity_days"] = validity_days
    return spec


def evidence(control_id: str, *, result="pass", days_ago=1, collected_by="prod-lin", reviewer="ctl-owen",
             superseded=False, evidence_id=None, now=NOW) -> dict:
    return {
        "evidence_id": evidence_id or f"EV-{control_id}-{days_ago}",
        "control_id": control_id,
        "result": result,
        "collected_at": now - timedelta(days=days_ago),
        "collected_by": collected_by,
        "reviewer": reviewer,
        "superseded": superseded,
    }


def product(**overrides) -> dict:
    base = {"product_id": "invops-assistant", "owner": "prod-lin", "criticality": "high", "lifecycle_state": "live"}
    base.update(overrides)
    return base
