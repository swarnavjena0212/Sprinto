"""Shared plumbing for AI agent runs (ICP qualification, buying-signal analysis).

Each run is a `workflow_executions` row. Starting one locks the company row, checks that no run
of the same workflow is active (a partial unique index backs this up at the database level), and
hands the work to the background runner. The request returns immediately with the run record.
"""

from __future__ import annotations

import uuid

from sqlalchemy import exists, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.errors import ConflictError, NotFoundError
from app.discovery.research import WORKFLOW_NAME as DISCOVERY_WORKFLOW
from app.models import Company, WorkflowExecution
from app.models.enums import ExecutionStatus

ACTIVE_STATUSES = [s.value for s in ExecutionStatus if not s.is_terminal]


class RunInProgressError(ConflictError):
    code = "run_in_progress"


class ResearchRequiredError(ConflictError):
    code = "research_required"


def lock_company(db: Session, company_id: uuid.UUID) -> Company:
    company = db.scalar(select(Company).where(Company.id == company_id).with_for_update())
    if company is None:
        raise NotFoundError("Company not found.")
    return company


def has_completed_research(db: Session, company_id: uuid.UUID) -> bool:
    return bool(db.scalar(select(exists().where(
        WorkflowExecution.company_id == company_id,
        WorkflowExecution.workflow_name == DISCOVERY_WORKFLOW,
        WorkflowExecution.status.in_([ExecutionStatus.COMPLETED.value, ExecutionStatus.PARTIALLY_COMPLETED.value]),
    ))))


def active_run(db: Session, company_id: uuid.UUID, workflow: str) -> WorkflowExecution | None:
    return db.scalar(select(WorkflowExecution).where(
        WorkflowExecution.company_id == company_id,
        WorkflowExecution.workflow_name == workflow,
        WorkflowExecution.status.in_(ACTIVE_STATUSES),
    ).limit(1))


def latest_run(db: Session, company_id: uuid.UUID, workflow: str) -> WorkflowExecution | None:
    return db.scalar(select(WorkflowExecution).where(
        WorkflowExecution.company_id == company_id, WorkflowExecution.workflow_name == workflow,
    ).order_by(WorkflowExecution.created_at.desc()).limit(1))


def create_run(db: Session, company_id: uuid.UUID, workflow: str, label: str) -> WorkflowExecution:
    """Insert a queued run and commit. Raises RunInProgressError if one is already active."""
    if active_run(db, company_id, workflow) is not None:
        db.rollback()
        raise RunInProgressError(f"{label} is already running for this company. Wait for it to finish.")
    ex = WorkflowExecution(company_id=company_id, workflow_name=workflow, status=ExecutionStatus.QUEUED.value)
    db.add(ex)
    try:
        db.commit()
    except IntegrityError as exc:  # the partial unique index caught a simultaneous request
        db.rollback()
        raise RunInProgressError(f"{label} is already running for this company. Wait for it to finish.") from exc
    db.refresh(ex)
    return ex
