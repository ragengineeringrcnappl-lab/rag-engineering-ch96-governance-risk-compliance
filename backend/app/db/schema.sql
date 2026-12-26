-- Chapter 96 schema. Idempotent: safe to run on every deploy (see app/db/migrate.py).
-- Schemas: gov (governance records), audit (hash-chained append-only trail), data (corpus and vectors).

CREATE EXTENSION IF NOT EXISTS vector;
CREATE SCHEMA IF NOT EXISTS gov;
CREATE SCHEMA IF NOT EXISTS audit;
CREATE SCHEMA IF NOT EXISTS data;

-- ---------- control catalogue --------------------------------------------
CREATE TABLE IF NOT EXISTS gov.controls (
    control_id       TEXT PRIMARY KEY,
    family           TEXT NOT NULL,
    title            TEXT NOT NULL,
    objective        TEXT NOT NULL,
    owner_role       TEXT NOT NULL,
    applies_to       TEXT[] NOT NULL,           -- criticality levels that require this control
    test_procedure   TEXT NOT NULL,
    frequency        TEXT NOT NULL CHECK (frequency IN ('per_change', 'monthly', 'quarterly', 'annual')),
    evidence_type    TEXT NOT NULL,
    validity_days    INT NOT NULL CHECK (validity_days > 0),
    escalation_route TEXT NOT NULL
);

-- ---------- products ------------------------------------------------------
CREATE TABLE IF NOT EXISTS gov.products (
    product_id        TEXT PRIMARY KEY,
    name              TEXT NOT NULL,
    domain            TEXT NOT NULL,
    purpose           TEXT NOT NULL,
    owner_id          TEXT NOT NULL,
    user_cohort       TEXT NOT NULL,
    criticality       TEXT NOT NULL CHECK (criticality IN ('low', 'medium', 'high', 'critical')),
    lifecycle_state   TEXT NOT NULL CHECK (lifecycle_state IN
                          ('draft', 'assessing', 'evidence_pending', 'in_review', 'approved', 'live', 'retired')),
    approved_sources  TEXT[] NOT NULL DEFAULT '{}',
    model_versions    JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at        TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at        TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS gov.product_controls (
    product_id   TEXT NOT NULL REFERENCES gov.products(product_id) ON DELETE CASCADE,
    control_id   TEXT NOT NULL REFERENCES gov.controls(control_id),
    selected_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (product_id, control_id)
);

-- ---------- immutable evidence artifacts ----------------------------------
CREATE TABLE IF NOT EXISTS gov.artifacts (
    artifact_ref  TEXT PRIMARY KEY,            -- artifact://sha256/<hex>; content-addressed
    sha256        TEXT NOT NULL,
    media_type    TEXT NOT NULL DEFAULT 'application/json',
    content       JSONB NOT NULL,
    created_at    TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS gov.evidence (
    evidence_id     TEXT PRIMARY KEY,
    product_id      TEXT NOT NULL REFERENCES gov.products(product_id),
    control_id      TEXT NOT NULL REFERENCES gov.controls(control_id),
    evidence_type   TEXT NOT NULL,
    artifact_ref    TEXT NOT NULL REFERENCES gov.artifacts(artifact_ref),
    version         TEXT NOT NULL,
    collected_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
    collected_by    TEXT NOT NULL,
    result          TEXT NOT NULL DEFAULT 'pending' CHECK (result IN ('pending', 'pass', 'fail')),
    reviewer        TEXT,
    reviewed_at     TIMESTAMPTZ,
    review_note     TEXT,
    change_id       TEXT,                       -- set when the evidence answers a change reassessment
    superseded      BOOLEAN NOT NULL DEFAULT FALSE
);
CREATE INDEX IF NOT EXISTS evidence_product_control ON gov.evidence (product_id, control_id, collected_at DESC);

-- ---------- risk register -------------------------------------------------
CREATE TABLE IF NOT EXISTS gov.risks (
    risk_id            TEXT PRIMARY KEY,
    product_id         TEXT NOT NULL REFERENCES gov.products(product_id),
    scenario           TEXT NOT NULL,
    category           TEXT NOT NULL,
    likelihood         INT NOT NULL CHECK (likelihood BETWEEN 1 AND 5),
    impact             INT NOT NULL CHECK (impact BETWEEN 1 AND 5),
    inherent_score     INT NOT NULL CHECK (inherent_score BETWEEN 1 AND 25),
    inherent_rating    TEXT NOT NULL,
    controls           TEXT[] NOT NULL DEFAULT '{}',
    residual_score     INT CHECK (residual_score BETWEEN 1 AND 25),
    residual_rating    TEXT,
    owner_id           TEXT NOT NULL,
    treatment          TEXT NOT NULL CHECK (treatment IN ('mitigate', 'accept', 'transfer', 'avoid')),
    due_date           DATE NOT NULL,
    status             TEXT NOT NULL CHECK (status IN ('open', 'treating', 'accepted', 'closed')),
    material           BOOLEAN NOT NULL,
    classification     TEXT NOT NULL DEFAULT 'internal' CHECK (classification IN ('internal', 'restricted')),
    accepted_by        TEXT,
    accepted_at        TIMESTAMPTZ,
    created_at         TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- ---------- exceptions ----------------------------------------------------
CREATE TABLE IF NOT EXISTS gov.exceptions (
    exception_id          TEXT PRIMARY KEY,
    product_id            TEXT NOT NULL REFERENCES gov.products(product_id),
    control_id            TEXT NOT NULL REFERENCES gov.controls(control_id),
    requested_by          TEXT NOT NULL,
    rationale             TEXT NOT NULL,
    compensating_controls TEXT[] NOT NULL DEFAULT '{}',
    material              BOOLEAN NOT NULL,
    requested_at          TIMESTAMPTZ NOT NULL DEFAULT now(),
    expires_at            TIMESTAMPTZ NOT NULL,
    approval_authority    TEXT NOT NULL,
    approver_id           TEXT,
    approved_at           TIMESTAMPTZ,
    status                TEXT NOT NULL CHECK (status IN ('requested', 'approved', 'rejected', 'expired', 'closed'))
);

-- ---------- findings and remediation -------------------------------------
CREATE TABLE IF NOT EXISTS gov.findings (
    finding_id   TEXT PRIMARY KEY,
    product_id   TEXT NOT NULL REFERENCES gov.products(product_id),
    source_type  TEXT NOT NULL CHECK (source_type IN
                     ('exception_expired', 'evidence_failed', 'risk_overdue', 'incident', 'control_gap')),
    source_ref   TEXT NOT NULL,
    title        TEXT NOT NULL,
    severity     TEXT NOT NULL CHECK (severity IN ('low', 'medium', 'high', 'critical')),
    owner_id     TEXT NOT NULL,
    due_date     DATE NOT NULL,
    status       TEXT NOT NULL CHECK (status IN ('open', 'closed')),
    created_at   TIMESTAMPTZ NOT NULL DEFAULT now(),
    closed_at    TIMESTAMPTZ,
    UNIQUE (source_type, source_ref)
);

-- ---------- changes (reassessment triggers) -------------------------------
CREATE TABLE IF NOT EXISTS gov.changes (
    change_id              TEXT PRIMARY KEY,
    product_id             TEXT NOT NULL REFERENCES gov.products(product_id),
    change_type            TEXT NOT NULL CHECK (change_type IN
                               ('model', 'prompt', 'retriever', 'index', 'corpus', 'access_policy')),
    description            TEXT NOT NULL,
    requested_by           TEXT NOT NULL,
    required_reassessments TEXT[] NOT NULL,
    status                 TEXT NOT NULL CHECK (status IN ('submitted', 'approved', 'rejected', 'deployed')),
    reviewer_id            TEXT,
    decided_at             TIMESTAMPTZ,
    deployed_at            TIMESTAMPTZ,
    created_at             TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- ---------- incidents and near misses -------------------------------------
CREATE TABLE IF NOT EXISTS gov.incidents (
    incident_id       TEXT PRIMARY KEY,
    product_id        TEXT NOT NULL REFERENCES gov.products(product_id),
    kind              TEXT NOT NULL CHECK (kind IN ('incident', 'near_miss')),
    severity          TEXT NOT NULL CHECK (severity IN ('low', 'medium', 'high', 'critical')),
    summary           TEXT NOT NULL,
    reported_by       TEXT NOT NULL,
    risk_id           TEXT REFERENCES gov.risks(risk_id),
    residual_rating   TEXT,
    status            TEXT NOT NULL CHECK (status IN ('open', 'resolved')),
    resolution        TEXT,
    opened_at         TIMESTAMPTZ NOT NULL DEFAULT now(),
    resolved_at       TIMESTAMPTZ
);

-- ---------- audit packs (exported evidence bundles) -----------------------
CREATE TABLE IF NOT EXISTS gov.audit_packs (
    pack_id     TEXT PRIMARY KEY,
    as_of       TIMESTAMPTZ NOT NULL,
    max_audit_id BIGINT NOT NULL,              -- audit rows up to this id are part of the pack
    product_id  TEXT,
    sha256      TEXT NOT NULL,
    created_by  TEXT NOT NULL,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- Immutable records: artifacts and audit packs can be inserted, never changed.
CREATE OR REPLACE FUNCTION gov.reject_mutation() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION '% rows are immutable', TG_TABLE_NAME;
END;
$$;

DROP TRIGGER IF EXISTS artifacts_immutable ON gov.artifacts;
CREATE TRIGGER artifacts_immutable BEFORE UPDATE OR DELETE ON gov.artifacts
    FOR EACH ROW EXECUTE FUNCTION gov.reject_mutation();
DROP TRIGGER IF EXISTS audit_packs_immutable ON gov.audit_packs;
CREATE TRIGGER audit_packs_immutable BEFORE UPDATE OR DELETE ON gov.audit_packs
    FOR EACH ROW EXECUTE FUNCTION gov.reject_mutation();

-- ---------- audit trail: append-only, hash-chained -------------------------
CREATE TABLE IF NOT EXISTS audit.events (
    id            BIGSERIAL PRIMARY KEY,
    event_time    TIMESTAMPTZ NOT NULL DEFAULT now(),
    request_id    TEXT NOT NULL,
    actor_id      TEXT,
    actor_roles   TEXT[] NOT NULL DEFAULT '{}',
    service       TEXT NOT NULL,
    action        TEXT NOT NULL,
    resource      TEXT NOT NULL,
    decision      TEXT NOT NULL,
    reason_code   TEXT,
    product_id    TEXT,
    question_sha256 TEXT,
    detail        JSONB NOT NULL DEFAULT '{}'::jsonb,
    prev_hash     TEXT NOT NULL,
    row_hash      TEXT NOT NULL UNIQUE
);

CREATE OR REPLACE FUNCTION audit.reject_mutation() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION 'audit events are append-only';
END;
$$;

DROP TRIGGER IF EXISTS audit_append_only ON audit.events;
CREATE TRIGGER audit_append_only
    BEFORE UPDATE OR DELETE ON audit.events
    FOR EACH ROW EXECUTE FUNCTION audit.reject_mutation();

-- ---------- data plane: policy corpus and vectors -------------------------
CREATE TABLE IF NOT EXISTS data.sources (
    source_id       TEXT PRIMARY KEY,
    title           TEXT NOT NULL,
    owner           TEXT NOT NULL,
    classification  TEXT NOT NULL CHECK (classification IN ('public', 'internal', 'restricted')),
    lawful_basis    TEXT NOT NULL,
    retention_days  INT NOT NULL,
    content_sha256  TEXT NOT NULL,
    ingested_at     TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- Dimension 1536 = text-embedding-3-large with `dimensions=1536` (pgvector HNSW limit is 2000).
CREATE TABLE IF NOT EXISTS data.chunks (
    id               BIGSERIAL PRIMARY KEY,
    source_id        TEXT NOT NULL REFERENCES data.sources(source_id) ON DELETE CASCADE,
    chunk_index      INT NOT NULL,
    classification   TEXT NOT NULL,
    title            TEXT NOT NULL,
    content          TEXT NOT NULL,
    embedding        vector(1536) NOT NULL,
    embedding_model  TEXT NOT NULL,
    UNIQUE (source_id, chunk_index, embedding_model)
);
CREATE INDEX IF NOT EXISTS chunks_source_idx ON data.chunks (source_id, classification);
CREATE INDEX IF NOT EXISTS chunks_embedding_hnsw ON data.chunks USING hnsw (embedding vector_cosine_ops);
