import pytest

from app.config import DEV_SECRET_MARKER, Settings, load_settings
from app.feature_flags import DEFAULT_FLAGS, load_flags


def _settings(**overrides):
    base = dict(service_name="s", environment="development", database_url="x", identity_secret=DEV_SECRET_MARKER,
                service_secret=DEV_SECRET_MARKER, token_ttl_seconds=60, embedding_model_id="local-hash-1536",
                embedding_dimensions=1536, corpus_path="c", identity_fixture_path="i", catalogue_path="k",
                products_fixture_path="p", evidence_fixture_path="e", ingest_on_start=False, seed_on_start=True,
                demo_identity_enabled=True)
    base.update(overrides)
    return Settings(**base)


def test_development_accepts_dev_secrets():
    _settings().validate()


def test_production_refuses_dev_secret_marker():
    with pytest.raises(RuntimeError, match="IDENTITY_SECRET"):
        _settings(environment="production", demo_identity_enabled=False).validate()


def test_production_refuses_short_secret():
    with pytest.raises(RuntimeError, match="SERVICE_SECRET"):
        _settings(environment="production", identity_secret="x" * 40, service_secret="short",
                  demo_identity_enabled=False).validate()


def test_production_refuses_demo_identities():
    with pytest.raises(RuntimeError, match="DEMO_IDENTITY_ENABLED"):
        _settings(environment="production", identity_secret="x" * 40, service_secret="y" * 40).validate()


def test_load_settings_reads_environment(monkeypatch):
    monkeypatch.setenv("TOKEN_TTL_SECONDS", "120")
    monkeypatch.setenv("INGEST_ON_START", "yes")
    monkeypatch.setenv("SEED_ON_START", "false")
    settings = load_settings()
    assert settings.token_ttl_seconds == 120
    assert settings.ingest_on_start is True
    assert settings.seed_on_start is False


def test_feature_flags_defaults_and_overrides():
    assert load_flags({}) == DEFAULT_FLAGS
    flags = load_flags({"FF_AZURE_CHAT_ENABLED": "true", "FF_ENFORCE_PRODUCTION_GATE": "0"})
    assert flags["azure_chat_enabled"] is True
    assert flags["enforce_production_gate"] is False
    assert flags["azure_embeddings_enabled"] is False
