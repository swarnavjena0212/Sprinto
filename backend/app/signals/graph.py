"""Buying-signal analysis workflow, orchestrated with LangGraph.

  load_profile ─► retrieve_sources ─► extract_candidates ─► sufficiency ─┬─► interpret (Gemini) ─► validate_output ─┐
                                                                        │        ▲                                 │
                                                                        │        └──── malformed, retries left ────┤
                                                                        │                                          ├─► validate_and_score ─► persist ─► END
                                                                        └─► finish_without_signals ─► END          └─► fail ─► END

Deterministic workers: source retrieval, date extraction, URL canonicalisation, de-duplication,
content normalisation, candidate rules, evidence validation, freshness and scoring.
Gemini (one call per attempt, all candidates together): category, status, relevance, uncertainty.
"""

from __future__ import annotations

import logging
import uuid
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any, TypedDict

from langgraph.graph import END, START, StateGraph
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.orm import sessionmaker

from app.core.config import get_settings
from app.models import BuyingSignal, Company, Evidence, SourceRetrieval, WorkflowExecution
from app.models.enums import EvidenceKind, ExecutionStatus, SignalCategory, SignalStatus, SourceStatus
from app.qualification.llm import LLMError, LLMProvider
from app.signals import candidates as cand
from app.signals.prompt import SIGNAL_PROMPT_VERSION, SYSTEM_PROMPT, SignalAnalysis, build_prompt
from app.signals.scoring import (
    SIGNAL_SCORING_VERSION,
    freshness,
    score_signal,
    signal_confidence,
    strength_band,
)
from app.signals.sources import CompanyRef, SourceContext, default_adapters, run_adapter

logger = logging.getLogger("app.signals")

WORKFLOW_NAME = "buying_signals"
_ATTEMPTED_FAILURES = {SourceStatus.FAILED.value, SourceStatus.BLOCKED.value, SourceStatus.ROBOTS_DISALLOWED.value,
                       SourceStatus.LOGIN_REQUIRED.value}


class SigState(TypedDict, total=False):
    execution_id: uuid.UUID
    company_id: uuid.UUID
    company: CompanyRef
    sources: list[dict]
    items: list
    duplicates_dropped: int
    candidates: list
    prompt: str
    raw: str
    attempts: int
    malformed: list[str]
    llm: dict
    parsed: SignalAnalysis
    rows: list[dict]
    issues: list[dict]
    error: str


def now() -> datetime:
    return datetime.now(UTC)


def build_graph(session_factory: sessionmaker, provider: LLMProvider, fetcher_for: Callable, adapters=None):
    settings = get_settings()
    adapters = adapters if adapters is not None else default_adapters()

    def _set_status(execution_id, status: ExecutionStatus, **fields):
        with session_factory() as db:
            ex = db.get(WorkflowExecution, execution_id)
            ex.status = status.value
            for k, v in fields.items():
                setattr(ex, k, v)
            db.commit()

    def load_profile(state: SigState) -> SigState:
        with session_factory() as db:
            c = db.get(Company, state["company_id"])
            company = CompanyRef(name=c.name, domain=c.domain, website_url=c.website_url)
        _set_status(state["execution_id"], ExecutionStatus.FETCHING_WEBSITE, started_at=now())
        return {"company": company}

    def retrieve_sources(state: SigState) -> SigState:
        ctx = SourceContext(fetcher_for=fetcher_for)
        results = [run_adapter(a, state["company"], ctx) for a in adapters]
        items, summary = [], []
        with session_factory() as db:
            for r in results:
                db.add(SourceRetrieval(
                    execution_id=state["execution_id"], company_id=state["company_id"], source_name=r.source_name,
                    source_url=r.source_url, status=r.status.value, http_status=r.http_status,
                    failure_reason=r.failure_reason, items_found=len(r.items), retrieved_at=r.retrieved_at,
                    duration_ms=r.duration_ms))
                items.extend(r.items)
                summary.append({"source": r.source_name, "status": r.status.value, "items": len(r.items),
                                "note": r.failure_reason})
            ex = db.get(WorkflowExecution, state["execution_id"])
            ex.pages_selected = len(results)
            ex.pages_retrieved = sum(1 for r in results if r.status == SourceStatus.RETRIEVED)
            ex.status = ExecutionStatus.EXTRACTING_INFORMATION.value
            db.commit()
        logger.info("Signals %s: %d sources, %d items", state["execution_id"], len(results), len(items))
        return {"sources": summary, "items": items}

    def extract_candidates(state: SigState) -> SigState:
        items, dropped = cand.dedupe_items(state["items"])
        candidates = cand.extract_candidates(items)
        # Store each candidate's matched text as observed-fact evidence (re-using identical evidence).
        with session_factory() as db:
            existing = {(e.source_url, e.excerpt): e for e in db.scalars(
                select(Evidence).where(Evidence.company_id == state["company_id"]))}
            for c in candidates:
                ev = existing.get((c.item.url, c.excerpt))
                if ev is None:
                    ev = Evidence(
                        company_id=state["company_id"], source_url=c.item.url, page_title=(c.item.title or "")[:500]
                        or None, excerpt=c.excerpt, category=cand.EVIDENCE_CATEGORY[c.category].value,
                        kind=EvidenceKind.OBSERVED_FACT.value, collected_at=c.item.retrieved_at,
                        source_available=True, source_name=c.item.source_name, published_at=c.item.published_at,
                        reliability_notes=f"Quoted from {c.item.source_name} ({c.item.kind}); rule matched "
                                          f"'{c.rule}'. Publication date: "
                                          f"{c.item.published_date_source or 'unknown'}.",
                        execution_id=state["execution_id"])
                    db.add(ev)
                    db.flush()
                    existing[(c.item.url, c.excerpt)] = ev
                c.evidence_id = str(ev.id)
            db.commit()
        logger.info("Signals %s: %d candidates (%d duplicate items dropped)", state["execution_id"],
                    len(candidates), dropped)
        return {"candidates": candidates, "duplicates_dropped": dropped}

    def sufficiency(state: SigState) -> str:
        return "interpret" if state["candidates"] else "finish_without_signals"

    def finish_without_signals(state: SigState) -> SigState:
        _complete(state, summary="No candidate buying signals were found in the sources that could be read. "
                                 "This is not evidence that the company has no buying intent.")
        return {}

    def interpret(state: SigState) -> SigState:
        attempts = state.get("attempts", 0) + 1
        if attempts == 1:
            _set_status(state["execution_id"], ExecutionStatus.ASSESSING)
        prompt = state.get("prompt") or build_prompt(
            {"name": state["company"].name, "domain": state["company"].domain},
            [{"candidate_id": c.id, "category_hint": c.category.value, "source": c.item.source_name,
              "url": c.item.url, "title": c.item.title,
              "published": c.item.published_at.date().isoformat() if c.item.published_at else "unknown",
              "kind": c.item.kind, "evidence_id": c.evidence_id, "excerpt": c.excerpt}
             for c in state["candidates"]],
            state["sources"])
        try:
            result = provider.generate_json(system=SYSTEM_PROMPT, prompt=prompt, schema=SignalAnalysis)
        except LLMError as exc:
            return {"attempts": attempts, "prompt": prompt, "error": exc.public_message}
        llm = {"provider": result.provider, "model": result.model, "latency_ms": result.latency_ms,
               "usage": result.usage, "transport_attempts": result.attempts}
        return {"attempts": attempts, "prompt": prompt, "raw": result.text, "llm": llm}

    def validate_output(state: SigState) -> SigState:
        if state.get("error"):
            return {}
        try:
            return {"parsed": SignalAnalysis.model_validate_json(state["raw"])}
        except (ValidationError, ValueError) as exc:
            msg = str(exc).splitlines()[0][:300]
            return {"malformed": [*state.get("malformed", []), msg]}

    def after_validation(state: SigState) -> str:
        if state.get("error"):
            return "fail"
        if state.get("parsed") is not None:
            return "validate_and_score"
        return "interpret" if state["attempts"] <= settings.llm_malformed_retries else "fail"

    def validate_and_score(state: SigState) -> SigState:
        parsed: SignalAnalysis = state["parsed"]
        by_id = {c.id: c for c in state["candidates"]}
        run_evidence = {c.evidence_id for c in state["candidates"]}
        issues, rows, judged = [], [], set()
        for j in parsed.signals:
            c = by_id.get(j.candidate_id.strip())
            if c is None:
                issues.append({"candidate_id": j.candidate_id[:40], "reason": "unknown candidate_id; ignored"})
                continue
            if c.id in judged:
                issues.append({"candidate_id": c.id, "reason": "duplicate judgement; first one kept"})
                continue
            judged.add(c.id)
            rows.append(_judged_row(c, j, run_evidence, issues))
        for c in state["candidates"]:
            if c.id not in judged:
                issues.append({"candidate_id": c.id, "reason": "model returned no judgement; stored for review"})
                rows.append(_unjudged_row(c))
        return {"rows": rows, "issues": issues}

    def _judged_row(c: cand.Candidate, j, run_evidence: set[str], issues: list[dict]) -> dict:
        valid, rejected = [], []
        for ref in j.evidence_ids:
            ref = ref.strip().lower()
            (valid if ref in run_evidence and ref not in valid else rejected).append(ref)
        for ref in rejected:
            issues.append({"candidate_id": c.id, "evidence_id": ref[:80],
                           "reason": "not evidence retrieved for this company in this run"})
        status, notes, contradictions = j.status, [], list(j.contradictions)
        category = j.category
        if status != SignalStatus.REJECTED_CANDIDATE.value:
            if not valid:
                status = SignalStatus.NEEDS_REVIEW.value
                notes.append("No valid supporting evidence was cited.")
            rule = cand._RULES.get(SignalCategory(category))
            rule_supports = category == c.category.value or (rule is not None and rule.search(c.excerpt))
            if status == SignalStatus.CONFIRMED_OBSERVATION.value and (
                    j.observation_type == "inference" or not rule_supports):
                status = SignalStatus.REASONABLE_INFERENCE.value
                notes.append("Downgraded from confirmed: the source text does not state this directly.")
            stage = j.compliance_stage if category == SignalCategory.COMPLIANCE_INITIATIVE.value else None
            if category == SignalCategory.COMPLIANCE_INITIATIVE.value:
                rule_stage = cand.compliance_stage(c.excerpt).value
                if stage is None:
                    stage = rule_stage
                elif rule_stage != "general_positioning" and stage != rule_stage:
                    contradictions.append(f"Model read the compliance stage as '{stage}', but the source wording "
                                          f"indicates '{rule_stage}'.")
            if contradictions and status != SignalStatus.REJECTED_CANDIDATE.value:
                status = SignalStatus.NEEDS_REVIEW.value
        else:
            stage = None
        if not valid and c.evidence_id:
            valid = [c.evidence_id]  # the candidate's own quoted evidence is always linked for inspection
        return _row(c, category=category, status=status, observation_type=j.observation_type,
                    compliance_stage=stage, description=j.description,
                    relevance=j.relevance_explanation + (f" ({j.rejection_reason})" if j.rejection_reason else ""),
                    uncertainty=" ".join(filter(None, [j.uncertainty, *notes])) or None,
                    contradictions=contradictions, model_confidence=j.confidence, evidence_ids=valid,
                    rejected_refs=bool(rejected))

    def _unjudged_row(c: cand.Candidate) -> dict:
        return _row(c, category=c.category.value, status=SignalStatus.NEEDS_REVIEW.value,
                    observation_type="direct_observation", compliance_stage=c.compliance_stage.value
                    if c.compliance_stage else None, description=c.excerpt[:400],
                    relevance="Found by keyword rule; the model did not assess it.",
                    uncertainty="Not interpreted by the model.", contradictions=[], model_confidence="low",
                    evidence_ids=[c.evidence_id], rejected_refs=False)

    def _row(c: cand.Candidate, *, category, status, observation_type, compliance_stage, description, relevance,
             uncertainty, contradictions, model_confidence, evidence_ids, rejected_refs) -> dict:
        fresh = freshness(c.item.published_at, settings=settings)
        if status == SignalStatus.REJECTED_CANDIDATE.value:
            score, details = None, {"version": SIGNAL_SCORING_VERSION, "note": "Rejected candidates are not scored."}
        else:
            score, details = score_signal(
                category=category, compliance_stage=compliance_stage, source_name=c.item.source_name,
                observation_type=observation_type, rejected_references=rejected_refs, fresh=fresh,
                framework_mentioned=c.framework_mentioned,
                security_role=bool(cand._SECURITY_ROLE.search(c.excerpt)),
                senior_compliance_role=bool(cand.FRAMEWORK.search(c.item.title or "") or
                                            (c.item.kind == "job_posting" and cand.FRAMEWORK.search(c.excerpt))),
                settings=settings)
        return dict(
            category=category, description=description, status=status, observation_type=observation_type,
            compliance_stage=compliance_stage, relevance_explanation=relevance, uncertainty=uncertainty,
            contradictions=contradictions, signal_score=score, score_components=details,
            strength=strength_band(score) if score is not None else "weak",
            confidence=signal_confidence(model_confidence, status=status, observation_type=observation_type,
                                         date_known=c.item.published_at is not None, rejected_references=rejected_refs),
            published_at=c.item.published_at, published_date_source=c.item.published_date_source,
            retrieved_at=c.item.retrieved_at, freshness=fresh, source_name=c.item.source_name,
            source_url=c.item.url, event_key=c.event_key, evidence_ids=evidence_ids,
        )

    def persist(state: SigState) -> SigState:
        parsed: SignalAnalysis = state["parsed"]
        created = seen_again = 0
        with session_factory() as db:
            existing = {s.event_key: s for s in db.scalars(select(BuyingSignal).where(
                BuyingSignal.company_id == state["company_id"], BuyingSignal.event_key.is_not(None)))}
            scored_at = now()
            for row in state["rows"]:
                ids = [uuid.UUID(i) for i in row.pop("evidence_ids")]
                prior = existing.get(row["event_key"])
                if prior is not None:
                    # Same source and event: never duplicated, never re-classified; only marked as seen.
                    prior.last_seen_at = scored_at
                    seen_again += 1
                    continue
                signal = BuyingSignal(company_id=state["company_id"], detected_at=row["retrieved_at"] or scored_at,
                                      scoring_version=SIGNAL_SCORING_VERSION, scored_at=scored_at,
                                      model_name=state["llm"]["model"], prompt_version=SIGNAL_PROMPT_VERSION,
                                      execution_id=state["execution_id"], last_seen_at=scored_at,
                                      evidence_id=ids[0] if ids else None, **row)
                signal.evidence = list(db.scalars(select(Evidence).where(Evidence.id.in_(ids)))) if ids else []
                db.add(signal)
                existing[row["event_key"]] = signal
                created += 1
            db.commit()
        _complete(state, summary=parsed.overall_summary, extra={
            "signals_created": created, "signals_seen_again": seen_again, "validation_issues": state["issues"],
            "missing_information": parsed.missing_information, "ignored_instructions": parsed.ignored_instructions,
            "llm": {**state["llm"], "graph_attempts": state["attempts"], "malformed_responses": state.get("malformed", [])},
            "model_name": state["llm"]["model"], "prompt_version": SIGNAL_PROMPT_VERSION,
            "scoring_version": SIGNAL_SCORING_VERSION})
        return {}

    def _complete(state: SigState, *, summary: str, extra: dict | None = None):
        failed_sources = [s["source"] for s in state["sources"] if s["status"] in _ATTEMPTED_FAILURES]
        with session_factory() as db:
            ex = db.get(WorkflowExecution, state["execution_id"])
            ex.status = (ExecutionStatus.PARTIALLY_COMPLETED if failed_sources else ExecutionStatus.COMPLETED).value
            ex.completed_at = now()
            ex.error_details = (f"Some sources could not be read: {', '.join(failed_sources)}." if failed_sources
                                else None)
            ex.details = {"summary": summary, "sources": state["sources"],
                          "candidates": len(state.get("candidates") or []),
                          "duplicate_items_dropped": state.get("duplicates_dropped", 0), **(extra or {})}
            db.commit()

    def fail(state: SigState) -> SigState:
        message = state.get("error") or (f"The AI model returned malformed output {state.get('attempts', 0)} "
                                         "time(s); no signals were saved.")
        with session_factory() as db:
            ex = db.get(WorkflowExecution, state["execution_id"])
            ex.status, ex.completed_at = ExecutionStatus.FAILED.value, now()
            ex.started_at = ex.started_at or ex.completed_at
            ex.error_details = f"{message} Retrieved source evidence was kept; no signals were saved."[:1000]
            ex.details = {"sources": state.get("sources", []), "candidates": len(state.get("candidates") or []),
                          "malformed_responses": state.get("malformed", [])}
            db.commit()
        return {"error": message}

    g = StateGraph(SigState)
    for name, fn in [("load_profile", load_profile), ("retrieve_sources", retrieve_sources),
                     ("extract_candidates", extract_candidates), ("finish_without_signals", finish_without_signals),
                     ("interpret", interpret), ("validate_output", validate_output),
                     ("validate_and_score", validate_and_score), ("persist", persist), ("fail", fail)]:
        g.add_node(name, fn)
    g.add_edge(START, "load_profile")
    g.add_edge("load_profile", "retrieve_sources")
    g.add_edge("retrieve_sources", "extract_candidates")
    g.add_conditional_edges("extract_candidates", sufficiency,
                            {"interpret": "interpret", "finish_without_signals": "finish_without_signals"})
    g.add_edge("finish_without_signals", END)
    g.add_edge("interpret", "validate_output")
    g.add_conditional_edges("validate_output", after_validation,
                            {"interpret": "interpret", "validate_and_score": "validate_and_score", "fail": "fail"})
    g.add_edge("validate_and_score", "persist")
    g.add_edge("persist", END)
    g.add_edge("fail", END)
    return g.compile()


def run_signal_analysis(execution_id: uuid.UUID, company_id: uuid.UUID, *, session_factory: sessionmaker,
                        provider: LLMProvider, fetcher_for: Callable, adapters=None) -> dict[str, Any]:
    try:
        return build_graph(session_factory, provider, fetcher_for, adapters).invoke(
            {"execution_id": execution_id, "company_id": company_id})
    except Exception:  # noqa: BLE001
        logger.exception("Signal analysis %s crashed", execution_id)
        with session_factory() as db:
            ex = db.get(WorkflowExecution, execution_id)
            if ex is not None and not ExecutionStatus(ex.status).is_terminal:
                ex.status, ex.completed_at = ExecutionStatus.FAILED.value, now()
                ex.started_at = ex.started_at or ex.completed_at
                ex.error_details = "Unexpected error during signal analysis; no signals were saved."
                db.commit()
        return {"error": "crashed"}
