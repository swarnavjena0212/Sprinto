"""Evidence for qualification: collect it from retrieved pages, then validate model references.

Collection (deterministic, no model): sentences quoted from pages the discovery run actually
retrieved that mention compliance, security, enterprise, funding, customers or hiring. They are
stored as normal `observed_fact` evidence so they can be cited and inspected. Nothing is fetched
here and nothing is paraphrased.

Validation: every evidence ID the model returns must exist, belong to the company being assessed
and be relevant to the dimension it is cited for. Anything else is rejected and recorded.
"""

from __future__ import annotations

import re
import uuid
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Evidence, PageRetrieval, WorkflowExecution
from app.models.enums import EvidenceCategory, EvidenceKind, RetrievalStatus

COLLECTOR_VERSION = "page-evidence-v1"
MAX_PER_CATEGORY = 4
MAX_TOTAL = 24

_RULES: list[tuple[EvidenceCategory, re.Pattern]] = [
    (EvidenceCategory.COMPLIANCE, re.compile(
        r"\b(soc ?2|soc ii|iso[ /]?(?:iec )?27001|gdpr|hipaa|pci[- ]dss|ccpa|fedramp|trust (?:center|centre)|"
        r"compliance|audit(?:s|ed|or)?)\b", re.I)),
    (EvidenceCategory.SECURITY, re.compile(
        r"\b(encrypt\w*|penetration test\w*|pen ?test\w*|vulnerabilit\w+|security team|data protection|"
        r"single sign-on|sso|saml|access control\w*)\b", re.I)),
    (EvidenceCategory.ENTERPRISE, re.compile(
        r"\b(enterprise|fortune \d+|global brands|large organi[sz]ations|dedicated (?:support|account)|sla)\b", re.I)),
    (EvidenceCategory.FUNDING, re.compile(
        r"\b(series [a-f]|seed round|raised \$?[\d.,]+ ?(?:m|million|b|billion)|backed by|investors?|funding round)\b",
        re.I)),
    (EvidenceCategory.CUSTOMERS, re.compile(
        r"\b(trusted by|customers? (?:include|like)|case stud(?:y|ies)|used by|\d[\d,]*\+? (?:companies|customers|teams))\b",
        re.I)),
    (EvidenceCategory.HIRING, re.compile(
        r"\b(hiring|open (?:roles|positions)|join (?:our|the) team|security engineer|compliance (?:manager|analyst)|"
        r"grc)\b", re.I)),
]
_SENTENCE = re.compile(r"(?<=[.!?])\s+|\n")

# Which evidence categories can support which dimension. A reference outside this set is still
# accepted when its excerpt contains a dimension keyword (e.g. a company description mentioning SOC 2).
DIMENSION_CATEGORIES: dict[str, set[str]] = {
    "business_model_fit": {"company_profile", "product", "pricing", "customers", "enterprise"},
    "company_stage": {"funding", "company_profile", "hiring", "customers"},
    "enterprise_orientation": {"enterprise", "customers", "product", "pricing", "company_profile", "security"},
    "compliance_relevance": {"compliance", "security", "hiring", "enterprise"},
}
DIMENSION_KEYWORDS: dict[str, re.Pattern] = {
    "business_model_fit": re.compile(r"\b(saas|software|platform|api|b2b|businesses|teams|subscription)\b", re.I),
    "company_stage": re.compile(r"\b(series|seed|funding|raised|employees|team of|founded|investors?)\b", re.I),
    "enterprise_orientation": re.compile(r"\b(enterprise|customers?|b2b|sso|case stud|trusted by)\b", re.I),
    "compliance_relevance": re.compile(
        r"\b(soc ?2|iso ?27001|gdpr|hipaa|pci|compliance|security|trust|audit|privacy)\b", re.I),
}


def collect_page_evidence(db: Session, company_id: uuid.UUID) -> int:
    """Quote relevant sentences from the latest discovery run's retrieved pages. Idempotent."""
    latest_run = db.scalar(
        select(WorkflowExecution.id)
        .join(PageRetrieval, PageRetrieval.execution_id == WorkflowExecution.id)
        .where(WorkflowExecution.company_id == company_id, PageRetrieval.status == RetrievalStatus.RETRIEVED.value)
        .order_by(WorkflowExecution.created_at.desc())
        .limit(1)
    )
    if latest_run is None:
        return 0
    pages = db.scalars(
        select(PageRetrieval).where(
            PageRetrieval.execution_id == latest_run, PageRetrieval.status == RetrievalStatus.RETRIEVED.value
        ).order_by(PageRetrieval.retrieved_at)
    ).all()
    existing = {
        (rid, excerpt) for rid, excerpt in db.execute(
            select(Evidence.retrieval_id, Evidence.excerpt).where(Evidence.company_id == company_id)
        )
    }
    per_category: dict[str, int] = {}
    added = 0
    for page in pages:
        if added >= MAX_TOTAL:
            break
        if page.page_type in ("security", "trust"):
            note = f"Public {page.page_type} page: {page.title or page.final_url or page.url}"
            if (page.id, note) not in existing:
                db.add(_evidence(company_id, page, note, EvidenceCategory.SECURITY, "page exists"))
                existing.add((page.id, note))
                added += 1
        for sentence in _sentences(page.readable_text or ""):
            for category, rx in _RULES:
                m = rx.search(sentence)
                if not m or per_category.get(category.value, 0) >= MAX_PER_CATEGORY:
                    continue
                if (page.id, sentence) in existing:
                    break
                db.add(_evidence(company_id, page, sentence, category, m.group(0)))
                existing.add((page.id, sentence))
                per_category[category.value] = per_category.get(category.value, 0) + 1
                added += 1
                break
            if added >= MAX_TOTAL:
                break
    db.flush()
    return added


def _sentences(text: str) -> list[str]:
    out = []
    for s in _SENTENCE.split(text):
        s = s.strip()
        if 25 <= len(s) <= 350:
            out.append(s)
    return out


def _evidence(company_id, page: PageRetrieval, excerpt: str, category: EvidenceCategory, matched: str) -> Evidence:
    return Evidence(
        company_id=company_id,
        source_url=page.final_url or page.url,
        page_title=page.title,
        excerpt=excerpt,
        category=category.value,
        kind=EvidenceKind.OBSERVED_FACT.value,
        collected_at=page.retrieved_at,
        source_available=True,
        reliability_notes=f"Sentence quoted from a retrieved {page.page_type} page; matched '{matched}' "
        f"({COLLECTOR_VERSION})",
        execution_id=page.execution_id,
        retrieval_id=page.id,
    )


@dataclass
class ReferenceCheck:
    valid: list[str]
    rejected: list[dict]


def validate_references(
    dimension: str, ids: list[str], evidence_by_id: dict[str, Evidence], company_id: uuid.UUID,
    other_company_ids: set[str],
) -> ReferenceCheck:
    """`evidence_by_id` holds this company's evidence; `other_company_ids` holds IDs that exist
    but belong to a different company (looked up once by the caller)."""
    valid: list[str] = []
    rejected: list[dict] = []
    for raw in ids:
        ref = str(raw).strip().lower()
        try:
            uuid.UUID(ref)
        except ValueError:
            rejected.append({"dimension": dimension, "evidence_id": str(raw)[:80], "reason": "not a valid evidence ID"})
            continue
        if ref in valid:
            continue
        if ref in other_company_ids:
            rejected.append({"dimension": dimension, "evidence_id": ref, "reason": "belongs to another company"})
            continue
        ev = evidence_by_id.get(ref)
        if ev is None:
            rejected.append({"dimension": dimension, "evidence_id": ref, "reason": "does not exist"})
            continue
        if ev.company_id != company_id:  # defensive; evidence_by_id is already filtered
            rejected.append({"dimension": dimension, "evidence_id": ref, "reason": "belongs to another company"})
            continue
        if ev.category not in DIMENSION_CATEGORIES[dimension] and not DIMENSION_KEYWORDS[dimension].search(ev.excerpt):
            rejected.append({"dimension": dimension, "evidence_id": ref,
                             "reason": f"not relevant to this dimension (category '{ev.category}')"})
            continue
        valid.append(ref)
    return ReferenceCheck(valid=valid, rejected=rejected)
