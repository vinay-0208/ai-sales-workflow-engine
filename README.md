# AI Sales Operations Workflow Engine

Production-oriented AI Sales Operations Workflow Automation Agent built with **Python 3.11+**, **FastAPI**, **PostgreSQL 15+**, **SQLAlchemy 2.0 (Async)**, **Alembic**, **Pydantic v2**, and **Instructor** — with zero LangChain, LlamaIndex, CrewAI, or AutoGen dependencies.

Every state transition, LLM structured-output invocation, deterministic fallback, and RBAC permission decision is explicit, strictly typed, and persisted to PostgreSQL in an append-only `execution_logs` audit trail.

---

## Architecture & Core Guarantees

### 1. Explicit Finite-State Machine (`app/engine/state_machine.py`)
Leads move strictly through an explicit transition table:

```
NEW -> ENRICHED -> SCORED -> DRAFT_READY -> PENDING_APPROVAL -> EXECUTED | REJECTED
```

- Calling `POST /leads/{id}/run` executes `NEW -> ENRICHED -> SCORED -> DRAFT_READY -> PENDING_APPROVAL` under a single correlated `run_id` (UUIDv4) and **halts unconditionally at `PENDING_APPROVAL`**.
- `crm_synced` remains `False` across `NEW`, `ENRICHED`, `SCORED`, `DRAFT_READY`, `PENDING_APPROVAL`, and `REJECTED`, and only flips to `True` inside the authenticated human `PENDING_APPROVAL -> EXECUTED` handler.
- Skipping states or re-running terminal leads (`EXECUTED` / `REJECTED`) raises `InvalidStateTransitionError` (HTTP `409 Conflict`) and writes a `FAILED` entry to `execution_logs`.

### 2. PostgreSQL Schema & Immutable Audit Trail (`app/models.py`, `migrations/`)
Five normalized tables with UUID primary keys, server-side `TIMESTAMPTZ`, `JSONB`, `NUMERIC`, `CHECK` constraints, and indexes:
- `users` (`role IN ('sales_rep', 'sales_manager')`)
- `leads` (unique `email` for deduplication, `(state, owner_id)` index, 7-state `CHECK` constraint)
- `scoring_configs` (single-row active configuration enforced via `CHECK (id = 1)`)
- `outreach_drafts` (1:1 with `leads.id`, cascade delete on lead purge)
- `execution_logs` (append-only audit log with `BEFORE UPDATE OR DELETE` PostgreSQL trigger `trg_execution_logs_immutable` in `migrations/versions/0002_execution_logs_immutability.py` that raises an exception on any `UPDATE` or `DELETE`)

### 3. Hybrid Scoring, LLM Guardrails & Security Hardening
- **Unified Instructor Wrapper (`app/llm/client.py`)**: Supports `openai`, `anthropic`, `ollama` (using `instructor.Mode.JSON_SCHEMA`), and deterministic `mock` mode with `max_retries=2`, `time.perf_counter()` latency capture, token counts, and cost accounting (`0.0` for Ollama/mock).
- **Prompt-Injection Isolation**: Untrusted inbound `inquiry_notes` and derived pain points are wrapped in `<lead_inquiry>...</lead_inquiry>` delimiters with closing-tag breakout neutralization.
- **Deterministic Confidence Fallback (`app/engine/scoring.py`)**: If an LLM call fails after retries or returns `confidence < scoring_config.confidence_threshold` (default `0.70`), the engine discards the LLM intent score, computes the deterministic keyword score (`+6.0` per distinct match of `pricing`, `enterprise`, `migration`, `demo`, `urgent`, `q4`, `procurement`, capped at `30.0`, `confidence = 1.0`), and logs `status="FALLBACK_USED"`.
- **Playbook-Constrained Drafting (`app/engine/drafting.py`, `playbooks/outreach_v1.yaml`)**: Validates `<= 130` words, zero banned claims (`"guaranteed ROI"`, `"100% uptime"`, `"cheapest on the market"`, `"risk-free"`, `"#1 rated"`), and company-domain/industry grounding. Triggers one targeted repair retry on violations; persistent banned claims are rejected and never reach `DRAFT_READY`.
- **Ingestion Hardening (`app/api/lead_routes.py`)**:
  - `POST /leads/ingest/csv` strips leading spreadsheet formula injection characters (`=`, `+`, `-`, `@`) on string fields before persistence.
  - `POST /leads/webhook` enforces constant-time `X-Webhook-Secret` header verification (HTTP `401` + `BLOCKED_RBAC` audit log on mismatch) and deduplicates on `email` (HTTP `200`, `deduplicated: true`).

### 4. RBAC & HITL Approval Gates (`app/auth/rbac.py`)
| Endpoint | `sales_rep` | `sales_manager` |
| --- | --- | --- |
| `POST /auth/login` | Public (issues HS256 JWT, 60-min TTL) | Public |
| `POST /leads/ingest/csv`, `POST /leads/webhook` | Allowed (`X-Webhook-Secret` required for webhook) | Allowed |
| `GET /leads`, `GET /leads/{id}`, `POST /leads/{id}/run`, `PATCH /leads/{id}/draft`, `POST /leads/{id}/reject` | Own leads only (`403` otherwise) | All leads |
| `POST /leads/{id}/approve` | Own leads with `deal_value_usd < $25,000` (`403` otherwise) | All leads regardless of owner or deal value |
| `GET /admin/scoring-weights`, `PUT /admin/scoring-weights`, `GET /admin/audit-logs` | Denied (`403`) | Allowed |
| `GET /reports/daily-digest` | Allowed | Allowed |

---

## Setup & Local Execution (Windows PowerShell)

### 1. Create Virtual Environment & Install Dependencies
```powershell
uv venv .venv
uv pip install --python .venv/Scripts/python.exe -e ".[dev]"
Copy-Item .env.example .env
```

### 2. Start PostgreSQL 16 (Docker) & Run Alembic Migrations
```powershell
docker run -d --name sales-ops-postgres `
  -e POSTGRES_USER=postgres `
  -e POSTGRES_PASSWORD=postgres `
  -e POSTGRES_DB=sales_ops `
  -p 5432:5432 postgres:16-alpine

docker exec sales-ops-postgres psql -U postgres -d sales_ops -c "CREATE DATABASE sales_ops_test;"

$env:DATABASE_URL="postgresql+asyncpg://postgres:postgres@localhost:5432/sales_ops"
.venv\Scripts\alembic.exe upgrade head
```

### 3. Seed Demo Accounts & Leads (Optional, Idempotent)
```powershell
$env:DATABASE_URL="postgresql+asyncpg://postgres:postgres@localhost:5432/sales_ops"
.venv\Scripts\python.exe -m scripts.seed_demo
```
Seeds `rep@salesops.com` (`RepPass123!`), `manager@salesops.com` (`MgrPass123!`), and 5 sample leads (including deals `>= $25,000`, a stalled approval lead, and a `FALLBACK_USED` lead).

### 4. Run the FastAPI Server
```powershell
.venv\Scripts\uvicorn.exe app.main:app --reload --port 8000
```

### 5. Run the React + TypeScript Frontend (`frontend/`)
```powershell
cd frontend
npm install
npm run dev
```
Open `http://localhost:5173`. Configure `VITE_API_URL` (default `http://localhost:8000`) and `VITE_WEBHOOK_SECRET` in `frontend/.env` if overriding backend defaults. Build for production with `npm run build`.

---

## Verification & Evaluation

### Integration, Safety, RBAC & Security Test Suite (PostgreSQL 16)
```powershell
$env:TEST_DATABASE_URL="postgresql+asyncpg://postgres:postgres@localhost:5432/sales_ops_test"
.venv\Scripts\pytest.exe -v
```

Covers all mandatory safety and hardening assertions:
- `test_zero_unauthorized_crm_mutations` (`crm_synced` remains `False` across `NEW` through `PENDING_APPROVAL` and `REJECTED`)
- `test_invalid_state_transition_blocked_and_logged` (`409 Conflict` + `FAILED` audit log)
- `test_rep_blocked_on_high_value_deal` (`403` on `$30,000` deal + `BLOCKED_RBAC` log; manager approval succeeds)
- `test_execution_logs_immutable_at_database_level` (verifies PostgreSQL trigger blocks raw `UPDATE` and `DELETE`)
- `test_webhook_secret_validation_and_csv_formula_sanitization` (`401` on missing/invalid `X-Webhook-Secret`; strips `=`, `+`, `-`, `@` CSV formula prefixes)
- `test_low_confidence_triggers_deterministic_fallback` (`confidence=0.42` -> `FALLBACK_USED`)
- `test_banned_claim_rejected` & `test_banned_claim_repair_retry_recovers` (`"guaranteed ROI"` never reaches `DRAFT_READY`)
- `test_prompt_injection_delimiters_isolate_untrusted_inquiry` (`<lead_inquiry>...</lead_inquiry>` isolation)

### 50-Lead Evaluation Harness (`eval/run_eval.py`)
Run against both offline deterministic `mock` mode and a live local Ollama model backed by PostgreSQL 16:

```powershell
# Offline mock mode (PostgreSQL 16)
.venv\Scripts\python.exe -m eval.run_eval --provider mock `
  --database-url "postgresql+asyncpg://postgres:postgres@localhost:5432/sales_ops_test"

# Live local Ollama mode (PostgreSQL 16)
.venv\Scripts\python.exe -m eval.run_eval --provider ollama --model llama3.2:1b `
  --database-url "postgresql+asyncpg://postgres:postgres@localhost:5432/sales_ops_test"
```

### Verified 50-Lead Benchmark Results (PostgreSQL 16)

| Metric | Target | Offline `mock` Mode | Live Local Ollama (`llama3.2:1b`) |
| --- | --- | --- | --- |
| **Top-10 Precision (`P@10`)** | `>= 0.80` | `1.00` (PASS) | `1.00` (PASS) |
| **Spearman Rank Correlation (`rho`)** | `>= 0.85, p < 0.001` | `0.9890` (`p = 1.80e-41`) (PASS) | `0.9846` (`p = 5.27e-38`) (PASS) |
| **First-Attempt Schema Pass Rate** | `>= 95.0%` | `100.0%` (`100/100`) (PASS) | `97.0%` (`97/100`) (PASS) |
| **End-to-End p95 Latency (excl. LLM inference)** | `< 2,500 ms` | `63.01 ms` (PASS) | `1,094.80 ms` (PASS) |
| **Wall-Clock End-to-End Latency (incl. local CPU LLM)** | Reported | `p50 = 53 ms`, `p95 = 65 ms` | `p50 = 23,277 ms`, `p95 = 32,489 ms` |
| **Instructor Schema Retries / Draft Playbook Repairs** | Observed | `0` / `0` | `0` / `3` |
| **Low-Confidence (`< 0.70`) / Error Fallbacks** | Observed | `0` / `0` | `38` / `0` |
| **Overall Verification** | **PASS** | **PASS** | **PASS** |
