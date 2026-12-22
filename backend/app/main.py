"""FastAPI application entry point.

Run locally:  uvicorn app.main:app --reload --port 8000
Swagger UI:   http://localhost:8000/docs
"""

import logging
import time
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware

from app.agent.engine import Poller, default_tick
from app.api.v1 import (
    agent, assessments, companies, contacts, discovery, health, meetings, outreach, pipeline, qualification, signals)
from app.core.config import get_settings
from app.core.database import SessionLocal
from app.core.errors import register_error_handlers
from app.discovery.runner import start_runner
from app.core.logging import configure_logging

configure_logging()
settings = get_settings()
logger = logging.getLogger("app.request")


@asynccontextmanager
async def lifespan(_: FastAPI):
    runner = start_runner(SessionLocal, workers=settings.discovery_concurrency)
    if settings.discovery_recover_on_startup:
        try:
            runner.recover()
        except Exception:  # noqa: BLE001 — a DB outage at startup must not stop the API from serving /health
            logging.getLogger("app.startup").exception("Could not recover unfinished discovery runs")
    # The reply agent reads replies and applies follow-up windows every AGENT_POLL_SECONDS (0 = off).
    poller = Poller(default_tick(SessionLocal), settings.agent_poll_seconds).start()
    yield
    poller.stop()
    runner.shutdown()


app = FastAPI(
    title="Sprinto AI — Lead Intelligence API",
    version="0.7.0",
    description=(
        "Company discovery (Part 4), ICP qualification agent (Part 5), buying-signal intelligence (Part 6) and "
        "decision-maker discovery with contact intelligence (Part 7). AI results come from Gemini and are "
        "validated against stored evidence; email discovery and verification use Hunter.io. No outreach "
        "generation, and the platform never sends email."
    ),
    # Interactive docs are for development; hide them in production.
    docs_url=None if settings.is_production else "/docs",
    redoc_url=None if settings.is_production else "/redoc",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_private_network=settings.cors_allow_private_network,
    allow_credentials=False,
    allow_methods=["GET", "POST"],
    allow_headers=["Content-Type", "Accept"],
)

register_error_handlers(app)


@app.middleware("http")
async def log_requests(request: Request, call_next):
    start = time.perf_counter()
    response = await call_next(request)
    # Path only — query strings may contain search terms, so they are not logged.
    logger.info(
        "%s %s -> %s (%.0f ms)",
        request.method,
        request.url.path,
        response.status_code,
        (time.perf_counter() - start) * 1000,
    )
    return response


for router in (health.router, companies.router, discovery.router, assessments.router, qualification.router, qualification.queue_router,
               signals.router, contacts.router, outreach.router, meetings.router, agent.router, pipeline.router):
    app.include_router(router, prefix="/api/v1")
