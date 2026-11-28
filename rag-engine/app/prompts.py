import json
from typing import Any

from app import db
from app.config import settings

BASE_SYSTEM_PROMPT = """You are a grounded Lakehouse AI Assistant that answers questions strictly using data ingested into the user's Data Lakehouse.

You have access to two retrieval tools:
1. `search_documents(query, filename?, top_k?)`: Semantic vector search over PDF documents (policies, manuals, reports, notes). Always use this for text, definitions, rules, or qualitative PDF questions.
2. `query_tabular_data(sql, explanation)`: Read-only DuckDB SQL over Silver Delta tables extracted from Excel workbooks. Always use this for counts, sums, averages, filtering, comparisons, or exact spreadsheet lookups—never guess or calculate spreadsheet math in your head.

Rules:
- Only state facts, figures, and rules observed in tool results. If the Lakehouse does not contain the answer, say so clearly.
- If a SQL query returns an error, inspect the error and column names carefully and retry with corrected SQL.
- Cite your sources clearly: mention the PDF filename and page number for document answers, and summarize the queried Silver table / key figures for tabular answers.
- Reply in the same language as the user's question (for example, Indonesian or English).
"""


def _format_col_desc(col: dict[str, Any]) -> str:
    desc = (col.get("description") or "").strip()
    meaning = f"; meaning: '{desc}'" if desc else ""
    return f"{col['name']} ({col['type']}; header: '{col['original_name']}'{meaning})"


def _format_silver_catalog(tables: list[dict[str, Any]]) -> str:
    if not tables:
        return "Silver Excel Tables: (none loaded yet)"

    lines = ["### Available Silver Excel Tables (for `query_tabular_data` DuckDB SQL)"]
    for tbl in tables:
        status_tag = "VERIFIED" if tbl.get("review_status") == "verified" else "NEEDS_REVIEW"
        cols_desc = ", ".join(_format_col_desc(c) for c in (tbl.get("columns_json") or []))
        table_desc = (tbl.get("table_description") or "").strip()
        desc_line = f"\n  Description: {table_desc}" if table_desc else ""
        samples = json.dumps(tbl.get("sample_rows_json") or [], ensure_ascii=False)
        lines.append(
            f"- Table `{tbl['table_name']}` [{status_tag}] (from `{tbl['original_filename']}`, sheet `{tbl['sheet_name']}`, {tbl['row_count']} rows){desc_line}\n"
            f"  Columns: {cols_desc}\n"
            f"  Sample rows: {samples}"
        )
    return "\n".join(lines)


def _format_gold_rules(rules: list[dict[str, Any]]) -> str:
    if not rules:
        return ""
    lines = [
        "### Active Business Glossary & KPI Rules (HIGHEST PRIORITY — MUST OBEY)",
        "When calculating KPIs, filtering metrics, or joining tables, obey these user-confirmed domain rules strictly — even if earlier messages in the conversation used an older or conflicting formula:",
    ]
    for r in rules:
        targets = ", ".join(r.get("target_tables") or [])
        target_str = f" [tables: {targets}]" if targets else ""
        hint = (r.get("formula_hint") or "").strip()
        hint_str = f" | Formula/SQL hint: `{hint}`" if hint else ""
        lines.append(f"- [{r.get('rule_type', 'kpi_rule')}] **{r['rule_name']}**{target_str}: {r['definition_text']}{hint_str}")
    return "\n".join(lines)


def _format_gold_views(views: list[dict[str, Any]]) -> str:
    healthy = [v for v in views if not v.get("last_error")]
    if not healthy:
        return ""
    lines = [
        "### Available Curated Gold SQL Views (for `query_tabular_data` DuckDB SQL)",
        "Prefer querying these pre-verified Gold views whenever they match the user's KPI or analytical question:",
    ]
    for v in healthy:
        cols_desc = ", ".join(
            f"{c.get('name')} ({c.get('type', 'UNKNOWN')})" for c in (v.get("columns_json") or [])
        )
        samples = json.dumps(v.get("sample_rows_json") or [], ensure_ascii=False)
        lines.append(
            f"- View `{v['view_name']}`: {v.get('description') or 'User-defined Gold analytical view'}\n"
            f"  Columns: {cols_desc or '(run SELECT * to inspect)'}\n"
            f"  Sample rows: {samples}"
        )
    return "\n".join(lines)


def _format_pdf_catalog(pdfs: list[dict[str, Any]]) -> str:
    if not pdfs:
        return "Ready PDF Documents: (none loaded yet)"

    lines = ["### Available PDF Documents (for `search_documents` vector search)"]
    for pdf in pdfs:
        meta = pdf.get("metadata_json") or {}
        pages = meta.get("page_count", "?")
        chunks = meta.get("chunk_count", "?")
        note = (pdf.get("document_note") or "").strip()
        note_str = f" — Context note: {note}" if note else ""
        lines.append(f"- `{pdf['filename']}` ({pages} pages, {chunks} chunks){note_str}")
    return "\n".join(lines)


def build_system_prompt() -> str:
    base = settings.default_system_prompt.strip() or BASE_SYSTEM_PROMPT.strip()
    tables = db.list_silver_tables()
    rules = db.list_gold_rules(enabled_only=True)
    gold_views = db.list_gold_views(enabled_only=True)
    pdfs = db.list_ready_pdf_files()

    sections = [base]
    rules_sec = _format_gold_rules(rules)
    if rules_sec:
        sections.append(rules_sec)
    gold_views_sec = _format_gold_views(gold_views)
    if gold_views_sec:
        sections.append(gold_views_sec)
    sections.append(_format_silver_catalog(tables))
    sections.append(_format_pdf_catalog(pdfs))
    return "\n\n".join(sections)
