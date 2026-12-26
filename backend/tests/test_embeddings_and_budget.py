import asyncio
import math

import pytest

from app.config import Settings
from app.feature_flags import DEFAULT_FLAGS
from app.ingestion.chunking import CHUNK_OVERLAP, CHUNK_SIZE, chunk_text
from app.ingestion.pipeline import content_sha256, vector_literal
from app.llm.answerer import ExtractiveAnswerer, build_answerer
from app.llm.budget import approx_tokens, estimate_cost, fit_context, truncate_to_tokens
from app.llm.embeddings import HashingEmbeddings, build_embedder


def _settings(**kw):
    base = dict(service_name="d", environment="development", database_url="x", identity_secret="a", service_secret="b",
                token_ttl_seconds=60, embedding_model_id="local-hash-1536", embedding_dimensions=1536, corpus_path="c",
                identity_fixture_path="i", catalogue_path="k", products_fixture_path="p", evidence_fixture_path="e",
                ingest_on_start=False, seed_on_start=False, demo_identity_enabled=True)
    base.update(kw)
    return Settings(**base)


def test_hashing_embeddings_are_fixed_width_unit_length_and_deterministic():
    emb = HashingEmbeddings(1536)
    v = emb.embed_query("Trade settlement cut-off at 15:30")
    assert len(v) == 1536
    assert math.isclose(math.sqrt(sum(x * x for x in v)), 1.0, rel_tol=1e-9)
    assert v == emb.embed_query("Trade settlement cut-off at 15:30")


def test_hashing_embeddings_separate_unrelated_text_and_zero_out_empty_text():
    emb = HashingEmbeddings(256)
    a, b = emb.embed_query("settlement breaks escalate"), emb.embed_query("retail complaints acknowledgement")
    overlap = sum(x * y for x, y in zip(a, b))
    same = sum(x * x for x in a)
    assert overlap < same
    assert all(x == 0 for x in emb.embed_query("!!!"))


def test_embedder_factory_uses_offline_hashing_when_flag_is_off():
    assert isinstance(build_embedder(_settings(), dict(DEFAULT_FLAGS)), HashingEmbeddings)


def test_azure_embeddings_flag_without_credentials_fails_fast(monkeypatch):
    monkeypatch.delenv("AZURE_OPENAI_ENDPOINT", raising=False)
    monkeypatch.delenv("AZURE_OPENAI_API_KEY", raising=False)
    flags = {**DEFAULT_FLAGS, "azure_embeddings_enabled": True}
    with pytest.raises(RuntimeError, match="AZURE_OPENAI_ENDPOINT"):
        build_embedder(_settings(embedding_model_id="text-embedding-3-large"), flags)


def test_azure_embeddings_require_the_named_model(monkeypatch):
    monkeypatch.setenv("AZURE_OPENAI_ENDPOINT", "https://example.invalid")
    monkeypatch.setenv("AZURE_OPENAI_API_KEY", "not-a-real-key")
    flags = {**DEFAULT_FLAGS, "azure_embeddings_enabled": True}
    with pytest.raises(RuntimeError, match="EMBEDDING_MODEL_ID"):
        build_embedder(_settings(embedding_model_id="local-hash-1536"), flags)


def test_chunks_respect_size_and_have_no_blank_pieces():
    text = " ".join(f"Sentence number {i} explains a governance rule." for i in range(200))
    chunks = chunk_text(text)
    assert len(chunks) > 1
    assert all(c and c == c.strip() for c in chunks)
    assert all(len(c) <= CHUNK_SIZE + CHUNK_OVERLAP for c in chunks)


def test_empty_and_tiny_texts_chunk_correctly():
    assert chunk_text("   ") == []
    assert chunk_text("Short policy line.") == ["Short policy line."]


def test_vector_literal_and_content_hash_are_stable():
    assert vector_literal([0.5, -0.25]) == "[0.50000000,-0.25000000]"
    assert content_sha256("abc") == "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"


def test_token_estimates_and_truncation():
    assert approx_tokens("one two three") == int(3 * 1.3)
    assert approx_tokens("") == 1
    assert len(truncate_to_tokens(" ".join(["w"] * 100), 26).split()) == 20


def test_fit_context_keeps_rank_order_and_truncates_a_single_oversized_passage():
    passages = [{"content": "a " * 30, "title": "1"}, {"content": "b " * 30, "title": "2"}, {"content": "c " * 30, "title": "3"}]
    kept = fit_context(passages, 60)          # each passage costs 39 tokens, so only the first fits
    assert [p["title"] for p in kept] == ["1"]
    assert fit_context([{"content": "x " * 500, "title": "big"}], 40)[0]["content"]
    assert fit_context([], 40) == []


def test_cost_estimate_rounds_per_thousand_token_prices():
    assert estimate_cost(2000, 500, 0.00015, 0.0006) == round(2 * 0.00015 + 0.5 * 0.0006, 6)


def test_extractive_answerer_cites_the_best_sentence_and_refuses_without_sources():
    answerer = ExtractiveAnswerer()
    passages = [{"content": "Unmatched trades above tolerance are escalated within one hour. Lunch is at noon."}]
    text = asyncio.run(answerer.answer("How fast are unmatched trades escalated?", passages, 100))
    assert text.endswith("[1]") and "escalated" in text and "Lunch" not in text
    assert asyncio.run(answerer.answer("anything", [], 100)) == ""


def test_default_answerer_is_offline():
    assert build_answerer(dict(DEFAULT_FLAGS)).model_id == "extractive-local"


def test_extractive_answerer_withholds_an_answer_with_no_shared_terms():
    answerer = ExtractiveAnswerer()
    passages = [{"content": "Unmatched trades above tolerance are escalated within one hour."}]
    assert asyncio.run(answerer.answer("What is the weather in Lisbon tomorrow?", passages, 100)) == ""
