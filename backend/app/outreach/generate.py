"""Email-drafting run: builds evidence-backed context, asks the model for a draft, validates it, stores it.

A draft is stored only when the model's output passes validation. If the model fails or keeps returning
unusable output, the run fails with the reason and no draft is created. Nothing here sends email.
"""

from __future__ import annotations

import json
import logging
import re
import uuid
from datetime import UTC, datetime

from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload, sessionmaker

from app.core.config import get_settings
from app.models import (
    BuyingSignal,
    Company,
    Contact,
    IcpAssessment,
    OutreachDraft,
    OutreachEvent,
    WorkflowExecution,
)
from app.models.enums import ExecutionStatus, OutreachEventType, OutreachStatus, SignalStatus
from app.outreach import learning, proof
from app.outreach.prompt import PROMPT_VERSION, SYSTEM, DraftOutput, build_prompt
from app.qualification.llm import LLMError, LLMProvider, LLMResponseError

logger = logging.getLogger("app.outreach.generate")

WORKFLOW_NAME = "outreach_drafting"
MAX_SIGNALS = 5
MAX_EVIDENCE = 14

_PLACEHOLDER = re.compile(r"\[[^\]]{1,40}\]|\{[^}]{1,40}\}|<[^>]{1,40}>|\bX{2,}\b|lorem ipsum|\bTBD\b", re.I)
_URL = re.compile(r"https?://[^\s)>\]]+", re.I)


def now() -> datetime:
    return datetime.now(UTC)


def _excerpt(text: str, limit: int = 420) -> str:
    text = " ".join((text or "").split())
    return text if len(text) <= limit else text[: limit - 1] + "…"


def build_context(db: Session, company_id: uuid.UUID, contact_id: uuid.UUID) -> tuple[dict, dict]:
    """Returns (context for the prompt, label → evidence metadata)."""
    settings = get_settings()
    company = db.get(Company, company_id)
    contact = db.scalar(select(Contact).where(Contact.id == contact_id).options(selectinload(Contact.evidence)))
    assessment = db.scalar(select(IcpAssessment).where(IcpAssessment.company_id == company_id)
                           .options(selectinload(IcpAssessment.evidence))
                           .order_by(IcpAssessment.assessed_at.desc()).limit(1))
    signals = db.scalars(select(BuyingSignal).where(
        BuyingSignal.company_id == company_id,
        BuyingSignal.status != SignalStatus.REJECTED_CANDIDATE.value)
        .options(selectinload(BuyingSignal.evidence))
        .order_by(BuyingSignal.signal_score.desc().nulls_last(), BuyingSignal.published_at.desc().nulls_last())
        .limit(MAX_SIGNALS)).all()

    labels: dict[str, dict] = {}
    by_id: dict[uuid.UUID, str] = {}

    def cite(ev) -> str | None:
        if ev is None:
            return None
        if ev.id in by_id:
            return by_id[ev.id]
        if len(labels) >= MAX_EVIDENCE:
            return None
        label = f"E{len(labels) + 1}"
        labels[label] = {"evidence_id": str(ev.id), "source_url": ev.source_url, "excerpt": _excerpt(ev.excerpt)}
        by_id[ev.id] = label
        return label

    def ev_list(items) -> list[str]:
        return [lab for lab in (cite(e) for e in items) if lab]

    first_name = (contact.full_name or "").split()[0] if contact and contact.full_name else None
    context = {
        "sender": {"name": settings.outreach_sender_name, "company": settings.outreach_sender_company},
        "recipient": {
            "full_name": contact.full_name, "first_name": first_name, "job_title": contact.job_title,
            "department": contact.department, "responsibilities": contact.responsibilities or [],
            "why_this_person": contact.selection_reason, "evidence": ev_list(contact.evidence),
        },
        "company": {k: getattr(company, k) for k in (
            "name", "domain", "industry", "business_model", "funding_stage", "description", "product_or_service",
            "target_customers", "geographic_market", "company_size") if getattr(company, k)},
        "icp_assessment": None if assessment is None else {
            "status": assessment.qualification_status, "score": assessment.icp_score,
            "explanation": assessment.explanation, "supporting_reasons": assessment.supporting_reasons or [],
            "evidence": ev_list(assessment.evidence),
        },
        "buying_signals": [{
            "category": s.category, "description": s.description, "status": s.status,
            "published_at": s.published_at.date().isoformat() if s.published_at else None,
            "relevance": s.relevance_explanation, "evidence": ev_list(s.evidence),
        } for s in signals],
    }
    context["evidence"] = {lab: {"source_url": v["source_url"], "excerpt": v["excerpt"]} for lab, v in labels.items()}
    return context, labels


_GREETING = re.compile(r"^((?:hi|hello|hey|dear)\b[^,\n]{0,60},)\s*", re.I)
_SIGN_OFF = re.compile(r"\s*\b((?:best|best regards|kind regards|regards|thanks|thank you|sincerely|cheers),)\s*([^\n.?!]{0,60})$",
                       re.I)


def lay_out(body: str, *, sign_as: str | None = None) -> str:
    """Models sometimes return the whole email as one paragraph. Only then is it split: greeting, opening, middle,
    question, sign-off. No word changes. `sign_as` adds the sign-off when it was left out."""
    body = body.strip()
    signed = _SIGN_OFF.search(body)
    if sign_as and not signed and body.endswith("\n" + sign_as):  # the name alone: it is added back with "Best,"
        body = body[: -len(sign_as)].rstrip()
    if "\n" not in body:
        parts: list[str] = []
        if m := _GREETING.match(body):
            parts.append(m.group(1))
            body = body[m.end():]
        end = None
        if m := _SIGN_OFF.search(body):
            end, body = f"{m.group(1)}\n{m.group(2).strip()}".strip(), body[:m.start()]
        sentences = re.split(r"(?<=[.?!])\s+(?=[A-Z])", body.strip())
        ask = [sentences.pop()] if len(sentences) > 2 and sentences[-1].endswith("?") else []
        text = [sentences[0], " ".join(sentences[1:]), *ask]
        text = [t[0].upper() + t[1:] for t in text if t]
        body = "\n\n".join([*parts, *text, *([end] if end else [])])
    if sign_as and not signed:
        body += f"\n\nBest,\n{sign_as}"
    return body


def validate_draft(out: DraftOutput, labels: dict[str, dict]) -> tuple[list[str], list[str]]:
    """(blocking problems, cited labels kept). Any blocking problem rejects the output."""
    problems: list[str] = []
    subject, body = out.subject.strip(), out.body.strip()
    if not subject or "\n" in subject or len(subject) > 120:
        problems.append("Subject is empty, multi-line or longer than 120 characters.")
    n_words = len(body.split())
    if n_words < 20 or n_words > 260:
        problems.append(f"Body has {n_words} words (expected roughly 70–160).")
    for text, where in ((subject, "subject"), (body, "body")):
        m = _PLACEHOLDER.search(text)
        if m:
            problems.append(f"Placeholder text in the {where}: {m.group(0)!r}.")
    known_urls = {v["source_url"].rstrip("/") for v in labels.values() if v.get("source_url")}
    for url in _URL.findall(body):
        if url.rstrip("/.,") not in known_urls:
            problems.append(f"Link not found in the evidence: {url}")
    cited = [c.strip().upper() for c in out.cited_evidence]
    kept = [c for c in dict.fromkeys(cited) if c in labels]
    unknown = [c for c in cited if c not in labels]
    if unknown:
        problems.append(f"Cited evidence labels that were not provided: {', '.join(unknown)}.")
    if labels and not kept:
        problems.append("No evidence cited; the email must be grounded in at least one evidence item.")
    return problems, kept


def lookup_recipient_email(contact_id: uuid.UUID, *, session_factory: sessionmaker, hunter_factory) -> dict:
    """Feed Hunter.io into the draft's recipient before it is snapshotted.

    No address yet -> Hunter Email Finder (only a publicly found, on-domain address is kept; guesses are not).
    An address -> Hunter Email Verifier (a recent result is reused). The provider's own status is stored as
    returned. A failure here never blocks the draft: it is recorded, and Send stays blocked without an address.
    """
    from app.core.errors import AppError
    from app.services import contacts as contact_service

    if hunter_factory is None:
        return {"provider": "hunter", "configured": False, "note": "Email lookup was not requested."}
    probe = hunter_factory()
    if probe is None:
        return {"provider": "hunter", "configured": False,
                "note": "Hunter.io is not configured (HUNTER_API_KEY is empty), so no email lookup ran."}
    probe.close()
    result: dict = {"provider": "hunter", "configured": True, "steps": []}
    with session_factory() as db:
        try:
            before = db.get(Contact, contact_id).email
            if not before:
                detail = contact_service.find_email(db, session_factory, contact_id, hunter_factory=hunter_factory)
                result["steps"].append({"operation": "email_finder",
                                        "outcome": "found" if detail.email else "not_found",
                                        "note": detail.email_discovery_note})
            else:
                result["steps"].append({"operation": "email_finder", "outcome": "skipped",
                                        "note": "The contact already had an address."})
            if db.get(Contact, contact_id).email:
                detail = contact_service.verify_email(db, session_factory, contact_id,
                                                      hunter_factory=hunter_factory, force=False)
                result["steps"].append({"operation": "email_verifier",
                                        "outcome": detail.email_verification_status,
                                        "provider_status": detail.email_provider_status})
        except AppError as exc:
            db.rollback()
            result["steps"].append({"operation": "error", "outcome": "failed", "note": exc.message})
        c = db.get(Contact, contact_id)
        result.update(email=c.email, verification_status=c.email_verification_status)
    return result


def run_outreach_drafting(execution_id: uuid.UUID, company_id: uuid.UUID, contact_id: uuid.UUID, *,
                          session_factory: sessionmaker, provider: LLMProvider, actor: str,
                          hunter_factory=None, instructions: str | None = None) -> None:
    from app.outreach import style  # it reads this module
    settings = get_settings()
    email_lookup = lookup_recipient_email(contact_id, session_factory=session_factory,
                                          hunter_factory=hunter_factory)
    with session_factory() as db:
        ex = db.get(WorkflowExecution, execution_id)
        ex.status, ex.started_at = ExecutionStatus.ASSESSING.value, now()
        db.commit()
        try:
            context, labels = build_context(db, company_id, contact_id)
            # Feedback loop, Retrieve + Apply: past decisions on companies with the closest ICP.
            target = db.get(Contact, contact_id)
            target_icp = learning.icp_snapshot(db.get(Company, company_id), target.job_title, target.email)
            picked = learning.retrieve(db, target_icp, exclude_company_id=company_id,
                                       limit=settings.outreach_learning_examples)
            if picked:
                context["learnings"] = learning.for_prompt(picked)
            style_rules = style.rules(db)
            if style_rules:
                context["style_guide"] = style_rules
            if instructions:
                context["reviewer_instructions"] = instructions
            prompt = build_prompt(context)
            attempts, malformed, result, out, kept = 0, [], None, None, []
            while True:
                attempts += 1
                result = provider.generate_json(system=SYSTEM, prompt=prompt, schema=DraftOutput)
                try:
                    out = DraftOutput.model_validate(json.loads(result.text))
                    problems, kept = validate_draft(out, labels)
                except (json.JSONDecodeError, ValidationError) as exc:
                    problems = [f"Output was not valid JSON for the draft schema ({type(exc).__name__})."]
                if not problems:
                    break
                malformed.append(problems)
                logger.warning("Outreach draft %s: unusable output (attempt %d): %s", execution_id, attempts, problems)
                if attempts > settings.llm_malformed_retries:
                    raise LLMResponseError("; ".join(problems),
                                           "The AI model's draft failed validation: " + " ".join(problems))

            ex.status = ExecutionStatus.SAVING_RECORDS.value
            db.commit()
            contact = db.get(Contact, contact_id)
            body = lay_out(out.body, sign_as=get_settings().outreach_sender_name)
            person = next(iter(context["recipient"]["evidence"]), None)
            draft = OutreachDraft(
                company_id=company_id, contact_id=contact_id, execution_id=execution_id,
                recipient_name=contact.full_name, recipient_title=contact.job_title, recipient_email=contact.email,
                recipient_email_status=contact.email_verification_status,
                original_subject=out.subject.strip(), original_body=body, instructions=instructions,
                provider=result.provider, model_name=result.model, prompt_version=PROMPT_VERSION,
                status=OutreachStatus.AWAITING_REVIEW.value,
                generation_details={
                    "cited_evidence": [{"label": k, **labels[k]} for k in kept],
                    "claims": proof.link_claims(out.claims, body, labels),
                    "recipient_evidence": labels.get(person),
                    "evidence_provided": len(labels),
                    "personalization_basis": out.personalization_basis,
                    "uncertainties": out.uncertainties,
                    "usage": result.usage, "latency_ms": result.latency_ms, "attempts": attempts,
                    "rejected_outputs": malformed,
                    "email_lookup": email_lookup,
                    "past_decisions_used": learning.used_summary(db, picked),
                    "style_rules": style_rules,
                    "target_icp": target_icp,
                })
            db.add(draft)
            db.flush()
            db.add(OutreachEvent(draft_id=draft.id, event_type=OutreachEventType.GENERATED.value, actor="AI",
                                 to_status=OutreachStatus.AWAITING_REVIEW.value,
                                 details={"model": result.model, "prompt_version": PROMPT_VERSION,
                                          "requested_by": actor}))
            ex.status, ex.completed_at = ExecutionStatus.COMPLETED.value, now()
            ex.details = {"draft_id": str(draft.id), "contact_id": str(contact_id), "model": result.model,
                          "prompt_version": PROMPT_VERSION, "attempts": attempts,
                          "email_lookup": email_lookup, "summary": f"Draft created for {contact.full_name}."}
            db.commit()
        except LLMError as exc:
            db.rollback()
            ex = db.get(WorkflowExecution, execution_id)
            ex.status, ex.completed_at = ExecutionStatus.FAILED.value, now()
            ex.error_details = exc.public_message[:1000]
            ex.details = {"contact_id": str(contact_id), "prompt_version": PROMPT_VERSION,
                          "email_lookup": email_lookup, "summary": "No draft was created."}
            db.commit()
        except Exception:
            logger.exception("Outreach drafting %s crashed", execution_id)
            db.rollback()
            ex = db.get(WorkflowExecution, execution_id)
            ex.status, ex.completed_at = ExecutionStatus.FAILED.value, now()
            ex.error_details = "Email drafting failed unexpectedly; no draft was created. Check the backend log."
            db.commit()
