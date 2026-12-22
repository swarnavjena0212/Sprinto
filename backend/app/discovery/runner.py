"""Runs company research outside the request, in a small in-process thread pool.

Why not Redis/Celery yet: one local user, batches of ≤200 companies, a few
seconds of network I/O each. Every execution's state is persisted in
PostgreSQL, so nothing is lost if the process stops — on startup, unfinished
executions are put back in the queue. A separate broker adds operational
weight without adding reliability at this scale; it becomes worth it when
work must survive across several server processes or machines.
"""

from __future__ import annotations

import logging
import uuid
from datetime import UTC, datetime
from collections.abc import Callable, Iterable
from concurrent.futures import ThreadPoolExecutor
from functools import partial

from sqlalchemy import select
from sqlalchemy.orm import sessionmaker

from app.discovery.research import (
    WORKFLOW_NAME as DISCOVERY_WORKFLOW,
)
from app.discovery.research import (
    FetcherFactory,
    default_fetcher_factory,
    refresh_batch_status,
    run_execution,
)
from app.models import WorkflowExecution
from app.models.enums import ExecutionStatus

logger = logging.getLogger("app.discovery.runner")


class DiscoveryRunner:
    def __init__(self, session_factory: sessionmaker, *, workers: int,
                 fetcher_factory: FetcherFactory = default_fetcher_factory):
        self._session_factory = session_factory
        self._fetcher_factory = fetcher_factory
        self._pool = ThreadPoolExecutor(max_workers=workers, thread_name_prefix="discovery")

    def enqueue(self, execution_ids: Iterable[uuid.UUID]) -> None:
        for execution_id in execution_ids:
            future = self._pool.submit(
                partial(run_execution, execution_id, session_factory=self._session_factory,
                        fetcher_factory=self._fetcher_factory)
            )
            future.add_done_callback(_log_crash)

    @property
    def session_factory(self) -> sessionmaker:
        return self._session_factory

    @property
    def fetcher_factory(self) -> FetcherFactory:
        return self._fetcher_factory

    def submit(self, job: Callable[[], object]) -> None:
        """Run any background job (e.g. an ICP qualification) on the same pool."""
        self._pool.submit(job).add_done_callback(_log_crash)

    def recover(self) -> int:
        """Re-queue discovery runs left unfinished by a previous process.

        Interrupted AI / provider runs (ICP qualification, buying signals, contact discovery,
        email drafting) are marked
        failed instead of re-run: each makes paid model or provider calls, so repeating it is the
        reviewer's decision.
        """
        active = [s.value for s in ExecutionStatus if not s.is_terminal]
        with self._session_factory() as db:
            from app.contacts.graph import WORKFLOW_NAME as CONTACT_WORKFLOW
            from app.qualification.graph import WORKFLOW_NAME as QUALIFICATION_WORKFLOW
            from app.outreach.generate import WORKFLOW_NAME as OUTREACH_WORKFLOW
            from app.signals.graph import WORKFLOW_NAME as SIGNAL_WORKFLOW

            for ex in db.scalars(select(WorkflowExecution).where(
                WorkflowExecution.status.in_(active),
                WorkflowExecution.workflow_name.in_([QUALIFICATION_WORKFLOW, SIGNAL_WORKFLOW, CONTACT_WORKFLOW,
                                                     OUTREACH_WORKFLOW]),
            )):
                ex.status = ExecutionStatus.FAILED.value
                ex.error_details = "Interrupted by a server restart; nothing from this run was saved. Run it again."
                ex.completed_at = ex.started_at = ex.started_at or datetime.now(UTC)
            db.commit()
            rows = db.scalars(select(WorkflowExecution).where(
                WorkflowExecution.status.in_(active), WorkflowExecution.workflow_name == DISCOVERY_WORKFLOW
            )).all()
            for ex in rows:
                ex.status = ExecutionStatus.QUEUED.value
                ex.started_at = None
            batch_ids = {ex.batch_id for ex in rows if ex.batch_id}
            db.commit()
            for batch_id in batch_ids:
                refresh_batch_status(db, batch_id)
            db.commit()
            ids = [ex.id for ex in rows]
        if ids:
            logger.info("Re-queued %d unfinished discovery executions", len(ids))
            self.enqueue(ids)
        return len(ids)

    def shutdown(self) -> None:
        self._pool.shutdown(wait=False, cancel_futures=True)


class InlineRunner:
    """Runs executions immediately in the caller's thread. Used by tests."""

    def __init__(self, session_factory: sessionmaker, fetcher_factory: FetcherFactory):
        self._session_factory = session_factory
        self._fetcher_factory = fetcher_factory
        self.paused = False
        self.pending: list[uuid.UUID] = []
        self.pending_jobs: list[Callable[[], object]] = []

    def enqueue(self, execution_ids: Iterable[uuid.UUID]) -> None:
        for execution_id in execution_ids:
            if self.paused:
                self.pending.append(execution_id)
            else:
                run_execution(execution_id, session_factory=self._session_factory,
                              fetcher_factory=self._fetcher_factory)

    @property
    def session_factory(self) -> sessionmaker:
        return self._session_factory

    @property
    def fetcher_factory(self) -> FetcherFactory:
        return self._fetcher_factory

    def submit(self, job: Callable[[], object]) -> None:
        if self.paused:
            self.pending_jobs.append(job)
        else:
            job()

    def drain(self) -> None:
        self.paused = False
        jobs, self.pending_jobs = self.pending_jobs, []
        for job in jobs:
            job()
        pending, self.pending = self.pending, []
        self.enqueue(pending)


def _log_crash(future) -> None:
    exc = future.exception()
    if exc is not None:
        logger.error("Discovery worker crashed: %r", exc)


_runner: DiscoveryRunner | InlineRunner | None = None


def get_runner() -> DiscoveryRunner | InlineRunner:
    """FastAPI dependency; replaced in tests."""
    if _runner is None:
        raise RuntimeError("Discovery runner not started")
    return _runner


def start_runner(session_factory: sessionmaker, workers: int) -> DiscoveryRunner:
    global _runner
    _runner = DiscoveryRunner(session_factory, workers=workers)
    return _runner
