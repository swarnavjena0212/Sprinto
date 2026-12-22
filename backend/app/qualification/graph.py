"""ICP qualification workflow, orchestrated with LangGraph.

    load_context ─► reason (Gemini) ─► validate_output ─┬─► validate_evidence ─► score ─► persist ─► END
                        ▲                               │
                        └──── malformed, retries left ──┤
                                                        └─► fail ─► END   (also reached on model errors)

One agent, one model call per attempt. Deterministic code does everything that does not need
judgement: collecting evidence, checking references, scoring, deciding the final status, saving.
A failed run is recorded as failed — no assessment is written and nothing is substituted.
"""

from __future__ import annotations

import logging
import uuid
from datetime import UTC, datetime
from typing import Any, TypedDict

from langgraph.graph import END, START, StateGraph
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import get_settings
from app.models import (
    Company,
    CompanyFieldExtraction,
    Evidence,
    IcpAssessment,
    PageRetrieval,
    WorkflowExecution,
)
from app.models.enums import AssessedBy, ExecutionStatus, WorkflowStatus
from app.qualification.evidence import collect_page_evidence, validate_references
from app.qualification.llm import LLMError, LLMProvider
from app.qualification.prompt import PROMPT_VERSION, SYSTEM_PROMPT, build_prompt
from app.qualification.schemas import ModelAssessment
from app.qualification.scoring import DIMENSIONS, SCORING_VERSION, score_assessment

logger = logging.getLogger("app.qualification")

WORKFLOW_NAME = "icp_qualification"
MAX_EVIDENCE_IN_PROMPT = 60
_RESEARCH_FIELDS = ("name", "description", "product_or_service", "industry", "business_model", "target_customers",
                    "geographic_market", "company_size", "funding_stage")
# Pipeline positions from which an assessment moves the company to "assessed". Reviewer-set
# states (needs_review, approved, rejected, archived) are left alone.
_ASSESSABLE_STATES = {WorkflowStatus.NEW.value, WorkflowStatus.QUEUED.value, WorkflowStatus.RESEARCHING.value,
                      WorkflowStatus.RESEARCHED.value, WorkflowStatus.ASSESSED.value}


class QualState(TypedDict, total=False):
    execution_id: uuid.UUID
    company_id: uuid.UUID
    context: dict
    prompt: str
    raw: str
    llm: dict
    attempts: int
    malformed: list[str]
    parsed: ModelAssessment
    dimensions: dict
    rejected: list[dict]
    valid_ids: list[str]
    score: Any
    error: str
    assessment_id: uuid.UUID


def now() -> datetime:
    return datetime.now(UTC)


def build_graph(session_factory: sessionmaker, provider: LLMProvider):
    settings = get_settings()

    def load_context(state: QualState) -> QualState:
        with session_factory() as db:
            ex = db.get(WorkflowExecution, state["execution_id"])
            ex.status, ex.started_at = ExecutionStatus.ASSESSING.value, now()
            db.commit()
            added = collect_page_evidence(db, state["company_id"])
            db.commit()
            context = _prepare_context(db, state["company_id"])
        logger.info("Qualification %s: context ready (%d evidence items, %d newly quoted from pages)",
                    state["execution_id"], len(context["evidence"]), added)
        return {"context": context, "prompt": build_prompt(context), "attempts": 0, "malformed": []}

    def reason(state: QualState) -> QualState:
        attempts = state.get("attempts", 0) + 1
        try:
            result = provider.generate_json(system=SYSTEM_PROMPT, prompt=state["prompt"], schema=ModelAssessment)
        except LLMError as exc:
            logger.warning("Qualification %s: model call failed: %s", state["execution_id"], type(exc).__name__)
            return {"attempts": attempts, "error": exc.public_message}
        llm = dict(state.get("llm") or {})
        llm.update(provider=result.provider, model=result.model, latency_ms=result.latency_ms,
                   transport_attempts=result.attempts, usage=result.usage, finish_reason=result.finish_reason)
        logger.info("Qualification %s: %s/%s answered in %d ms (tokens %s)", state["execution_id"],
                    result.provider, result.model, result.latency_ms, result.usage.get("total_tokens"))
        return {"attempts": attempts, "raw": result.text, "llm": llm}

    def validate_output(state: QualState) -> QualState:
        if state.get("error"):
            return {}
        try:
            return {"parsed": ModelAssessment.model_validate_json(state["raw"])}
        except (ValidationError, ValueError) as exc:
            msg = _summarise_validation(exc)
            logger.warning("Qualification %s: malformed model output (attempt %d): %s",
                           state["execution_id"], state["attempts"], msg)
            return {"malformed": [*state.get("malformed", []), msg], "raw": ""}

    def after_validation(state: QualState) -> str:
        if state.get("error"):
            return "fail"
        if state.get("parsed") is not None:
            return "validate_evidence"
        if state["attempts"] <= settings.llm_malformed_retries:
            return "reason"
        return "fail"

    def validate_evidence(state: QualState) -> QualState:
        parsed: ModelAssessment = state["parsed"]
        company_id = state["company_id"]
        with session_factory() as db:
            mine = {str(e.id): e for e in db.scalars(select(Evidence).where(Evidence.company_id == company_id))}
            cited = {str(i).strip().lower() for d in DIMENSIONS for i in getattr(parsed.dimensions, d).evidence_ids}
            foreign = set()
            parsable = [c for c in cited if _is_uuid(c) and c not in mine]
            if parsable:
                foreign = {str(i) for i in db.scalars(
                    select(Evidence.id).where(Evidence.id.in_([uuid.UUID(c) for c in parsable]),
                                              Evidence.company_id != company_id))}
        dimensions, rejected, valid_union = {}, [], []
        for d in DIMENSIONS:
            judgement = getattr(parsed.dimensions, d)
            check = validate_references(d, judgement.evidence_ids, mine, company_id, foreign)
            rejected.extend(check.rejected)
            status = judgement.status
            note = None
            if status != "unknown" and not check.valid:
                note = f"Model said '{status}' but cited no valid supporting evidence; treated as unknown."
                rejected.append({"dimension": d, "evidence_id": None, "reason": note})
                status = "unknown"
            dimensions[d] = {
                "status": status,
                "model_status": judgement.status,
                "reasoning": judgement.reasoning,
                "observed_facts": judgement.observed_facts,
                "inferences": judgement.inferences,
                "evidence_ids": check.valid,
                "rejected_evidence_ids": [r["evidence_id"] for r in check.rejected if r["evidence_id"]],
                "validation_note": note,
            }
            valid_union.extend(i for i in check.valid if i not in valid_union)
        if rejected:
            logger.warning("Qualification %s: %d evidence reference problems", state["execution_id"], len(rejected))
        return {"dimensions": dimensions, "rejected": rejected, "valid_ids": valid_union}

    def score(state: QualState) -> QualState:
        parsed: ModelAssessment = state["parsed"]
        result = score_assessment(
            {d: v["status"] for d, v in state["dimensions"].items()},
            model_recommendation=parsed.recommended_status,
            model_confidence=parsed.confidence,
            has_contradictions=bool(parsed.contradictions),
            rejected_references=sum(1 for r in state["rejected"] if r["evidence_id"]),
            settings=settings,
        )
        return {"score": result}

    def persist(state: QualState) -> QualState:
        parsed: ModelAssessment = state["parsed"]
        result = state["score"]
        with session_factory() as db:
            ex = db.get(WorkflowExecution, state["execution_id"])
            company = db.get(Company, state["company_id"])
            evidence = list(db.scalars(select(Evidence).where(
                Evidence.id.in_([uuid.UUID(i) for i in state["valid_ids"]])))) if state["valid_ids"] else []
            llm = {**state.get("llm", {}), "graph_attempts": state["attempts"],
                   "malformed_responses": state.get("malformed", []),
                   "ignored_instructions": parsed.ignored_instructions,
                   "evidence_items_in_prompt": len(state["context"]["evidence"])}
            assessment = IcpAssessment(
                company_id=company.id,
                icp_score=result.score,
                qualification_status=result.status,
                explanation=parsed.summary,
                missing_information=parsed.missing_information,
                assessed_by=AssessedBy.AI_AGENT.value,
                rubric_version=SCORING_VERSION,
                assessed_at=now(),
                confidence=result.confidence,
                dimensions=state["dimensions"],
                supporting_reasons=parsed.supporting_reasons,
                contradictions=parsed.contradictions,
                recommended_action=parsed.recommended_action,
                model_recommendation=parsed.recommended_status,
                scoring_details=result.details,
                validation_issues=state["rejected"],
                model_name=llm.get("model"),
                prompt_version=PROMPT_VERSION,
                llm_metadata=llm,
                execution_id=ex.id,
            )
            assessment.evidence = evidence
            db.add(assessment)
            ex.status, ex.completed_at = ExecutionStatus.COMPLETED.value, now()
            if company.workflow_status in _ASSESSABLE_STATES:
                company.workflow_status = WorkflowStatus.ASSESSED.value
            db.commit()
            logger.info("Qualification %s: %s (score %s, confidence %s)", ex.id, result.status, result.score,
                        result.confidence)
            return {"assessment_id": assessment.id}

    def fail(state: QualState) -> QualState:
        message = state.get("error") or (
            "The AI model returned malformed output "
            f"{state.get('attempts', 0)} time(s); no assessment was saved."
        )
        with session_factory() as db:
            ex = db.get(WorkflowExecution, state["execution_id"])
            ex.status, ex.completed_at = ExecutionStatus.FAILED.value, now()
            ex.started_at = ex.started_at or ex.completed_at
            ex.error_details = message[:1000]
            db.commit()
        return {"error": message}

    g = StateGraph(QualState)
    g.add_node("load_context", load_context)
    g.add_node("reason", reason)
    g.add_node("validate_output", validate_output)
    g.add_node("validate_evidence", validate_evidence)
    g.add_node("score", score)
    g.add_node("persist", persist)
    g.add_node("fail", fail)
    g.add_edge(START, "load_context")
    g.add_edge("load_context", "reason")
    g.add_edge("reason", "validate_output")
    g.add_conditional_edges("validate_output", after_validation,
                            {"reason": "reason", "validate_evidence": "validate_evidence", "fail": "fail"})
    g.add_edge("validate_evidence", "score")
    g.add_edge("score", "persist")
    g.add_edge("persist", END)
    g.add_edge("fail", END)
    return g.compile()


def run_qualification(execution_id: uuid.UUID, company_id: uuid.UUID, *, session_factory: sessionmaker,
                      provider: LLMProvider) -> QualState:
    """Entry point used by the runner. Never raises: unexpected errors mark the run failed."""
    try:
        graph = build_graph(session_factory, provider)
        return graph.invoke({"execution_id": execution_id, "company_id": company_id})
    except Exception:  # noqa: BLE001
        logger.exception("Qualification %s crashed", execution_id)
        with session_factory() as db:
            ex = db.get(WorkflowExecution, execution_id)
            if ex is not None and not ExecutionStatus(ex.status).is_terminal:
                ex.status, ex.completed_at = ExecutionStatus.FAILED.value, now()
                ex.started_at = ex.started_at or ex.completed_at
                ex.error_details = "Unexpected error during qualification; no assessment was saved."
                db.commit()
        return {"error": "crashed"}


# ----------------------------------------------------------------------------- helpers


def _prepare_context(db: Session, company_id: uuid.UUID) -> dict:
    company = db.get(Company, company_id)
    # Latest provenance per field from website research.
    provenance: dict[str, CompanyFieldExtraction] = {}
    for row in db.scalars(select(CompanyFieldExtraction).where(CompanyFieldExtraction.company_id == company_id)
                          .order_by(CompanyFieldExtraction.extracted_at.desc())):
        provenance.setdefault(row.field, row)
    fields = {}
    for f in _RESEARCH_FIELDS:
        value = getattr(company, f, None)
        prov = provenance.get(f)
        if value is None:
            how = "not available"
        elif prov is not None and prov.value == value:
            how = f"{prov.status} from website ({prov.method})"
        elif f == "name" and prov is None:
            how = "placeholder from domain"
        else:
            how = "entered manually (no page evidence)"
        fields[f] = {"value": value, "source": how,
                     "evidence_id": str(prov.evidence_id) if prov and prov.evidence_id and prov.value == value else None}
    fields["domain"] = {"value": company.domain, "source": "submitted"}

    evidence = db.scalars(select(Evidence).where(Evidence.company_id == company_id)
                          .order_by(Evidence.collected_at.desc(), Evidence.id)).all()
    latest_pages = db.scalars(
        select(PageRetrieval).where(PageRetrieval.company_id == company_id)
        .order_by(PageRetrieval.retrieved_at.desc()).limit(30)
    ).all()
    seen_urls, pages = set(), []
    for p in latest_pages:
        if p.url in seen_urls:
            continue
        seen_urls.add(p.url)
        pages.append({"type": p.page_type, "url": p.final_url or p.url, "status": p.status,
                      "failure": p.failure_reason})
    # De-duplicate identical excerpts (repeat discovery runs) and cap the prompt size.
    seen, items = set(), []
    for e in evidence:
        key = (e.category, e.excerpt)
        if key in seen:
            continue
        seen.add(key)
        items.append({"id": str(e.id), "category": e.category, "kind": e.kind, "source_url": e.source_url,
                      "page_title": e.page_title, "excerpt": e.excerpt[:500]})
        if len(items) >= MAX_EVIDENCE_IN_PROMPT:
            break
    return {"company": fields, "pages": pages, "evidence": items}


def _is_uuid(value: str) -> bool:
    try:
        uuid.UUID(value)
        return True
    except ValueError:
        return False


def _summarise_validation(exc: Exception) -> str:
    if isinstance(exc, ValidationError):
        errs = exc.errors()[:3]
        return "; ".join(f"{'.'.join(str(p) for p in e['loc'])}: {e['msg']}" for e in errs)[:300]
    return f"invalid JSON ({type(exc).__name__})"
