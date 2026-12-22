"""Test drafts: hand-written placeholder emails for practising the edit → send-test → score loop before
Gemini has drafted anything real.

They are never presented as Gemini's work: provider is ``test``, the recipient is a placeholder contact
pointing at the Growth Lead's own test address, and both are left out of Gemini's learning examples, the
disagreement statistics and the Contacts page.

Usage:  python -m app.outreach.test_drafts Linear PostHog Basecamp
"""

from __future__ import annotations

import sys

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.database import SessionLocal
from app.models import Company, Contact, OutreachDraft, OutreachEvent
from app.models.enums import OutreachEventType, OutreachStatus

from app.outreach.markers import TEST_CONTACT_SOURCE, TEST_PROVIDER  # noqa: E402

TEST_CONTACT_NAME = "Test recipient (you)"
TEST_NOTE = "Test draft — not written by Gemini."

# Generic templates: they name the company and nothing else, so they claim no facts about it.
TEMPLATES = [
    ("Compliance at {company} — a quicker route to SOC 2",
     "Hi there,\n\nTeams like {company} often find that security reviews start slowing down deals once larger "
     "customers get involved.\n\nSprinto automates the evidence collection and monitoring behind SOC 2 and "
     "ISO 27001, so audits take weeks instead of months.\n\nWould a 20-minute walkthrough next week be "
     "useful?\n\nBest,\nGrowth team, Sprinto"),
    ("A question about {company}'s security reviews",
     "Hi,\n\nI'm reaching out because growing SaaS teams such as {company} usually hit the same wall: every "
     "enterprise deal brings a long security questionnaire.\n\nSprinto keeps your controls continuously "
     "monitored and audit-ready, which makes those questionnaires much faster to answer.\n\nOpen to a short "
     "call to see if it fits?\n\nThanks,\nGrowth team, Sprinto"),
    ("Making audits easier for {company}",
     "Hello,\n\nIf compliance is on {company}'s roadmap this year, Sprinto may save your team a lot of manual "
     "work: it connects to your cloud and HR tools, tracks controls automatically and prepares the evidence "
     "auditors ask for.\n\nHappy to share how similar companies got audit-ready. Would that help?\n\nRegards,"
     "\nGrowth team, Sprinto"),
]


def _placeholder_contact(db: Session, company: Company, email: str) -> Contact:
    c = db.scalar(select(Contact).where(Contact.company_id == company.id,
                                        Contact.source_name == TEST_CONTACT_SOURCE))
    if c is None:
        c = Contact(company_id=company.id, person_key="test-recipient", full_name=TEST_CONTACT_NAME,
                    job_title=None, source_name=TEST_CONTACT_SOURCE, email=email, still_listed=True,
                    responsibilities=[])
        db.add(c)
        db.flush()
    return c


def create_test_drafts(db: Session, company_names: list[str]) -> list[tuple[str, str]]:
    recipients = get_settings().outreach_test_recipient_list
    if not recipients:
        raise SystemExit("Set OUTREACH_TEST_RECIPIENTS in backend/.env first.")
    made = []
    for i, name in enumerate(company_names):
        company = db.scalar(select(Company).where(func.lower(Company.name) == name.lower()))
        if company is None:
            raise SystemExit(f"No company named {name!r}.")
        contact = _placeholder_contact(db, company, recipients[0])
        subject, body = TEMPLATES[i % len(TEMPLATES)]
        draft = OutreachDraft(
            company_id=company.id, contact_id=contact.id, recipient_name=contact.full_name,
            recipient_title=None, recipient_email=recipients[0], recipient_email_status=None,
            original_subject=subject.format(company=company.name), original_body=body.format(company=company.name),
            provider=TEST_PROVIDER, model_name="none", prompt_version="test-template",
            status=OutreachStatus.AWAITING_REVIEW.value,
            generation_details={"test_draft": True, "note": TEST_NOTE})
        db.add(draft)
        db.flush()
        db.add(OutreachEvent(draft_id=draft.id, event_type=OutreachEventType.GENERATED.value, actor="test script",
                             to_status=OutreachStatus.AWAITING_REVIEW.value, details={"test_draft": True}))
        made.append((company.name, str(draft.id)))
    db.commit()
    return made


if __name__ == "__main__":
    names = sys.argv[1:]
    if not names:
        raise SystemExit("Name at least one company, e.g. python -m app.outreach.test_drafts Linear")
    with SessionLocal() as session:
        for company_name, draft_id in create_test_drafts(session, names):
            print(f"{company_name}: {draft_id}")
