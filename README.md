# Chapter 96: RAG Governance, Risk Management and Compliance Operations

A governance workbench for a financial-services AI assistant. It keeps a risk register, control library, evidence
with review workflow, exceptions and changes with separation of duties (SoD), an append-only hash-chained audit
trail, and reproducible evidence packs. A RAG question path (LangGraph) answers only for products that pass a
production gate, and every allow or deny decision is audited.

All data is synthetic. Demo identities have no passwords and are for local use only.

## Run it

Requirements: Docker with Compose v2. Nothing is installed inside the Box Sync folder; the frontend is built in Docker.

```bash
cd "projects/Chapter_96_Governance_Risk_Compliance"
cp .env.example .env            # optional: defaults work for local demo
docker compose up --build -d    # one command: postgres -> migrate -> control/data planes -> frontend
```

Wait until `docker compose ps` shows the services healthy, then open:

| Surface | URL |
|---|---|
| UI | http://localhost:8205 |
| Control plane API (Swagger) | http://localhost:8110/docs |
| Data plane API (Swagger) | http://localhost:8111/docs |
| PostgreSQL 17 + pgvector | localhost:5445 (user `gov`, db `governance`) |

On first start the control plane seeds the control catalogue, products, risks, evidence and identities, and the
data plane ingests the synthetic policy corpus into pgvector. Use the **demo identity** selector in the UI to switch
between roles (for example `prod-lin`, `ctl-owen`, `risk-novak`, `comp-diaz`, `aud-patel`, `analyst-hale`,
`outsider-moss`).

Stop with `docker compose down` (keeps volumes). Reset data with `docker compose down -v`.

## Tests

```bash
docker compose --profile test run --rm tests     # runs: python -m pytest -q  (LIVE_STACK=1 against the running stack)
```

- Unit tests (149): token signing, config validation, rules, SoD, production gate, audit chain, artifacts and
  changes, RBAC/ABAC, fixtures, embeddings and budget, LangGraph graph and agents, Pydantic contracts and OpenAPI.
- Live tests (21): run against the running compose stack over HTTP. They cover the gate outcome per product, the
  cohort refusal audit, SoD refusals that are audited, expired exceptions becoming findings, the change
  reassessment cycle restoring a product to live, pack reproducibility, the append-only SQL guarantee, and
  ingestion permissions.

Unit tests can also be run locally in a virtualenv outside the Box Sync folder:
`pip install -r backend/requirements.txt && cd backend && python -m pytest -q tests/test_*.py --ignore=tests/test_live_stack.py`.

## Screenshots

Captured with Playwright by `scripts/take_screenshots.py` against the running stack.

| | |
|---|---|
| ![Dashboard and posture](docs/screenshots/01-dashboard-posture.png) | ![Products and lifecycle gate](docs/screenshots/02-products-lifecycle-gate.png) |
| ![Control matrix and evidence](docs/screenshots/03-control-matrix-evidence.png) | ![Risk register](docs/screenshots/04-risk-register.png) |
| ![Exceptions and separation of duties](docs/screenshots/05-exceptions-separation-of-duties.png) | ![Approval queue eligibility](docs/screenshots/06-approval-queue-eligibility.png) |
| ![Change reassessment](docs/screenshots/07-change-reassessment.png) | ![Incidents and findings](docs/screenshots/08-incidents-findings.png) |
| ![Ask answered with citations](docs/screenshots/09-ask-answered-with-citations.png) | ![Ask refused by cohort](docs/screenshots/10-ask-refused-cohort.png) |
| ![Audit trail and hash chain](docs/screenshots/11-audit-trail-hash-chain.png) | ![API reference](docs/screenshots/12-api-reference.png) |
| ![KB about](docs/screenshots/13-kb-about.png) | ![KB glossary](docs/screenshots/14-kb-glossary.png) |
| ![KB tools and frameworks](docs/screenshots/15-kb-tools-frameworks.png) | ![KB explain the code](docs/screenshots/16-kb-explain-the-code.png) |
| ![Check my understanding](docs/screenshots/17-check-my-understanding.png) | |

## Architecture

- **Control plane** (`backend/app/control_plane/api.py`, port 8110): products, criticality and lifecycle, controls
  and matrix, evidence and review, risks, exceptions, changes and deploy, incidents, findings, approvals, posture,
  audit and packs.
- **Data plane** (`backend/app/data_plane/api.py`, port 8111): the governed `/v1/ask` path, product gate summary,
  sources, and ingestion.
- **Governance core** (`backend/app/governance/`): pure rules (`rules.py`), SoD (`sod.py`), the production gate
  (`gate.py`), and `governed()` which writes an audit row for every allow and deny.
- **Audit** (`backend/app/audit/store.py`): `audit.events` is append-only (trigger rejects UPDATE/DELETE) and
  hash-chained with `prev_hash`/`row_hash`. Restricted keys are redacted before hashing. `verify_chain` recomputes
  the chain.
- **Immutable artifacts and packs**: `gov.artifacts` is content-addressed (`artifact://sha256/<hex>`) and immutable.
  Evidence packs are canonical JSON with SHA-256, `as_of` and `max_audit_id`, so they can be reproduced.
- **Agents** (`backend/app/agents/`, one file per agent): product registry, control, evidence, risk, exception,
  change, incident, approval, posture, audit pack; data plane: identity, gate, retrieval, generation, citation
  verifier, ingestion, audit.
- **Question path**: LangGraph `StateGraph` in `backend/app/workflows/query_graph.py`:
  identity -> gate -> retrieval -> generation -> verification -> audit. Refusals short-circuit to audit.
  Retrieval is pgvector (HNSW, cosine, `vector(1536)`) filtered by approved sources, classification, and embedding
  model.
- **Embeddings and chunking**: LangChain core embeddings interface, `langchain-text-splitters`
  (`RecursiveCharacterTextSplitter`, 500 characters, 60 overlap). Azure OpenAI embeddings and chat are behind feature
  flags (`FF_AZURE_EMBEDDINGS_ENABLED`, `FF_AZURE_CHAT_ENABLED`); the default is a local deterministic embedder and
  an extractive answerer, so the demo runs with no cloud calls.
- **Frontend**: React 18 + Vite, served by nginx, which proxies `/api/control/` and `/api/data/`.
- **Database**: PostgreSQL 17 with pgvector, schemas `gov`, `audit`, `data` (`backend/app/db/schema.sql`).

Design decision and trade-offs: see `docs/adr/ADR-001-governance-architecture.md`.

## API list

Control plane (`/v1`): `POST /auth/login`, `GET /auth/me`, `POST|GET /products`, `GET /products/{id}`,
`POST /products/{id}/criticality`, `POST /products/{id}/lifecycle`, `GET /controls`,
`GET /products/{id}/controls`, `POST|GET /evidence`, `GET /evidence/{id}`, `GET /evidence/{id}/artifact`,
`POST /evidence/{id}/review`, `POST|GET /risks`, `POST /risks/{id}/accept`, `POST|GET /exceptions`,
`POST /exceptions/{id}/decision`, `POST|GET /changes`, `POST /changes/{id}/decision`,
`POST /changes/{id}/deploy`, `POST|GET /incidents`, `POST /incidents/{id}/resolve`, `GET /findings`,
`GET /approvals`, `GET /posture`, `GET /audit/events`, `GET /audit/verify`, `POST|GET /audit/packs`,
`GET /audit/packs/{id}/verify`, `GET /health`.

Data plane (`/v1`): `POST /ask`, `GET /products`, `GET /sources`, `POST /ingest`, `GET /ingest/status`, `GET /health`.

Every error response uses the `ErrorBody` schema with a stable `reason` code (for example `NOT_COHORT`,
`PRODUCT_NOT_LIVE`, `NO_ANSWER`, `SOD_SELF_APPROVAL`). Full schemas are at `/docs` on each service.

## Knowledge base pointers

The UI has a Knowledge Base group: **About this Project**, **Term Glossary**, **Tools & Frameworks**,
**Explain the Code** (a guided code tour), and **Check My Understanding** (quizzes for each topic).
The content lives in `frontend/src/content/kb.js` and `frontend/src/content/quiz.js`.

## Evaluation

`scripts/run_evaluation.py` runs 14 governed queries and governance measures against the live stack and writes
`docs/evaluation/evaluation-results.json`. The report is `docs/evaluation/evaluation-report.md`.

## Limitations

- Synthetic data only. Demo identities have no passwords; a production deployment must replace the HMAC identity
  layer with the enterprise identity provider.
- The default answerer is extractive and the default embedder is local, so answer quality measured here is not
  representative of Azure OpenAI models. Azure paths are implemented behind feature flags but were not exercised
  against a live Azure tenant.
- `deploy/azure/main.bicep` is a sketch and is **not validated**: no Azure CLI or `az bicep build` was run in the
  build environment.
- Retention and legal hold are modelled as data (schedules and holds on evidence), not enforced by automated
  deletion jobs.
- Latency numbers are from local Docker on one machine, not load tests.
- Approval rules are a small, explicit model (see `governance/sod.py`); they are not a complete control framework.
