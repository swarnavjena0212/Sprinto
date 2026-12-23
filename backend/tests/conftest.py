"""Test fixtures.

Tests run against a separate database (TEST_DATABASE_URL), built from scratch
with the real Alembic migrations so the migration itself is exercised.
Each test starts with empty tables.
"""

import os

# The app must not re-queue (and run) unfinished work from the development database during tests.
os.environ["DISCOVERY_RECOVER_ON_STARTUP"] = "false"
# Tests drive the reply agent directly; no background inbox polling.
os.environ["AGENT_POLL_SECONDS"] = "0"

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.orm import Session, sessionmaker

from alembic import command
from alembic.config import Config
from app.core.config import BACKEND_DIR, get_settings
from app.core.database import get_db, get_session_factory, make_engine
from app.discovery.fetcher import WebsiteFetcher
from app.discovery.runner import InlineRunner, get_runner
from app.main import app
from tests.fakeweb import FakeWeb

TABLES = (
    "style_guides, pipeline_runs, draft_feedback, draft_previews, thread_events, outreach_threads, outreach_learnings, meeting_reschedules, meetings, email_quality_scores,outreach_events, outreach_sends, disagreement_scores, outreach_draft_versions, outreach_drafts, "
    "company_field_extractions, page_retrievals, discovery_batch_items, discovery_batches, "
    "assessment_evidence, signal_evidence, source_retrievals, buying_signals, icp_assessments, contact_evidence, "
    "contact_observations, enrichment_requests, evidence, contacts, "
    "workflow_executions, human_decisions, discovery_sources, companies"
)


def _test_url() -> str:
    url = os.environ.get("TEST_DATABASE_URL") or (
        str(get_settings().test_database_url) if get_settings().test_database_url else None
    )
    if not url:
        pytest.exit("TEST_DATABASE_URL is not set (see backend/.env.example).", returncode=2)
    if url.rstrip("/").split("/")[-1] == str(get_settings().database_url).rstrip("/").split("/")[-1]:
        pytest.exit("TEST_DATABASE_URL must point to a different database than DATABASE_URL.", returncode=2)
    return url


@pytest.fixture(scope="session")
def engine():
    url = _test_url()
    eng = make_engine(url)
    with eng.begin() as conn:  # start from an empty schema every run
        conn.execute(text("DROP SCHEMA public CASCADE"))
        conn.execute(text("CREATE SCHEMA public"))
    cfg = Config(str(BACKEND_DIR / "alembic.ini"))
    cfg.attributes["database_url"] = url
    command.upgrade(cfg, "head")
    yield eng
    eng.dispose()


@pytest.fixture()
def db(engine):
    SessionTest = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    with engine.begin() as conn:
        # TRUNCATE skips row triggers, so the append-only audit table can be reset between tests.
        conn.execute(text(f"TRUNCATE {TABLES} RESTART IDENTITY CASCADE"))
    session: Session = SessionTest()
    yield session
    session.close()


@pytest.fixture()
def web() -> FakeWeb:
    return FakeWeb()


@pytest.fixture()
def fetcher_factory(web):
    def factory(domain: str) -> WebsiteFetcher:
        return WebsiteFetcher(domain, client=web.client(), resolver=web.resolve, sleep=lambda _s: None)

    return factory


@pytest.fixture()
def runner(engine, fetcher_factory):
    """Runs research synchronously inside the request, against FakeWeb only."""
    SessionTest = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    return InlineRunner(SessionTest, fetcher_factory)


@pytest.fixture()
def client(engine, db, runner):
    SessionTest = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)

    def override():
        s = SessionTest()
        try:
            yield s
        finally:
            s.close()

    app.dependency_overrides[get_db] = override
    app.dependency_overrides[get_session_factory] = lambda: SessionTest
    app.dependency_overrides[get_runner] = lambda: runner
    with TestClient(app, raise_server_exceptions=False) as c:
        yield c
    app.dependency_overrides.clear()


@pytest.fixture()
def broken_db_client():
    """Client whose database is unreachable (closed port), to test failure handling."""
    dead = make_engine("postgresql+psycopg://nobody:nothing@127.0.0.1:1/none")
    DeadSession = sessionmaker(bind=dead)

    def override():
        s = DeadSession()
        try:
            yield s
        finally:
            s.close()

    app.dependency_overrides[get_db] = override
    with TestClient(app, raise_server_exceptions=False) as c:
        yield c
    app.dependency_overrides.clear()
    dead.dispose()


_SECRET_SETTINGS = ("gemini_api_key", "hunter_api_key", "resend_api_key", "smtp_host", "smtp_password",
                    "google_client_id", "google_client_secret", "google_refresh_token", "agent_reply_domain", "zoho_client_id", "zoho_client_secret",
                    "zoho_refresh_token")
_HOURS = {"calendar_workdays": "mon,tue,wed,thu,fri", "calendar_day_start": "10:00", "calendar_day_end": "18:00",
          "calendar_weekend_start": "", "calendar_weekend_end": ""}


@pytest.fixture(autouse=True)
def _no_real_credentials():
    """Tests never use the real API keys or mail server from backend/.env: nothing may reach Gemini, Hunter.io,
    Resend or SMTP from a test. Tests that need a provider inject a fake one."""
    settings = get_settings()
    saved = {k: getattr(settings, k) for k in _SECRET_SETTINGS}
    for k in _SECRET_SETTINGS:
        setattr(settings, k, None)
    # The Growth Lead's own free hours are in backend/.env too: tests use these instead.
    hours = {k: getattr(settings, k) for k in _HOURS}
    for k, v in _HOURS.items():
        setattr(settings, k, v)
    addresses = settings.outreach_review_email, settings.outreach_company_email
    settings.outreach_review_email = settings.outreach_company_email = ""
    yield
    settings.outreach_review_email, settings.outreach_company_email = addresses
    for k, v in {**saved, **hours}.items():
        setattr(settings, k, v)
