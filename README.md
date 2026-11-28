# Lakehouse RAG Studio

An open-source **Data Lakehouse Starter + Hybrid RAG / Text-to-SQL AI Workbench** built on **Medallion Architecture (`Bronze -> Silver -> Gold`)**, **Delta Lake** on MinIO S3, **DuckDB**, **PostgreSQL + `pgvector`**, and **LiteLLM** multi-provider switching.

---

## Architecture

```mermaid
flowchart LR
    U[React + Vite UI<br/>:3100 Nginx] -->|/api/data/*| DE[Data Engine<br/>FastAPI]
    U -->|/api/rag/*| RE[RAG Engine<br/>FastAPI + LiteLLM]

    DE -->|Raw Files| BR[(MinIO Bronze<br/>bronze/)]
    DE -->|Excel Tables + PDF Pages| SV[(MinIO Silver<br/>Delta Lake)]
    DE -->|Embeddings| PG[(PostgreSQL + pgvector<br/>Chunks, Presets, Gold Rules)]

    RE -->|Read-Only Delta Scan + Gold Views| DUCK[DuckDB Engine]
    DUCK --> SV
    RE -->|Vector Search + Chat History| PG
    RE -->|LLM Routing + AI Schema/SQL Drafters| LLM[DeepSeek / Gemini / Claude /<br/>OpenAI / Groq / Ollama]
```

### Core Components
- **`ui/`** (`Vite` + `React` + `TypeScript` + `Tailwind CSS`) — Single-origin web workbench:
  - **Data Lakehouse**: Drag-and-drop multi-file ingestion (`.xlsx`, `.xls`, `.pdf`), SHA-256 deduplication, live async status polling, **Silver Tables Inspector**, **PDF Chunks Viewer**, **Review & Edit Schema** (HITL Silver verification), and **Gold Glossary & KPIs** manager.
  - **AI Chat**: Persisted conversation threads, mid-conversation **AI Model Switcher**, SSE token streaming, tool-call traces, and expandable **PDF + DuckDB SQL Citations**.
- **`data-engine/`** (`FastAPI` + `uv` + `deltalake` + `openpyxl`/`xlrd` + `PyMuPDF`/`pdfplumber`):
  - **Smart Excel Ingestion**: Multi-row merged header detection (`<mergeCell>` coalescing), locale-aware numeric parsing (`14,042.62` & `102,72`), audit columns, and reusable mapping presets (`silver_mapping_presets`).
  - **PDF Pipeline**: Page-by-page text + inline Markdown table extraction, scanned-page detection (`needs_ocr`), Gold Delta chunk archiving, and `pgvector` HNSW sync.
- **`rag-engine/`** (`FastAPI` + `uv` + `duckdb` + `litellm` + `psycopg`):
  - **Hybrid Retrieval**: Semantic `search_documents` (`pgvector`) + read-only `query_tabular_data` (DuckDB `delta` + `httpfs` over MinIO).
  - **Semantic Gold Layer**: User-managed **Business Rules / KPI definitions**, **Virtual Gold SQL Views** (registered live in DuckDB with per-view error isolation + dry-run validation), and **AI Schema/SQL Drafters**.

---

## Prerequisites & API Keys

1. **Copy the environment template**:
   ```bash
   cp .env.example .env
   ```
2. **Configure `.env`**:
   - **Embeddings**: Set `GEMINI_API_KEY` (default `gemini/gemini-embedding-001`, 768 dims — free tier supported) or switch `EMBEDDING_MODEL` to an `OPENAI_API_KEY` model for PDF vectorization.
   - **Chat LLMs**: Add any combination of `DEEPSEEK_API_KEY`, `GEMINI_API_KEY`, `ANTHROPIC_API_KEY`, `OPENAI_API_KEY`, `GROQ_API_KEY`, or point `OLLAMA_API_BASE` to a local Ollama instance (`http://host.docker.internal:11434`).

---

## Option 1: Full Docker Compose Mode (Recommended)

Build and start all 6 services (`minio`, `postgres`, `data-engine`, `rag-engine`, `ui`, `nginx`):

```bash
docker compose --profile full up --build -d --wait
```

| Service | URL | Notes |
| :--- | :--- | :--- |
| **Lakehouse Studio UI** | http://localhost:3100 | Configurable via `APP_PORT` |
| **MinIO Console** | http://localhost:9001 | Default `minioadmin` / `minioadmin` |
| **Data Engine API Docs** | http://localhost:8001/docs | FastAPI Swagger |
| **RAG Engine API Docs** | http://localhost:8002/docs | FastAPI Swagger |
| **PostgreSQL (`pgvector`)** | `localhost:5435` | Configurable via `POSTGRES_PORT` |

Useful lifecycle commands:
```bash
docker compose --profile full ps
docker compose --profile full down        # Stop while keeping Postgres + MinIO data
```

---

## Option 2: Local Hot-Reload Dev Mode

Start only infrastructure (`minio` + `postgres`) in Docker:
```bash
docker compose up -d
```

Then run each service in its own terminal (setting `DATABASE_URL` / `MINIO_ENDPOINT` to `localhost` in `.env`):

```bash
# Terminal 1: Data Engine (:8001)
cd data-engine && uv sync --all-groups && uv run uvicorn app.main:app --reload --port 8001

# Terminal 2: RAG Engine (:8002)
cd rag-engine && uv sync --all-groups && uv run uvicorn app.main:app --reload --port 8002

# Terminal 3: Vite UI (:5173)
cd ui && npm install && npm run dev
```

Open **http://localhost:5173**.

---

## 60-Second Quickstart with Included Samples

The [`samples/`](./samples) folder contains a completely synthetic demo dataset designed to showcase multi-row merged headers, locale-formatted numbers, KPI governance, and cross-source Q&A:

- [`samples/dept_budget_q1.xlsx`](./samples/dept_budget_q1.xlsx) — 12-row Q1 departmental budget spreadsheet with title banner, **2-row merged headers** (`Planned` &rarr; `Base Allocation (USD)`, `Approved Cap (USD)`; `Actual` &rarr; `Committed Spend (USD)`, `Actual Spend (USD)`), mixed decimal formats, and status notes.
- [`samples/expense_policy_2026.pdf`](./samples/expense_policy_2026.pdf) — 2-page policy document explaining that **Overbudget** is measured against **`Approved Cap (USD)`** (not `Base Allocation (USD)`) plus variance approval thresholds.

### Try This Flow
1. **Upload**: Drop both files from `samples/` into **Data Lakehouse** and wait for `ready`.
2. **Review & Edit Schema (HITL)**: Click **Review** on `dept_budget_q1.xlsx` to inspect the auto-coalesced 2-row merged headers (`planned_approved_cap_usd`, `actual_actual_spend_usd`), optionally run **Auto-Suggest with AI** or **Draft Descriptions with AI**, and click **Confirm & Rebuild Silver**.
3. **Add a Gold KPI Rule or Virtual View**: Open **Gold Glossary & KPIs**:
   - Add a `kpi_rule` defining `Overbudget` as `actual_actual_spend_usd > planned_approved_cap_usd` (never `planned_base_allocation_usd`), **or**
   - Use **Draft Gold SQL with AI** + **Test / Preview in DuckDB** to save a `gold_dept_budget_vs_actual` view.
4. **Query in AI Chat**: Switch to **AI Chat** and try:
   - *"Which departments and items are overbudget according to our rules and expense policy?"*
   - *"Summarize the VP variance approval rule from the PDF and show which Q1 line items exceed it."*

---

## Automated Tests

```bash
# Data Engine (Bronze -> Silver Delta, merged headers, presets, Gold CRUD, PDF pgvector)
cd data-engine && uv run pytest -v

# RAG Engine (SQL guardrails, DuckDB Gold view dry-run, schema/SQL drafting, pgvector)
cd rag-engine && uv run pytest -v
```

---

## License

Released under the [MIT License](./LICENSE).
