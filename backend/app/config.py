"""Runtime configuration, loaded from environment variables (12-factor style).

Every secret has a development default so `docker compose up` works out of the box.
`validate()` refuses those defaults when ENVIRONMENT=production.
"""

from __future__ import annotations

import os
from dataclasses import dataclass

DEV_SECRET_MARKER = "change-me"


def _env_bool(name: str, default: bool) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


@dataclass(frozen=True)
class Settings:
    service_name: str
    environment: str
    database_url: str
    identity_secret: str
    service_secret: str
    token_ttl_seconds: int
    embedding_model_id: str
    embedding_dimensions: int
    corpus_path: str
    identity_fixture_path: str
    catalogue_path: str
    products_fixture_path: str
    evidence_fixture_path: str
    ingest_on_start: bool
    seed_on_start: bool
    demo_identity_enabled: bool

    def validate(self) -> None:
        if self.environment != "production":
            return
        for name, value in (("IDENTITY_SECRET", self.identity_secret), ("SERVICE_SECRET", self.service_secret)):
            if value == DEV_SECRET_MARKER or len(value) < 32:
                raise RuntimeError(f"{name} must be a strong secret (32+ chars) in production")
        if self.demo_identity_enabled:
            raise RuntimeError("DEMO_IDENTITY_ENABLED must be false in production")


def load_settings() -> Settings:
    settings = Settings(
        service_name=os.getenv("SERVICE_NAME", "data-plane"),
        environment=os.getenv("ENVIRONMENT", "development"),
        database_url=os.getenv("DATABASE_URL", "postgresql://gov:gov@localhost:5432/governance"),
        identity_secret=os.getenv("IDENTITY_SECRET", DEV_SECRET_MARKER),
        service_secret=os.getenv("SERVICE_SECRET", DEV_SECRET_MARKER),
        token_ttl_seconds=int(os.getenv("TOKEN_TTL_SECONDS", "3600")),
        embedding_model_id=os.getenv("EMBEDDING_MODEL_ID", "local-hash-1536"),
        embedding_dimensions=int(os.getenv("EMBEDDING_DIMENSIONS", "1536")),
        corpus_path=os.getenv("CORPUS_PATH", "/app/data/fixtures/policy_corpus.json"),
        identity_fixture_path=os.getenv("IDENTITY_FIXTURE_PATH", "/app/data/fixtures/identities.json"),
        catalogue_path=os.getenv("CATALOGUE_PATH", "/app/data/fixtures/control_catalogue.json"),
        products_fixture_path=os.getenv("PRODUCTS_FIXTURE_PATH", "/app/data/fixtures/products_seed.json"),
        evidence_fixture_path=os.getenv("EVIDENCE_FIXTURE_PATH", "/app/data/fixtures/evidence_seed.json"),
        ingest_on_start=_env_bool("INGEST_ON_START", False),
        seed_on_start=_env_bool("SEED_ON_START", True),
        demo_identity_enabled=_env_bool("DEMO_IDENTITY_ENABLED", True),
    )
    settings.validate()
    return settings
