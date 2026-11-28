import hashlib
from contextlib import asynccontextmanager
from pathlib import Path
from uuid import UUID, uuid4

import psycopg
from fastapi import BackgroundTasks, FastAPI, File, HTTPException, Query, UploadFile, status
from fastapi.middleware.cors import CORSMiddleware

from app import db, storage
from app.config import settings
from app.models_registry import (
    ConfirmSilverRequest,
    FileChunksResponse,
    FileRawPreviewResponse,
    FileRecord,
    GoldRuleCreate,
    GoldRuleInfo,
    GoldRuleUpdate,
    GoldViewCreate,
    GoldViewInfo,
    GoldViewUpdate,
    HealthResponse,
    RawSheetPreview,
    SilverTableInfo,
    TablePreviewResponse,
    UploadItemResult,
    UploadResponse,
)
from app.parsers.excel_parser import (
    extract_raw_excel_preview,
    ingest_excel_bytes,
    read_delta_preview,
    sanitize_identifier,
)
from app.workers.ingest_pipeline import process_file, purge_file_silver_gold

EXCEL_EXTENSIONS = {".xlsx", ".xls"}
PDF_EXTENSIONS = {".pdf"}


@asynccontextmanager
async def lifespan(_app: FastAPI):
    db.ensure_schema_migrations()
    storage.ensure_bucket_exists()
    yield


app = FastAPI(
    title="Lakehouse Data Management Engine",
    version="0.1.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


def _detect_file_type(filename: str) -> str:
    ext = Path(filename).suffix.lower()
    if ext in EXCEL_EXTENSIONS:
        return "excel"
    if ext in PDF_EXTENSIONS:
        return "pdf"
    raise HTTPException(
        status_code=status.HTTP_400_BAD_REQUEST,
        detail=f"Unsupported file extension for '{filename}'. Allowed: .xlsx, .xls, .pdf",
    )


def _content_type_for(filename: str) -> str:
    ext = Path(filename).suffix.lower()
    if ext == ".pdf":
        return "application/pdf"
    if ext == ".xlsx":
        return "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    if ext == ".xls":
        return "application/vnd.ms-excel"
    return "application/octet-stream"


@app.get("/health", response_model=HealthResponse)
def health_check():
    pg_ok = db.ping_db()
    minio_ok = storage.ping_storage()
    return HealthResponse(
        status="ok" if (pg_ok and minio_ok) else "degraded",
        postgres=pg_ok,
        minio=minio_ok,
    )


@app.post("/files/upload", response_model=UploadResponse, status_code=status.HTTP_202_ACCEPTED)
async def upload_files(
    background_tasks: BackgroundTasks,
    files: list[UploadFile] = File(...),
):
    if not files:
        raise HTTPException(status_code=400, detail="No files provided.")

    results: list[UploadItemResult] = []

    for upload in files:
        filename = Path(upload.filename or "unnamed").name
        file_type = _detect_file_type(filename)
        raw_bytes = await upload.read()
        if not raw_bytes:
            raise HTTPException(status_code=400, detail=f"File '{filename}' is empty.")

        file_hash = hashlib.sha256(raw_bytes).hexdigest()

        # 1. Exact SHA-256 deduplication against already-ready files
        existing_hash = db.get_ready_file_by_hash(file_hash)
        if existing_hash:
            results.append(
                UploadItemResult(
                    file_id=existing_hash["id"],
                    filename=existing_hash["filename"],
                    file_type=existing_hash["file_type"],
                    file_hash=existing_hash["file_hash"],
                    status=existing_hash["status"],
                    action="skipped_duplicate",
                    bronze_uri=existing_hash["bronze_uri"],
                )
            )
            continue

        # 2. If same filename already exists with a different hash, purge & replace cleanly
        action = "queued"
        prior_same_name = db.get_files_by_filename(filename)
        if prior_same_name:
            action = "replaced"
            for old in prior_same_name:
                purge_file_silver_gold(old["id"])
                storage.delete_prefix(f"bronze/{old['id']}/")
                db.delete_file_record(old["id"])

        file_id = uuid4()
        bronze_key = f"bronze/{file_id}/{filename}"
        bronze_uri = storage.upload_bytes(
            bronze_key,
            raw_bytes,
            content_type=_content_type_for(filename),
        )

        record = db.create_file_record(
            file_id=file_id,
            filename=filename,
            file_type=file_type,
            file_hash=file_hash,
            file_size_bytes=len(raw_bytes),
            bronze_uri=bronze_uri,
            status="bronze",
        )

        background_tasks.add_task(process_file, file_id)

        results.append(
            UploadItemResult(
                file_id=record["id"],
                filename=record["filename"],
                file_type=record["file_type"],
                file_hash=record["file_hash"],
                status=record["status"],
                action=action,
                bronze_uri=record["bronze_uri"],
            )
        )

    return UploadResponse(items=results)


@app.get("/files", response_model=list[FileRecord])
def get_files():
    return db.list_files()


@app.get("/files/{file_id}", response_model=FileRecord)
def get_file(file_id: UUID):
    row = db.get_file_by_id(file_id)
    if not row:
        raise HTTPException(status_code=404, detail="File not found.")
    tables = db.get_silver_tables_for_file(file_id)
    row["silver_tables"] = [t["table_name"] for t in tables]
    return row


@app.post("/files/{file_id}/reingest", response_model=FileRecord, status_code=status.HTTP_202_ACCEPTED)
def reingest_file(file_id: UUID, background_tasks: BackgroundTasks):
    row = db.get_file_by_id(file_id)
    if not row:
        raise HTTPException(status_code=404, detail="File not found.")
    updated = db.update_file_status(file_id, "bronze", error_message=None)
    background_tasks.add_task(process_file, file_id)
    tables = db.get_silver_tables_for_file(file_id)
    updated["silver_tables"] = [t["table_name"] for t in tables]
    return updated


@app.delete("/files/{file_id}")
def delete_file(file_id: UUID):
    row = db.get_file_by_id(file_id)
    if not row:
        raise HTTPException(status_code=404, detail="File not found.")

    purge_file_silver_gold(file_id)
    storage.delete_prefix(f"bronze/{file_id}/")
    db.delete_file_record(file_id)
    return {"deleted": True, "file_id": str(file_id), "filename": row["filename"]}


@app.get("/tables", response_model=list[SilverTableInfo])
def get_tables():
    return db.list_silver_tables()


@app.get("/tables/{table_name}/preview", response_model=TablePreviewResponse)
def preview_table(table_name: str, limit: int = Query(default=20, ge=1, le=200)):
    table_info = db.get_silver_table_by_name(table_name)
    if not table_info:
        raise HTTPException(status_code=404, detail=f"Silver table '{table_name}' not found.")

    rows = read_delta_preview(table_info["delta_uri"], limit=limit)
    return TablePreviewResponse(
        table_name=table_info["table_name"],
        row_count=table_info["row_count"],
        review_status=table_info.get("review_status", "needs_review"),
        columns=table_info["columns_json"],
        rows=rows,
    )


@app.get("/files/{file_id}/raw-preview", response_model=FileRawPreviewResponse)
def get_raw_preview(file_id: UUID, rows: int = Query(default=15, ge=5, le=40)):
    row = db.get_file_by_id(file_id)
    if not row:
        raise HTTPException(status_code=404, detail="File not found.")

    if row["file_type"] != "excel":
        return FileRawPreviewResponse(
            file_id=row["id"],
            filename=row["filename"],
            file_type=row["file_type"],
            review_status=row.get("review_status", "needs_review"),
            document_note=row.get("document_note", ""),
            sheets=[],
        )

    raw_bytes = storage.download_bytes(row["bronze_uri"])
    raw_sheets = extract_raw_excel_preview(row["filename"], raw_bytes, max_rows=rows)
    silver_by_sheet = {t["sheet_name"]: t for t in db.get_silver_tables_for_file(file_id)}

    sheets_out: list[RawSheetPreview] = []
    for sh in raw_sheets:
        st = silver_by_sheet.get(sh["sheet_name"])
        header_rows = (
            st["header_rows_json"]
            if (st and st.get("header_rows_json"))
            else sh["detected_header_rows"]
        )
        sheets_out.append(
            RawSheetPreview(
                sheet_name=sh["sheet_name"],
                total_raw_rows=sh["total_raw_rows"],
                rows=sh["rows"],
                detected_header_rows=header_rows,
                table_name=st["table_name"] if st else None,
                review_status=st.get("review_status", "needs_review") if st else "needs_review",
                table_description=st.get("table_description", "") if st else "",
                columns=st["columns_json"] if st else [],
            )
        )

    return FileRawPreviewResponse(
        file_id=row["id"],
        filename=row["filename"],
        file_type=row["file_type"],
        review_status=row.get("review_status", "needs_review"),
        document_note=row.get("document_note", ""),
        sheets=sheets_out,
    )


@app.post("/files/{file_id}/confirm-silver", response_model=FileRecord)
def confirm_silver(file_id: UUID, body: ConfirmSilverRequest):
    row = db.get_file_by_id(file_id)
    if not row:
        raise HTTPException(status_code=404, detail="File not found.")

    if row["file_type"] == "pdf":
        updated = db.update_file_review(
            file_id,
            review_status="verified",
            document_note=(body.document_note or "").strip(),
        )
        updated["silver_tables"] = []
        return updated

    if row["file_type"] != "excel":
        raise HTTPException(status_code=400, detail="Unsupported file type for Silver confirmation.")

    raw_bytes = storage.download_bytes(row["bronze_uri"])
    existing_presets = db.get_mapping_presets_for_filename(row["filename"])
    overrides_dict: dict[str, dict] = dict(existing_presets)

    for ov in body.sheet_overrides:
        ov_dict = ov.model_dump()
        overrides_dict[ov.sheet_name] = ov_dict
        db.save_mapping_preset(row["filename"], ov.sheet_name, ov_dict)

    purge_file_silver_gold(file_id)
    tables = ingest_excel_bytes(
        source_file_id=file_id,
        filename=row["filename"],
        raw_bytes=raw_bytes,
        sheet_overrides=overrides_dict,
        review_status="verified",
    )
    if not tables:
        raise HTTPException(status_code=400, detail="No non-empty sheets remained after applying mapping.")

    metadata = {
        "sheets_count": len(tables),
        "total_rows": sum(t["row_count"] for t in tables),
        "tables": [t["table_name"] for t in tables],
    }
    updated = db.update_file_status(
        file_id,
        "ready",
        error_message=None,
        metadata_json=metadata,
        review_status="verified",
    )
    if body.document_note is not None:
        updated = db.update_file_review(
            file_id,
            review_status="verified",
            document_note=body.document_note.strip(),
        )
    updated["silver_tables"] = [t["table_name"] for t in tables]
    return updated


@app.get("/files/{file_id}/chunks", response_model=FileChunksResponse)
def get_file_chunks(
    file_id: UUID,
    limit: int = Query(default=100, ge=1, le=500),
    page: int | None = Query(default=None, ge=1),
):
    row = db.get_file_by_id(file_id)
    if not row:
        raise HTTPException(status_code=404, detail="File not found.")
    total, chunks = db.get_document_chunks(file_id, limit=limit, page=page)
    return FileChunksResponse(
        file_id=row["id"],
        filename=row["filename"],
        total_chunks=total,
        chunks=chunks,
    )


# ============================================================================
# Phase 9: Gold Glossary Rules & Virtual Gold Views CRUD
# ============================================================================


@app.get("/gold/rules", response_model=list[GoldRuleInfo])
def get_gold_rules():
    return db.list_gold_rules()


@app.post("/gold/rules", response_model=GoldRuleInfo, status_code=status.HTTP_201_CREATED)
def create_gold_rule(body: GoldRuleCreate):
    try:
        return db.create_gold_rule(
            rule_name=body.rule_name.strip(),
            rule_type=body.rule_type,
            target_tables=[t.strip() for t in body.target_tables if t.strip()],
            definition_text=body.definition_text.strip(),
            formula_hint=body.formula_hint.strip(),
            enabled=body.enabled,
        )
    except psycopg.errors.UniqueViolation as exc:
        raise HTTPException(status_code=409, detail=f"Rule '{body.rule_name}' already exists.") from exc


@app.put("/gold/rules/{rule_id}", response_model=GoldRuleInfo)
def update_gold_rule(rule_id: UUID, body: GoldRuleUpdate):
    if not db.get_gold_rule(rule_id):
        raise HTTPException(status_code=404, detail="Gold rule not found.")
    try:
        updated = db.update_gold_rule(
            rule_id,
            rule_name=body.rule_name.strip() if body.rule_name is not None else None,
            rule_type=body.rule_type,
            target_tables=[t.strip() for t in body.target_tables if t.strip()]
            if body.target_tables is not None
            else None,
            definition_text=body.definition_text.strip() if body.definition_text is not None else None,
            formula_hint=body.formula_hint.strip() if body.formula_hint is not None else None,
            enabled=body.enabled,
        )
        return updated
    except psycopg.errors.UniqueViolation as exc:
        raise HTTPException(status_code=409, detail=f"Rule '{body.rule_name}' already exists.") from exc


@app.delete("/gold/rules/{rule_id}")
def delete_gold_rule(rule_id: UUID):
    if not db.delete_gold_rule(rule_id):
        raise HTTPException(status_code=404, detail="Gold rule not found.")
    return {"deleted": True, "id": str(rule_id)}


@app.get("/gold/views", response_model=list[GoldViewInfo])
def get_gold_views():
    return db.list_gold_views()


@app.post("/gold/views", response_model=GoldViewInfo, status_code=status.HTTP_201_CREATED)
def create_gold_view(body: GoldViewCreate):
    clean_name = sanitize_identifier(body.view_name, fallback="gold_view")
    try:
        return db.create_gold_view(
            view_name=clean_name,
            description=body.description.strip(),
            sql_query=body.sql_query.strip(),
            enabled=body.enabled,
            columns_json=body.columns_json,
            sample_rows_json=body.sample_rows_json,
            last_error=body.last_error,
            mark_validated=body.mark_validated,
        )
    except psycopg.errors.UniqueViolation as exc:
        raise HTTPException(status_code=409, detail=f"Gold view '{clean_name}' already exists.") from exc


@app.put("/gold/views/{view_id}", response_model=GoldViewInfo)
def update_gold_view(view_id: UUID, body: GoldViewUpdate):
    if not db.get_gold_view(view_id):
        raise HTTPException(status_code=404, detail="Gold view not found.")
    clean_name = sanitize_identifier(body.view_name, fallback="gold_view") if body.view_name is not None else None
    try:
        return db.update_gold_view(
            view_id,
            view_name=clean_name,
            description=body.description.strip() if body.description is not None else None,
            sql_query=body.sql_query.strip() if body.sql_query is not None else None,
            enabled=body.enabled,
            columns_json=body.columns_json,
            sample_rows_json=body.sample_rows_json,
            last_error=body.last_error,
            clear_last_error=body.clear_last_error,
            mark_validated=body.mark_validated,
        )
    except psycopg.errors.UniqueViolation as exc:
        raise HTTPException(status_code=409, detail=f"Gold view '{clean_name}' already exists.") from exc


@app.delete("/gold/views/{view_id}")
def delete_gold_view(view_id: UUID):
    if not db.delete_gold_view(view_id):
        raise HTTPException(status_code=404, detail="Gold view not found.")
    return {"deleted": True, "id": str(view_id)}
