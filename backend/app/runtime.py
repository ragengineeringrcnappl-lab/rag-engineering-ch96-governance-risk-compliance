"""Dependency container shared by the control plane and the data plane. Built once at startup."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass
class Deps:
    service: str
    settings: Any
    flags: dict[str, bool]
    pool: Any
    audit: Any
    identities: dict[str, dict] = field(default_factory=dict)
    embedder: Any = None
    answerer: Any = None
    embedding_model: str = "local-hash-1536"
