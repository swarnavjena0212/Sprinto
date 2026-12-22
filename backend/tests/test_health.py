"""1. Health endpoint and 2. database connection, including failure cases."""

from sqlalchemy import text


def test_health_ok(client):
    res = client.get("/api/v1/health")
    assert res.status_code == 200
    body = res.json()
    assert body["status"] == "ok"
    assert body["backend"] == "ok"
    assert body["database"] == "ok"


def test_database_connection_and_migration_applied(db):
    assert db.execute(text("SELECT 1")).scalar() == 1
    assert db.execute(text("SELECT version_num FROM alembic_version")).scalar() == "0014_style_guides"
    tables = set(
        db.execute(text("SELECT tablename FROM pg_tables WHERE schemaname = 'public'")).scalars()
    )
    assert {
        "companies", "discovery_sources", "evidence", "icp_assessments", "assessment_evidence",
        "buying_signals", "contacts", "workflow_executions", "human_decisions", "outreach_drafts",
        "outreach_draft_versions", "disagreement_scores", "outreach_sends", "outreach_events", "email_quality_scores",
        "meetings", "meeting_reschedules", "pipeline_runs", "draft_previews", "draft_feedback",
    } <= tables


def test_timestamps_are_utc(client, db):
    assert db.execute(text("SELECT extract(timezone FROM now())")).scalar() == 0
    created = client.post("/api/v1/companies", json={"website_url": "utc-check.io"}).json()
    assert created["created_at"].endswith(("+00:00", "Z"))


def test_health_reports_database_down(broken_db_client):
    res = broken_db_client.get("/api/v1/health")
    assert res.status_code == 503
    body = res.json()
    assert body["status"] == "degraded"
    assert body["database"] == "unavailable"


def test_endpoints_return_safe_503_when_database_down(broken_db_client):
    res = broken_db_client.get("/api/v1/companies")
    assert res.status_code == 503
    body = res.json()
    assert body["error"]["code"] == "database_unavailable"
    # Nothing about the connection string or driver leaks to the client.
    assert "127.0.0.1" not in res.text and "psycopg" not in res.text and "nobody" not in res.text
