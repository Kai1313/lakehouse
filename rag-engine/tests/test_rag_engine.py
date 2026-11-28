import json

import pytest
from fastapi.testclient import TestClient

from app import db
from app.main import app
from app.tools.sql_query import execute_silver_sql, validate_readonly_sql
from app.tools.vector_search import search_documents


def test_sql_validator():
    assert "LIMIT 100" in validate_readonly_sql("SELECT * FROM my_table;")
    assert "LIMIT 100" in validate_readonly_sql("WITH cte AS (SELECT 1) SELECT * FROM cte")
    assert validate_readonly_sql("SELECT * FROM t LIMIT 15") == "SELECT * FROM t LIMIT 15"
    assert "LIMIT 100" in validate_readonly_sql("SELECT * FROM t LIMIT 500")

    # String literals containing SQL keywords should be allowed
    safe_str = validate_readonly_sql("SELECT * FROM t WHERE status = 'DELETE'")
    assert "WHERE status = 'DELETE'" in safe_str

    for bad_sql in [
        "",
        "DROP TABLE t",
        "DELETE FROM t WHERE id = 1",
        "INSERT INTO t VALUES (1)",
        "SELECT 1; DROP TABLE t",
        "ATTACH 'foo.db'",
        "SELECT * FROM delta_scan('s3://lakehouse/silver/tables/foo')",
    ]:
        with pytest.raises(ValueError):
            validate_readonly_sql(bad_sql)


def test_health_models_and_conversations_crud():
    with TestClient(app) as client:
        r_health = client.get("/health")
        assert r_health.status_code == 200
        assert r_health.json() == {"status": "ok", "postgres": True, "duckdb": True}

        r_models = client.get("/models")
        assert r_models.status_code == 200
        models_data = r_models.json()
        assert len(models_data["models"]) >= 5

        r_create = client.post("/conversations", json={"title": "__phase5_test_conv"})
        assert r_create.status_code == 201
        conv_id = r_create.json()["id"]

        r_get = client.get(f"/conversations/{conv_id}")
        assert r_get.status_code == 200
        assert r_get.json()["title"] == "__phase5_test_conv"

        r_del = client.delete(f"/conversations/{conv_id}")
        assert r_del.status_code == 200
        assert r_del.json()["deleted"] is True


def test_live_tools_and_streaming_chat():
    tables = db.list_silver_tables()
    if tables:
        tname = tables[0]["table_name"]
        sql_res = execute_silver_sql(f'SELECT COUNT(*) AS total_rows FROM "{tname}"', "Count rows")
        assert "error" not in sql_res, sql_res
        assert sql_res["rows"][0]["total_rows"] == tables[0]["row_count"]

    pdfs = db.list_ready_pdf_files()
    if pdfs:
        vec_res = search_documents("budget policy overview and document summary", top_k=3)
        assert "error" not in vec_res
        assert vec_res["count"] >= 1

    with TestClient(app) as client:
        models_resp = client.get("/models").json()
        configured_models = [m["id"] for m in models_resp["models"] if m["configured"]]
        if not configured_models:
            pytest.skip("No configured LLM API keys in .env")

        # Create a temporary conversation and test up to 2 configured models (e.g., DeepSeek + Gemini)
        conv_id = client.post("/conversations", json={"title": "New Conversation"}).json()["id"]
        try:
            for model_id in configured_models[:2]:
                prompt = (
                    f'How many rows are in table "{tables[0]["table_name"]}"?'
                    if tables
                    else "Summarize what documents are in the Lakehouse."
                )
                with client.stream(
                    "POST",
                    f"/conversations/{conv_id}/chat",
                    json={"message": prompt, "model_id": model_id},
                ) as resp:
                    assert resp.status_code == 200
                    body = resp.read().decode("utf-8")
                    assert "event: done" in body, f"Missing done event for {model_id}: {body}"
                    assert "event: error" not in body, f"Error event for {model_id}: {body}"

            conv_detail = client.get(f"/conversations/{conv_id}").json()
            assert len(conv_detail["messages"]) >= 2
            assert conv_detail["title"] != "New Conversation"
        finally:
            client.delete(f"/conversations/{conv_id}")


def test_catalog_status_and_schema_suggest(monkeypatch):
    async def fake_suggest_silver_schema(**kwargs):
        return {
            "header_rows": [3, 4],
            "columns": [
                {
                    "index": 0,
                    "name": "planned_allocation_usd",
                    "type": "BIGINT",
                    "keep": True,
                    "reason": "Merged Planned + Allocation currency column",
                }
            ],
        }

    monkeypatch.setattr("app.main.suggest_silver_schema", fake_suggest_silver_schema)

    with TestClient(app) as client:
        r_status = client.get("/catalog-status")
        assert r_status.status_code == 200
        status_data = r_status.json()
        assert isinstance(status_data["total_tables"], int)
        assert isinstance(status_data["total_pdfs"], int)
        assert isinstance(status_data["unverified_tables"], list)
        assert isinstance(status_data["verified_tables"], list)

        models_resp = client.get("/models").json()
        configured = [m["id"] for m in models_resp["models"] if m["configured"]]
        if not configured:
            pytest.skip("No configured LLM API keys in .env")

        r_suggest = client.post(
            "/schema/suggest",
            json={
                "model_id": configured[0],
                "filename": "report.xlsx",
                "sheet_name": "Sheet1",
                "raw_rows": [["Title"], ["Planned"], ["Allocation (USD)"], [50000]],
                "detected_header_rows": [1, 2],
                "current_columns": [{"index": 0, "name": "planned_allocation_usd", "original_name": "Planned / Allocation (USD)", "type": "BIGINT"}],
            },
        )
        assert r_suggest.status_code == 200
        s_data = r_suggest.json()
        assert s_data["header_rows"] == [3, 4]
        assert s_data["columns"][0]["name"] == "planned_allocation_usd"


def test_gold_views_validate_execute_and_drafting(monkeypatch):
    from app.prompts import build_system_prompt
    from app.tools.sql_query import validate_gold_view_sql

    assert validate_readonly_sql("SELECT * FROM t", enforce_limit=False) == "SELECT * FROM t"

    async def fake_draft_desc(**kwargs):
        return {
            "table_description": "Budget monitoring table",
            "columns": [{"index": 0, "description": "Agency name"}],
        }

    async def fake_draft_view(**kwargs):
        return {
            "view_name": "gold_overbudget_test",
            "description": "Rows exceeding planned fund usage",
            "sql_query": "SELECT 1 AS row_id",
        }

    monkeypatch.setattr("app.main.draft_column_descriptions", fake_draft_desc)
    monkeypatch.setattr("app.main.draft_gold_view", fake_draft_view)

    tables = db.list_silver_tables()
    rule_name = "__phase9_rag_rule"
    healthy_view = "__phase9_healthy_view"
    broken_view = "__phase9_broken_view"

    with db.get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("DELETE FROM data_engine.gold_glossary_rules WHERE rule_name = %s", (rule_name,))
            cur.execute("DELETE FROM data_engine.gold_views WHERE view_name IN (%s, %s)", (healthy_view, broken_view))
            cur.execute(
                """
                INSERT INTO data_engine.gold_glossary_rules (rule_name, rule_type, target_tables, definition_text, formula_hint, enabled)
                VALUES (%s, 'kpi_rule', '[]'::jsonb, 'Test phase 9 overbudget rule', 'a > b', TRUE)
                """,
                (rule_name,),
            )
            if tables:
                tname = tables[0]["table_name"].replace('"', '""')
                cur.execute(
                    """
                    INSERT INTO data_engine.gold_views (view_name, description, sql_query, enabled, columns_json, sample_rows_json)
                    VALUES (%s, 'Healthy Gold view test', %s, TRUE, '[{"name": "row_flag", "type": "INTEGER"}]'::jsonb, '[{"row_flag": 1}]'::jsonb)
                    """,
                    (healthy_view, f'SELECT 1 AS row_flag FROM "{tname}" LIMIT 2'),
                )
            cur.execute(
                """
                INSERT INTO data_engine.gold_views (view_name, description, sql_query, enabled)
                VALUES (%s, 'Broken Gold view test', 'SELECT * FROM nonexistent_silver_xyz', TRUE)
                """,
                (broken_view,),
            )
        conn.commit()

    try:
        prompt_text = build_system_prompt()
        assert rule_name in prompt_text
        assert "Test phase 9 overbudget rule" in prompt_text
        if tables:
            assert healthy_view in prompt_text

            # Running a query against healthy_view succeeds even though broken_view is invalid
            exec_res = execute_silver_sql(f'SELECT COUNT(*) AS cnt FROM "{healthy_view}"', "Check healthy Gold view")
            assert "error" not in exec_res, exec_res
            assert exec_res["rows"][0]["cnt"] >= 1

            # Verify broken view recorded last_error cleanly
            broken_rows = [v for v in db.list_gold_views(enabled_only=True) if v["view_name"] == broken_view]
            assert broken_rows and broken_rows[0]["last_error"]

        with TestClient(app) as client:
            if tables:
                r_val = client.post("/gold/views/validate", json={"sql_query": f'SELECT * FROM "{tables[0]["table_name"]}"'})
                assert r_val.status_code == 200
                val_data = r_val.json()
                assert val_data["valid"] is True
                assert len(val_data["columns"]) >= 1

            r_bad = client.post("/gold/views/validate", json={"sql_query": "DROP TABLE foo"})
            assert r_bad.status_code == 200
            assert r_bad.json()["valid"] is False

            models_resp = client.get("/models").json()
            configured = [m["id"] for m in models_resp["models"] if m["configured"]]
            if configured:
                r_desc = client.post(
                    "/schema/draft-descriptions",
                    json={
                        "model_id": configured[0],
                        "filename": "test.xlsx",
                        "sheet_name": "Sheet1",
                        "columns": [{"index": 0, "name": "department", "type": "VARCHAR"}],
                        "sample_rows": [["Engineering"]],
                    },
                )
                assert r_desc.status_code == 200
                assert r_desc.json()["table_description"] == "Budget monitoring table"

                r_dv = client.post(
                    "/gold/draft-view",
                    json={"model_id": configured[0], "prompt": "Compare planned vs actual"},
                )
                assert r_dv.status_code == 200
                assert r_dv.json()["view_name"] == "gold_overbudget_test"

            # Verify real draft_gold_view serializes Postgres UUID rules cleanly
            import asyncio
            from types import SimpleNamespace
            from app.llm_router import draft_gold_view as real_draft_gold_view

            async def fake_acompletion(**kwargs):
                msg = SimpleNamespace(
                    content=json.dumps(
                        {
                            "view_name": "monitoring_overbudget",
                            "description": "Checks overbudget rows",
                            "sql_query": "SELECT 1 AS ok",
                        }
                    )
                )
                return SimpleNamespace(choices=[SimpleNamespace(message=msg)])

            monkeypatch.setattr("app.llm_router.litellm.acompletion", fake_acompletion)
            drafted = asyncio.run(
                real_draft_gold_view(model_id="deepseek/deepseek-chat", user_prompt="Overbudget")
            )
            assert drafted["view_name"] == "gold_monitoring_overbudget"
    finally:
        with db.get_conn() as conn:
            with conn.cursor() as cur:
                cur.execute("DELETE FROM data_engine.gold_glossary_rules WHERE rule_name = %s", (rule_name,))
                cur.execute("DELETE FROM data_engine.gold_views WHERE view_name IN (%s, %s)", (healthy_view, broken_view))
            conn.commit()
