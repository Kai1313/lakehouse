from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, Field


class HealthResponse(BaseModel):
    status: str
    postgres: bool
    duckdb: bool


class ModelOption(BaseModel):
    id: str
    label: str
    provider: str
    configured: bool
    supports_tools: bool = True


class ModelsResponse(BaseModel):
    models: list[ModelOption]
    default_model_id: str | None = None


class ConversationCreate(BaseModel):
    title: str = "New Conversation"
    model_id: str | None = None


class ConversationSummary(BaseModel):
    id: UUID
    title: str
    model_id: str | None = None
    created_at: datetime
    updated_at: datetime


class MessageRecord(BaseModel):
    id: UUID
    conversation_id: UUID
    role: str
    content: str
    model_id: str | None = None
    citations_json: dict[str, Any] | list[Any] = Field(default_factory=dict)
    created_at: datetime


class ConversationDetail(ConversationSummary):
    messages: list[MessageRecord] = Field(default_factory=list)


class ChatRequest(BaseModel):
    message: str = Field(min_length=1)
    model_id: str = Field(min_length=1)


class CatalogStatusResponse(BaseModel):
    total_tables: int
    total_pdfs: int
    unverified_tables: list[str] = Field(default_factory=list)
    verified_tables: list[str] = Field(default_factory=list)


class SchemaSuggestRequest(BaseModel):
    model_id: str = Field(min_length=1)
    filename: str
    sheet_name: str
    raw_rows: list[list[Any]]
    detected_header_rows: list[int] = Field(default_factory=list)
    current_columns: list[dict[str, Any]] = Field(default_factory=list)


class SuggestedColumn(BaseModel):
    index: int
    name: str
    type: str = "VARCHAR"
    keep: bool = True
    reason: str = ""


class SchemaSuggestResponse(BaseModel):
    header_rows: list[int]
    columns: list[SuggestedColumn]


class GoldViewValidateRequest(BaseModel):
    sql_query: str = Field(min_length=1)


class GoldViewValidateResponse(BaseModel):
    valid: bool
    sql_query: str
    columns: list[dict[str, Any]] = Field(default_factory=list)
    sample_rows: list[dict[str, Any]] = Field(default_factory=list)
    error: str | None = None


class SchemaDescriptionDraftRequest(BaseModel):
    model_id: str = Field(min_length=1)
    filename: str
    sheet_name: str
    columns: list[dict[str, Any]] = Field(default_factory=list)
    sample_rows: list[list[Any]] = Field(default_factory=list)


class ColumnDescriptionDraft(BaseModel):
    index: int
    description: str = ""


class SchemaDescriptionDraftResponse(BaseModel):
    table_description: str = ""
    columns: list[ColumnDescriptionDraft] = Field(default_factory=list)


class GoldViewDraftRequest(BaseModel):
    model_id: str = Field(min_length=1)
    prompt: str = Field(min_length=1)


class GoldViewDraftResponse(BaseModel):
    view_name: str
    description: str
    sql_query: str
