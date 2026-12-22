"""Human decisions: an append-only audit trail.

Recording a decision never edits an earlier one. When a decision changes the
company's workflow status, the status update and the audit row are written in
the same transaction, with the company row locked so two reviewers cannot
record conflicting "previous status" values.
"""

import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import AppError, NotFoundError
from app.models import BuyingSignal, Company, Contact, HumanDecision, IcpAssessment
from app.models.enums import ContactReviewStatus, DecisionType, SignalStatus, WorkflowStatus
from app.repositories import research as repo
from app.schemas.research import DecisionCreate

# Decision types that, by definition, move the company to a fixed status.
_IMPLIED_STATUS = {
    DecisionType.APPROVE_OUTREACH: WorkflowStatus.APPROVED_FOR_OUTREACH,
    DecisionType.REJECT_COMPANY: WorkflowStatus.REJECTED,
    DecisionType.REQUEST_RESEARCH: WorkflowStatus.QUEUED,
    DecisionType.MARK_FOR_REVIEW: WorkflowStatus.NEEDS_REVIEW,
}
_ASSESSMENT_DECISIONS = {DecisionType.ACCEPT_RECOMMENDATION, DecisionType.QUALIFICATION_OVERRIDE,
                         DecisionType.MARK_FOR_REVIEW}
# The reviewer's classification of a signal. The AI classification on the signal row is never changed.
_SIGNAL_DECISIONS = {
    DecisionType.CONFIRM_SIGNAL: SignalStatus.CONFIRMED_OBSERVATION,
    DecisionType.REJECT_SIGNAL: SignalStatus.REJECTED_CANDIDATE,
    DecisionType.MARK_SIGNAL_FOR_REVIEW: SignalStatus.NEEDS_REVIEW,
}
# The reviewer's verdict on a contact. The contact's AI/rules evaluation is never changed.
_CONTACT_DECISIONS = {
    DecisionType.APPROVE_CONTACT: ContactReviewStatus.APPROVED,
    DecisionType.SELECT_CONTACT: ContactReviewStatus.SELECTED,
    DecisionType.REJECT_CONTACT: ContactReviewStatus.REJECTED,
}


class InvalidDecisionError(AppError):
    status_code = 422
    code = "invalid_decision"


def record_decision(db: Session, company_id: uuid.UUID, payload: DecisionCreate) -> HumanDecision:
    company = db.scalar(select(Company).where(Company.id == company_id).with_for_update())
    if company is None:
        raise NotFoundError("Company not found.")

    implied = _IMPLIED_STATUS.get(payload.decision_type)
    if implied and payload.new_status and payload.new_status != implied:
        raise InvalidDecisionError(
            f"{payload.decision_type.value} always sets status to {implied.value}."
        )
    new_status = implied or payload.new_status
    if payload.decision_type == DecisionType.STATUS_CHANGE and new_status is None:
        raise InvalidDecisionError("status_change requires new_status.")

    assessment_id, qualification_status = _assessment_part(db, company_id, payload)
    signal_id, signal_status = _signal_part(db, company_id, payload)
    contact_id, contact_status = _contact_part(db, company_id, payload)

    previous = company.workflow_status
    decision = repo.add_decision(
        db,
        company_id=company_id,
        decision_type=payload.decision_type.value,
        previous_status=previous if new_status else None,
        new_status=new_status.value if new_status else None,
        reviewer=payload.reviewer.strip(),
        comments=(payload.comments or "").strip() or None,
        assessment_id=assessment_id,
        qualification_status=qualification_status,
        signal_id=signal_id,
        signal_status=signal_status,
        contact_id=contact_id,
        contact_status=contact_status,
    )
    if new_status:
        company.workflow_status = new_status.value
    db.commit()
    db.refresh(decision)
    return decision


def _assessment_part(db: Session, company_id: uuid.UUID, payload: DecisionCreate):
    if payload.decision_type not in _ASSESSMENT_DECISIONS:
        if payload.assessment_id or payload.qualification_status:
            raise InvalidDecisionError(f"{payload.decision_type.value} does not refer to an ICP assessment.")
        return None, None
    if payload.decision_type == DecisionType.QUALIFICATION_OVERRIDE and payload.assessment_id is None:
        # Part 3 style override without a specific assessment is still allowed.
        return None, payload.qualification_status.value if payload.qualification_status else None
    if payload.assessment_id is None:
        raise InvalidDecisionError(f"{payload.decision_type.value} requires assessment_id.")
    assessment = db.get(IcpAssessment, payload.assessment_id)
    if assessment is None or assessment.company_id != company_id:
        raise InvalidDecisionError("assessment_id does not refer to an assessment of this company.")
    if payload.decision_type == DecisionType.ACCEPT_RECOMMENDATION:
        if payload.qualification_status and payload.qualification_status.value != assessment.qualification_status:
            raise InvalidDecisionError("Accepting keeps the AI status; use qualification_override to change it.")
        return assessment.id, assessment.qualification_status
    if payload.decision_type == DecisionType.QUALIFICATION_OVERRIDE:
        if payload.qualification_status is None:
            raise InvalidDecisionError("qualification_override requires the reviewer's qualification_status.")
        if not (payload.comments or "").strip():
            raise InvalidDecisionError("Explain an override in comments so the audit trail shows why.")
        return assessment.id, payload.qualification_status.value
    return assessment.id, None  # mark_for_review


def _signal_part(db: Session, company_id: uuid.UUID, payload: DecisionCreate):
    verdict = _SIGNAL_DECISIONS.get(payload.decision_type)
    if verdict is None:
        if payload.signal_id:
            raise InvalidDecisionError(f"{payload.decision_type.value} does not refer to a buying signal.")
        return None, None
    if payload.signal_id is None:
        raise InvalidDecisionError(f"{payload.decision_type.value} requires signal_id.")
    signal = db.get(BuyingSignal, payload.signal_id)
    if signal is None or signal.company_id != company_id:
        raise InvalidDecisionError("signal_id does not refer to a buying signal of this company.")
    if payload.new_status is not None:
        raise InvalidDecisionError("Signal reviews do not change the company's workflow status.")
    return signal.id, verdict.value


def _contact_part(db: Session, company_id: uuid.UUID, payload: DecisionCreate):
    if payload.decision_type == DecisionType.MARK_CONTACTS_INCOMPLETE:
        if payload.contact_id or payload.new_status:
            raise InvalidDecisionError("mark_contacts_incomplete applies to the whole discovery, not one contact, and "
                                       "does not change the company status.")
        if not (payload.comments or "").strip():
            raise InvalidDecisionError("Say what is missing in comments so the audit trail shows why.")
        return None, None
    verdict = _CONTACT_DECISIONS.get(payload.decision_type)
    if verdict is None:
        if payload.contact_id:
            raise InvalidDecisionError(f"{payload.decision_type.value} does not refer to a contact.")
        return None, None
    if payload.contact_id is None:
        raise InvalidDecisionError(f"{payload.decision_type.value} requires contact_id.")
    contact = db.get(Contact, payload.contact_id)
    if contact is None or contact.company_id != company_id:
        raise InvalidDecisionError("contact_id does not refer to a contact of this company.")
    if payload.new_status is not None:
        raise InvalidDecisionError("Contact reviews do not change the company's workflow status.")
    if payload.decision_type == DecisionType.APPROVE_CONTACT and contact.recommendation != "recommended":
        raise InvalidDecisionError("approve_contact accepts the recommended contact; use select_contact to choose "
                                   "someone else.")
    return contact.id, verdict.value
