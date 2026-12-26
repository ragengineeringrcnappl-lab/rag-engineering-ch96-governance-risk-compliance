"""Data-plane Agent 1 - Identity. Verifies the bearer token issued by the control plane and turns it
into the claims every later step uses (roles, cohorts, domain, clearance). Fails closed.
"""

from __future__ import annotations

from app.security.tokens import TokenError, verify_token


def run(state: dict, deps) -> dict:
    token = state.get("token") or ""
    try:
        claims = verify_token(token, deps.settings.identity_secret)
    except TokenError as exc:
        return {"allowed": False, "reason_code": "UNAUTHENTICATED", "error": str(exc), "claims": {}}
    return {"claims": claims, "allowed": True, "reason_code": "ALLOWED"}
