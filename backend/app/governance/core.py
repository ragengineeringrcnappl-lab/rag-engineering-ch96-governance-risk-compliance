"""Shared types for the governance agents: the authenticated actor, the error type that maps to HTTP,
and the `governed` context manager that writes an audit row for every allowed AND denied action.
"""

from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass, field
from typing import Iterator

from app.security.rbac import has_permission


@dataclass(frozen=True)
class Actor:
    user_id: str
    roles: tuple[str, ...]
    cohorts: tuple[str, ...] = ()
    domain: str = ""
    clearance: str = "internal"

    @classmethod
    def from_claims(cls, claims: dict) -> "Actor":
        return cls(
            user_id=claims["sub"],
            roles=tuple(claims.get("roles", [])),
            cohorts=tuple(claims.get("cohorts", [])),
            domain=claims.get("domain", ""),
            clearance=claims.get("clearance", "internal"),
        )

    def can(self, permission: str) -> bool:
        return has_permission(self.roles, permission)


class GovError(Exception):
    """A governed action was refused. `status` is the HTTP status, `reason_code` is stable for clients."""

    def __init__(self, status: int, reason_code: str, detail: str):
        super().__init__(detail)
        self.status = status
        self.reason_code = reason_code
        self.detail = detail


def require(actor: Actor, permission: str) -> None:
    if not actor.can(permission):
        raise GovError(403, "PERMISSION_DENIED", f"role set does not grant '{permission}'")


@dataclass
class Outcome:
    """Mutable bag an agent fills in on success; its contents go into the audit detail."""

    detail: dict = field(default_factory=dict)


@contextmanager
def governed(audit, *, request_id: str, service: str, actor: Actor | None, action: str, resource: str,
             product_id: str | None = None) -> Iterator[Outcome]:
    """Run one governed action. Success writes an `allow` row; a GovError writes a `deny` row and re-raises.

    Denials are evidence too: the audit trail shows that a self-approval was attempted and refused.
    """
    outcome = Outcome()
    roles = list(actor.roles) if actor else []
    user = actor.user_id if actor else None
    try:
        yield outcome
    except GovError as exc:
        audit.record(request_id=request_id, service=service, action=action, resource=resource, decision="deny",
                     actor_id=user, actor_roles=roles, reason_code=exc.reason_code, product_id=product_id,
                     detail={**outcome.detail, "error": exc.detail})
        raise
    audit.record(request_id=request_id, service=service, action=action, resource=resource, decision="allow",
                 actor_id=user, actor_roles=roles, reason_code="ALLOWED", product_id=product_id, detail=outcome.detail)
