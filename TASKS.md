# Implementation Phases & Task Checklist

> **Companion document to [`SPECS.md`](./SPECS.md)**.
> Work **one phase at a time**. At the end of each phase, stop for the **Test & Review Checkpoint** so the user can test with real data (the 2 Excel + 5 PDF starter files) and request revisions before proceeding.

---

## Phase 1 — Infrastructure & Lakehouse Foundation
**Goal**: Stand up MinIO (S3 object storage), PostgreSQL (`pgvector`), Nginx routing config, and environment templates.

### Tasks
- [x] **1.1** Create `.env.example` (and local `.env` template instructions) covering Postgres, MinIO, `EMBEDDING_MODEL`, `EMBEDDING_DIM`, and all dynamic Chat LLM keys (`GEMINI_API_KEY`, `ANTHROPIC_API_KEY`, `DEEPSEEK_API_KEY`, `OPENAI_API_KEY`, `GROQ_API_KEY`, `OLLAMA_API_BASE`).
- [x] **1.2** Create `infra/postgres/init.sql` to enable `vector` (`pgvector`) extension and create `data_engine` and `rag` schemas with all tables (`file_registry`, `silver_tables`, `document_chunks` + HNSW index, `conversations`, `messages`).
- [x] **1.3** Create `infra/nginx/default.conf` routing `/` $\rightarrow$ `ui`, `/api/data/*` $\rightarrow$ `data-engine:8001`, and `/api/rag/*` $\rightarrow$ `rag-engine:8002` (with SSE proxy buffering disabled).
- [x] **1.4** Create `docker-compose.yml` supporting both:
  - Infra-only local dev (`docker compose up minio postgres minio-init`)
  - Full containerized stack (`docker compose --profile full up --build`).
- [x] **1.5** Add MinIO bucket auto-creation (`minio-init` service creating `lakehouse` bucket).

### Phase 1 Test & Review Checkpoint
- Run `docker compose up -d minio postgres minio-init`.
- Verify MinIO Console (`http://localhost:9001`) shows the `lakehouse` bucket.
- Verify Postgres has `pgvector` enabled and both `data_engine` and `rag` tables created.
- **Revise if needed**: Confirm port bindings (`9000`, `9001`, `5432`, `3000`), embedding dimension (`768` vs `1536`), and `.env` variable names.

---

## Phase 2 — Data Management Engine (`data-engine/`): Core & Excel Lakehouse
**Goal**: Build the standalone FastAPI + `uv` Data Management service with Bronze uploads, SHA-256 deduplication, async background jobs, and Excel $\rightarrow$ Silver Delta Lake ingestion.

### Tasks
- [x] **2.1** Initialize `data-engine/` (`pyproject.toml` with `uv`, FastAPI, `deltalake`, `boto3`, `psycopg`, `pandas`, `openpyxl`, `duckdb`, `pydantic-settings`).
- [x] **2.2** Implement `app/config.py`, `app/db.py`, and `app/storage.py` (MinIO S3 upload/delete + `delta-rs` S3 storage options).
- [x] **2.3** Implement `POST /files/upload` with SHA-256 hash calculation, duplicate detection (skip if `ready` with same hash; replace cleanly if same filename + new hash), Bronze upload (`s3://lakehouse/bronze/<file_id>/<filename>`), and `202 Accepted` async background processing.
- [x] **2.4** Implement `app/parsers/excel_parser.py`:
  - Multi-sheet reading (`.xlsx`/`.xls`).
  - Auto header-row detection (skips title banner rows).
  - SQL-safe `snake_case` column normalization + original name preservation.
  - Writes each sheet as a Delta Lake table to `s3://lakehouse/silver/tables/<table_name>/`.
  - Records schema + row count + 3 sample rows in `data_engine.silver_tables`.
- [x] **2.5** Implement management endpoints: `GET /health`, `GET /files`, `GET /files/{file_id}`, `GET /tables`, `GET /tables/{table_name}/preview`, `POST /files/{file_id}/reingest`, `DELETE /files/{file_id}` (cascades Bronze, Silver Delta files, and Postgres rows).

### Phase 2 Test & Review Checkpoint
- Run `cd data-engine && uv run uvicorn app.main:app --reload --port 8001`.
- Open `http://localhost:8001/docs` and upload your **2 starter Excel files**.
- Poll `GET /files` until status is `ready`.
- Call `GET /tables` and `GET /tables/{table_name}/preview` to inspect how sheets and columns were normalized.
- Check MinIO Console to confirm `bronze/` raw files and `silver/tables/<name>/_delta_log/` + `.parquet` exist.
- Test re-uploading the same Excel file (verify hash skip) and deleting/re-ingesting a test file.
- **Revise if needed**: Adjust header detection heuristics, column naming rules, or table naming before adding PDFs.

---

## Phase 3 — Data Management Engine (`data-engine/`): PDF Parsing & External Embeddings
**Goal**: Extend `data-engine/` to parse PDFs into Silver/Gold Delta tables and sync vector embeddings to `pgvector` using external AI APIs via LiteLLM.

### Tasks
- [x] **3.1** Add `pymupdf`, `pdfplumber`, and `litellm` to `data-engine/pyproject.toml`.
- [x] **3.2** Implement `app/parsers/pdf_parser.py`:
  - Page-by-page text extraction (`PyMuPDF`) + embedded table extraction (`pdfplumber` formatted as Markdown tables).
  - Blank-page / scan detection hook (`needs_ocr: true` warning in `metadata_json` if a page has images with `< 30` chars of text).
  - Write extracted pages to `s3://lakehouse/silver/documents/` Delta table (replacing prior rows for `source_file_id` on re-ingest).
- [x] **3.3** Implement chunking (overlapping page-aware chunks) and write to `s3://lakehouse/gold/document_chunks/` Delta table.
- [x] **3.4** Implement `app/parsers/embedder.py` using `litellm.embedding(model=EMBEDDING_MODEL, dimensions=EMBEDDING_DIM, ...)` with batching and retry/backoff; insert vectors into `rag.document_chunks` (`pgvector`).
- [x] **3.5** Wire PDF branch into `ingest_pipeline.py` and add `GET /files/{file_id}/chunks` inspector endpoint (plus cleanup of `silver/documents`, `gold/document_chunks`, and `rag.document_chunks` in `DELETE /files/{file_id}`).

### Phase 3 Test & Review Checkpoint
- Upload your **5 starter PDF files** via `http://localhost:8001/docs`.
- Inspect `GET /files` for `ready` status and check `metadata_json` for page counts, chunk counts, or any `needs_ocr` scan warnings.
- Call `GET /files/{file_id}/chunks` to verify text quality, table formatting, and page numbers.
- Confirm `rag.document_chunks` in Postgres has populated vector rows.
- **Revise if needed**: Tune chunk size/overlap, table extraction formatting, or handle any scanned PDFs if warnings appeared.

---

## Phase 4 — Frontend UI (`ui/`): Scaffold & Lakehouse Data Management
**Goal**: Build the decoupled Vite + React + TypeScript + Tailwind SPA shell (`Data Lakehouse` active + `AI Chat` placeholder tab) and full Lakehouse Data Management & Inspector UI so you can visually upload and verify your **2 Excel + 5 PDF starter files** before building `rag-engine/`.

### Tasks
- [x] **4.1** Bump `data-engine` `GET /files/{file_id}/chunks` to support optional `page` filter and `limit <= 500` (with test coverage).
- [x] **4.2** Scaffold `ui/` (`Vite` + `React` + `TypeScript` + `Tailwind CSS` + `lucide-react`), configure `vite.config.ts` dev proxies (`/api/data` $\rightarrow$ `:8001`, `/api/rag` $\rightarrow$ `:8002`), and create typed `src/api/dataClient.ts`.
- [x] **4.3** Build dual-tab application shell (`Data Lakehouse` active + `AI Chat` "Coming in Phase 6" placeholder).
- [x] **4.4** Build **Lakehouse Data Management & Medallion Inspector**:
  - Top KPI summary bar (Files Ready/Processing/Failed, Silver Tables, Total PDF Chunks, Scan/OCR Warnings).
  - Drag-and-drop multi-file uploader (`.xlsx`, `.xls`, `.pdf`) + auto-polling file registry (`queued -> bronze -> silver -> gold -> ready / failed`), SHA-256 prefix, `Re-ingest`, and `Delete` with confirmation dialog.
  - **Silver Tables (Excel) Inspector**: sheet table selector, column schema badges (`name`, `original_name`, `type`), and scrollable data preview table (`20 / 50 / 100` rows).
  - **PDF Chunks Inspector**: page filter, chunk search filter, `has_tables` / `needs_ocr` badges, and full chunk content viewer.

### Phase 4 Test & Review Checkpoint
- Run `data-engine` (`uv run uvicorn app.main:app --reload --port 8001`) and `ui` (`npm run dev`).
- Open `http://localhost:5173` and upload your **2 Excel + 5 PDF starter files** via drag-and-drop.
- Watch live status transitions to `ready`, preview every normalized Silver Excel table, and inspect PDF chunks & scan warnings.
- **Revise if needed**: Tweak Excel header/column normalization, PDF chunking, or inspector UX before moving to `rag-engine/`.

---

## Phase 5 — RAG & Dynamic AI Engine (`rag-engine/`)
**Goal**: Build the standalone FastAPI + `uv` RAG engine with LiteLLM dynamic model switching, Hybrid RAG + DuckDB Text-to-SQL tool calling, SSE streaming, and persisted conversations.

### Tasks
- [x] **5.1** Initialize `rag-engine/` (`pyproject.toml` with `uv`, FastAPI, `litellm`, `duckdb`, `psycopg`, `pydantic-settings`, `pyyaml`).
- [x] **5.2** Create `models.yaml` registry (Claude, DeepSeek, Google Gemini, OpenAI, Groq, Ollama) and `GET /models` inspecting `.env` API keys to report configured vs. unconfigured models.
- [x] **5.3** Implement Postgres persistence endpoints: `GET /conversations`, `POST /conversations`, `GET /conversations/{id}`, `DELETE /conversations/{id}`.
- [x] **5.4** Implement `app/tools/vector_search.py` (`search_documents` using `litellm.embedding` + `pgvector` cosine similarity returning filename, page, score, content).
- [x] **5.5** Implement `app/tools/sql_query.py` (`query_tabular_data` using read-only DuckDB + `delta` + `httpfs` against MinIO Silver tables, registering views from `data_engine.silver_tables`):
  - Strict SQL validator (`SELECT` / `WITH` only, block DDL/DML/multiple statements, enforce `LIMIT 100`).
- [x] **5.6** Implement `app/prompts.py` (domain-agnostic grounded system prompt + live Silver schema/sample-row catalog injection) and `app/llm_router.py` (LiteLLM async streaming + tool-calling loop with max 2 SQL self-correction retries).
- [x] **5.7** Implement `POST /conversations/{id}/chat` SSE endpoint emitting `status`, `tool_call`, `tool_result`, `token`, `citations`, `done`, and `error` events, saving assistant messages and `citations_json` to Postgres.

### Phase 5 Test & Review Checkpoint
- Run `cd rag-engine && uv run uvicorn app.main:app --reload --port 8002`.
- Verify `GET /models` accurately detects your configured `.env` keys (`DEEPSEEK_API_KEY`, `GEMINI_API_KEY`, etc.).
- Test 3 question types against your 2 Excel + 5 PDF files (via Swagger / `curl -N`):
  1. **PDF-only semantic question** (verify `search_documents` + filename/page citations).
  2. **Excel calculation/aggregation question** (verify `query_tabular_data` + DuckDB SQL + accurate numbers).
  3. **Cross-source question** (uses both PDF context and Excel SQL).
- Switch `model_id` across at least **2 providers** (e.g., DeepSeek $\leftrightarrow$ Gemini) in the same conversation and verify tool calling & SSE streaming work consistently.
- **Revise if needed**: Tune system prompt, SQL retry behavior, or citation payload shape.

---

## Phase 6 — Frontend UI (`ui/`): Chat Workspace
**Goal**: Replace the `AI Chat` placeholder tab with the full streaming Chat Workspace connected to `rag-engine/`.

### Tasks
- [x] **6.1** Create typed `src/api/ragClient.ts` for conversations, models, and SSE chat streaming.
- [x] **6.2** Build **Chat Workspace**:
  - Conversation sidebar (create, switch, delete threads).
  - Top bar **AI Model Switcher dropdown** (grouped/badged by provider, disabling unconfigured models).
  - SSE streaming message renderer (Markdown + tables + live tool status indicator).
  - Expandable **Citations Cards** showing PDF filename/page snippets and executed DuckDB SQL + result table preview.

### Phase 6 Test & Review Checkpoint
- Run `ui`, `data-engine`, `rag-engine`, `minio`, and `postgres`.
- Ask questions in the browser across your 2 Excel + 5 PDF files, switch AI models mid-conversation, inspect SQL/PDF citations, and refresh the browser to confirm history persists.
- **Revise if needed**: Polish chat UX, error states, or citation layout before containerizing.

---

## Phase 7 — Full Docker Integration & Final Verification
**Goal**: Containerize `data-engine`, `rag-engine`, and `ui`, verify full `docker compose` startup behind Nginx, and document usage.

### Tasks
- [x] **7.1** Create production `Dockerfile`s for `data-engine/`, `rag-engine/`, and `ui/`.
- [x] **7.2** Verify `docker compose --profile full up --build` starts all services (`minio`, `postgres`, `data-engine`, `rag-engine`, `ui`, `nginx`) cleanly with health checks.
- [x] **7.3** Create `README.md` with setup instructions for both full Docker mode and local hot-reload dev mode.
- [x] **7.4** Run end-to-end smoke check through Nginx (`http://localhost:3000`): upload $\rightarrow$ inspect $\rightarrow$ multi-model chat $\rightarrow$ delete.

### Phase 7 Test & Review Checkpoint
- Run `docker compose --profile full up --build` from a clean state.
- Open `http://localhost:3000` and confirm all features work seamlessly through the single-origin Nginx proxy.

---

## Phase 8 — Smart Excel Headers & Silver HITL Review
**Goal**: Upgrade Excel parsing for multi-row merged headers & locale-aware numbers, and add an inline Human-in-the-Loop (`needs_review` $\rightarrow$ `verified`) Review & Edit Schema workflow across `data-engine`, `rag-engine`, and `ui`.

### Tasks
- [x] **8.1** Add Postgres schema extensions (`review_status`, `document_note`, `header_rows_json`, `mapping_override_json`, `data_engine.silver_mapping_presets`) in `infra/postgres/init.sql` and safe startup migrations in `data-engine/app/db.py`.
- [x] **8.2** Upgrade `data-engine/app/parsers/excel_parser.py` for multi-row merged header detection, locale-aware numeric parsing (`14,042.62` and `102,72`, safe `NULL` on explicit cast), and saved preset re-application on re-ingest/re-upload.
- [x] **8.3** Add `GET /files/{file_id}/raw-preview` and `POST /files/{file_id}/confirm-silver` in `data-engine/` (with tests).
- [x] **8.4** Add `POST /schema/suggest` (LiteLLM) and inject `review_status` + PDF `document_note` into `rag-engine/` catalog prompts (plus `GET /catalog-status` / unverified table notice).
- [x] **8.5** Add `Verified` / `Needs Review` badges, inline `Review & Edit Schema` tab in `MedallionInspector`, and non-blocking unverified-table banner in `ChatWorkspaceView`.

### Phase 8 Test & Review Checkpoint
- Re-ingest or upload `samples/dept_budget_q1.xlsx` and verify multi-row headers produce real names (`department`, `planned_base_allocation_usd`, `planned_approved_cap_usd`, etc.) instead of `column_1..column_10`.
- Open **Review & Edit Schema**, test **Auto-Suggest with AI**, edit a column name/type, click **Confirm & Rebuild Silver**, and verify the badge turns `Verified`.

---

## Phase 9 — Gold Business Glossary, KPI Rules & Virtual Gold Views (TD-1)
**Goal**: Add a generic, user-managed semantic Gold layer (no hardcoded domain rules) spanning per-column meanings, dynamic Business Rules/Join Hints, and virtual DuckDB Gold SQL Views with DuckDB dry-run validation and AI drafting.

### Tasks
- [x] **9.1 — Postgres Schema & Safe Startup Migrations**:
  - Update `infra/postgres/init.sql` and `data-engine/app/db.py` (`ensure_schema_migrations()`) with `silver_tables.table_description`, `data_engine.gold_glossary_rules` (`rule_name`, `rule_type`, `target_tables`, `definition_text`, `formula_hint`, `enabled`), and `data_engine.gold_views` (`view_name`, `description`, `sql_query`, `enabled`, `columns_json`, `sample_rows_json`, `last_error`, `last_validated_at`).
- [x] **9.2 — `data-engine/` Column Descriptions & Gold Registry CRUD**:
  - Extend `SilverColumnInfo` and `ColumnMappingOverride` in `data-engine/app/models_registry.py` with `description: str = ""`, and persist column `description` through `excel_parser.py` & `confirm-silver` into `silver_tables.columns_json` and `silver_mapping_presets` (so `Re-ingest` preserves descriptions).
  - Add CRUD endpoints in `data-engine/app/main.py` & `db.py` for `/gold/rules` (`GET`, `POST`, `PUT /{id}`, `DELETE /{id}`) and `/gold/views` (`GET`, `POST`, `PUT /{id}`, `DELETE /{id}`).
- [x] **9.3 — `rag-engine/` Virtual Gold Views & DuckDB Dry-Run Validator**:
  - Update `rag-engine/app/tools/sql_query.py` to register all enabled `data_engine.gold_views` as `CREATE OR REPLACE TEMP VIEW "<view_name>" AS (<sql_query>)` after Silver Delta views, catching per-view errors gracefully (`last_error`) so one broken view never crashes unrelated chat SQL queries.
  - Add `POST /gold/views/validate` in `rag-engine/` running `validate_readonly_sql` + `LIMIT 5` against live DuckDB and returning detected column schemas, sample rows, or exact SQL errors.
- [x] **9.4 — `rag-engine/` AI Drafters & Semantic Catalog Injection**:
  - Add `POST /schema/draft-descriptions` (suggests column `description` from headers + sample rows) and `POST /gold/draft-view` (turns a plain-language KPI prompt into a read-only DuckDB Gold View `SELECT` SQL + description) in `rag-engine/app/llm_router.py` & `main.py`.
  - Update `rag-engine/app/prompts.py` & `db.py` to inject non-empty column `description`s, enabled `gold_glossary_rules`, and enabled `gold_views` (columns + sample rows) into the LLM system prompt.
- [x] **9.5 — `ui/` Column Meanings & Gold Glossary Workspace**:
  - Update `ui/src/api/dataClient.ts` and `ui/src/api/ragClient.ts` with typed endpoints for `/gold/rules`, `/gold/views`, `/gold/views/validate`, `/schema/draft-descriptions`, and `/gold/draft-view`.
  - Extend `ui/src/components/lakehouse/SchemaReviewPanel.tsx` with an editable `Description / Meaning` input per column and a **Draft Descriptions with AI** button.
  - Create `ui/src/components/lakehouse/GoldGlossaryPanel.tsx` and wire a 4th **Gold Glossary & KPIs** tab in `MedallionInspector.tsx` supporting dynamic add/edit/toggle/delete for Business Rules & Join Hints, plus Gold SQL Views with **Draft with AI** and live DuckDB **Test / Preview**.
- [x] **9.6 — Automated Tests & E2E KPI Verification**:
  - Add `data-engine/` and `rag-engine/` pytest tests covering column description preset persistence across `Re-ingest`, `/gold/rules` & `/gold/views` CRUD, DuckDB dry-run validation, virtual Gold view SQL execution, and broken-view isolation.
  - Run `ui` production build + Docker rebuild (`--profile full up --build -d --wait`) and verify end-to-end by adding an `overbudget` rule (`actual_actual_spend_usd > planned_approved_cap_usd`) in the UI/API and confirming AI Chat follows it accurately.

### Phase 9 Test & Review Checkpoint
- Add a Business Rule or Draft a Gold View in **Gold Glossary & KPIs** defining `overbudget` (`actual_actual_spend_usd > planned_approved_cap_usd`), click **Test / Preview**, save, and verify AI Chat answers *"show overbudget items"* without falsely flagging rows under `planned_approved_cap_usd`.
- Toggle the rule off or delete it and verify AI Chat behavior reflects only active rules.

---

## Tech Debt & Future Enhancements
- ~~**TD-1 — Gold Business Glossary & KPI Rules**~~ *(Promoted to **Phase 9** above).*
- [ ] **TD-2 — Vision/OCR Fallback for Scanned PDFs**: Process pages flagged `needs_ocr: true` using OCR or Vision LLM during Bronze $\rightarrow$ Silver.
- [ ] **TD-3 — Delta Snapshot Pinning & Fast Re-indexing**: Tag `rag.document_chunks.metadata_json` with the `gold/document_chunks` Delta transaction `version` and allow re-indexing `pgvector` directly from a Delta snapshot without re-parsing PDFs (e.g., when switching embedding models).
- [ ] **TD-4 — Retrieval & Model Eval Telemetry**: Record `latency_ms`, `sql_retries`, and retrieval score stats in `rag.messages.citations_json` (with optional export to Delta Lake for DuckDB eval analytics when benchmarking Cloud vs. local Ollama models).
- [ ] **TD-5 — Lightweight Intent Pre-Router**: Add an optional rules/intent pre-routing step (`numbers` / `passages` / `both`) before calling the LLM so `rag-engine` can skip unused tool schemas/catalog sections and lower latency on smaller local Ollama models.
