"""Read access for evidence, assessments and signals; append-only writes for decisions."""

import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.models import BuyingSignal, Evidence, HumanDecision, IcpAssessment


def list_evidence(db: Session, company_id: uuid.UUID) -> list[Evidence]:
    return list(
        db.scalars(
            select(Evidence)
            .where(Evidence.company_id == company_id)
            .order_by(Evidence.collected_at.desc(), Evidence.id)
        ).all()
    )


def latest_assessment(db: Session, company_id: uuid.UUID) -> IcpAssessment | None:
    return db.scalar(
        select(IcpAssessment)
        .where(IcpAssessment.company_id == company_id)
        .options(selectinload(IcpAssessment.evidence))
        .order_by(IcpAssessment.assessed_at.desc(), IcpAssessment.created_at.desc())
        .limit(1)
    )


def list_signals(db: Session, company_id: uuid.UUID) -> list[BuyingSignal]:
    return list(
        db.scalars(
            select(BuyingSignal)
            .where(BuyingSignal.company_id == company_id)
            .order_by(BuyingSignal.detected_at.desc(), BuyingSignal.id)
        ).all()
    )


def list_decisions(db: Session, company_id: uuid.UUID) -> list[HumanDecision]:
    return list(
        db.scalars(
            select(HumanDecision)
            .where(HumanDecision.company_id == company_id)
            .order_by(HumanDecision.decided_at.asc(), HumanDecision.id)
        ).all()
    )


def add_decision(db: Session, **values) -> HumanDecision:
    decision = HumanDecision(**values)
    db.add(decision)
    return decision
