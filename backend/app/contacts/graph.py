"""Decision-maker discovery workflow, orchestrated with LangGraph.

  load_context ─► retrieve_signals ─► identify_departments ─► discover_profiles ─► extract_candidates
      ─┬─► evaluate ─┬─► interpret (Gemini, only when context is needed) ─► validate_interpretation ─┐
       │             └──────────────────────────────────────────────────────────────────────────┴─► rank
       │                 ─► persist_contacts ─► email_discovery ─► email_verification ─► finalize ─► END
       └─► finish_without_contacts ─► END

Deterministic: source retrieval, name/title extraction, merging, conflict and staleness detection, role
relevance, company context, evidence quality, ranking, email rules. Gemini (optional, one call): interpret
responsibilities from quoted evidence; validated and only able to refine responsibility alignment.
Hunter.io (optional): domain search as a people source, email finder, email verifier.
"""

from __future__ import annotations

import logging
import uuid
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from typing import Any, TypedDict

from langgraph.graph import END, START, StateGraph
from pydantic import ValidationError
from sqlalchemy import select, true
from sqlalchemy.orm import sessionmaker

from app.contacts import evaluate as ev
from app.contacts import roles
from app.contacts.enrichment import Enrichment, accept_found_email, apply_finder, apply_verification
from app.contacts.hunter import HunterClient
from app.contacts.prompt import CONTACT_PROMPT_VERSION, SYSTEM_PROMPT, ContactInterpretation, build_prompt
from app.contacts.sources import COMPANY_WEBSITE, HUNTER_DOMAIN_SEARCH, default_adapters
from app.core.config import get_settings
from app.models import (
    BuyingSignal,
    Company,
    Contact,
    ContactObservation,
    Evidence,
    HumanDecision,
    IcpAssessment,
    SourceRetrieval,
    WorkflowExecution,
)
from app.models.enums import (
    EmailVerificationStatus,
    EvidenceCategory,
    EvidenceKind,
    ExecutionStatus,
    SignalStatus,
    SourceStatus,
)
from app.qualification.llm import LLMError, LLMProvider
from app.signals.sources import CompanyRef, SourceContext, run_adapter

logger = logging.getLogger("app.contacts")

WORKFLOW_NAME = "contact_discovery"
_SOURCE_FAILURES = {SourceStatus.FAILED.value, SourceStatus.BLOCKED.value, SourceStatus.ROBOTS_DISALLOWED.value,
                    SourceStatus.LOGIN_REQUIRED.value}


class CState(TypedDict, total=False):
    execution_id: uuid.UUID
    company_id: uuid.UUID
    company: CompanyRef
    ctx: ev.CompanyContext
    enrichment: Any
    sources: list[dict]
    items: list
    candidates: list
    skipped: int
    interpretation: dict
    raw: str
    prompt: str
    attempts: int
    malformed: list[str]
    llm: dict
    parsed: ContactInterpretation
    issues: list[dict]
    contact_ids: dict
    recommended: str | None
    email: dict
    error: str


def now() -> datetime:
    return datetime.now(UTC)


def build_graph(session_factory: sessionmaker, provider: LLMProvider | None, fetcher_for: Callable,
                hunter: HunterClient | None, adapters_factory: Callable | None = None):
    settings = get_settings()

    def _set_status(execution_id, status: ExecutionStatus, **fields):
        with session_factory() as db:
            ex = db.get(WorkflowExecution, execution_id)
            ex.status = status.value
            for k, v in fields.items():
                setattr(ex, k, v)
            db.commit()

    def _enrichment(state) -> Enrichment:
        return state["enrichment"]

    # ------------------------------------------------------------------ context
    def load_context(state: CState) -> CState:
        with session_factory() as db:
            c = db.get(Company, state["company_id"])
            icp = db.scalar(select(IcpAssessment).where(IcpAssessment.company_id == c.id)
                            .order_by(IcpAssessment.assessed_at.desc()).limit(1))
            employees = ev.parse_employees(c.company_size)
            ctx = ev.CompanyContext(name=c.name, domain=c.domain, employees=employees,
                                    size_band=ev.size_band(employees),
                                    icp_status=icp.qualification_status if icp else None)
            company = CompanyRef(name=c.name, domain=c.domain, website_url=c.website_url)
        _set_status(state["execution_id"], ExecutionStatus.FETCHING_WEBSITE, started_at=now())
        enrichment = Enrichment(session_factory, hunter, company_id=state["company_id"],
                                execution_id=state["execution_id"], cache_days=settings.hunter_cache_days)
        return {"company": company, "ctx": ctx, "enrichment": enrichment, "issues": []}

    def retrieve_signals(state: CState) -> CState:
        """Buying signals are context only — contact discovery does not require them."""
        with session_factory() as db:
            rows = db.scalars(select(BuyingSignal).where(BuyingSignal.company_id == state["company_id"])
                              .order_by(BuyingSignal.detected_at.desc())).all()
            rejected = {d.signal_id for d in db.scalars(select(HumanDecision).where(
                HumanDecision.company_id == state["company_id"], HumanDecision.signal_id.is_not(None))
                .order_by(HumanDecision.decided_at)) if d.signal_status == SignalStatus.REJECTED_CANDIDATE.value}
            state["ctx"].signals = [
                {"category": s.category, "description": s.description[:200], "strength": s.strength,
                 "evidence_id": str(s.evidence_id) if s.evidence_id else None}
                for s in rows if s.status != SignalStatus.REJECTED_CANDIDATE.value and s.id not in rejected][:15]
        return {}

    def identify_departments(state: CState) -> CState:
        state["ctx"].departments = ev.identify_departments(state["ctx"])
        return {}

    # ------------------------------------------------------------------ discovery
    def discover_profiles(state: CState) -> CState:
        ctx_src = SourceContext(fetcher_for=fetcher_for)
        enrichment = _enrichment(state)
        adapters = (adapters_factory(enrichment) if adapters_factory
                    else default_adapters(enrichment, settings.contact_max_pages))
        with ThreadPoolExecutor(len(adapters), thread_name_prefix="contact-source") as pool:  # independent sources
            results = list(pool.map(lambda a: run_adapter(a, state["company"], ctx_src), adapters))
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
        return {"sources": summary, "items": items}

    def extract_candidates(state: CState) -> CState:
        candidates, skipped = ev.merge_items(state["items"], outdated_days=settings.contact_outdated_days)
        ctx = state["ctx"]
        live = [c for c in candidates if not c.outdated]
        leaders = [c for c in live if c.group == roles.SECURITY_COMPLIANCE_LEADERSHIP]
        ctx.has_security_function = bool(leaders)
        ctx.security_function_reason = (f"{leaders[0].full_name} ({leaders[0].job_title}) is publicly listed."
                                        if leaders else "No security or compliance leader was found publicly.")
        ctx.has_technical_leader = any(c.group == roles.TECHNICAL_LEADERSHIP for c in live)
        # Each sighting becomes citable evidence (identical quotes are reused).
        with session_factory() as db:
            existing = {(e.source_url, e.excerpt): e for e in db.scalars(select(Evidence).where(
                Evidence.company_id == state["company_id"], Evidence.category == EvidenceCategory.PEOPLE.value))}
            for c in candidates:
                for idx, it in enumerate(c.items):
                    key = (it.source_url, it.excerpt)
                    e = existing.get(key)
                    if e is None:
                        e = Evidence(company_id=state["company_id"], source_url=it.source_url,
                                     page_title=(it.page_title or "")[:500] or None, excerpt=it.excerpt,
                                     category=EvidenceCategory.PEOPLE.value, kind=EvidenceKind.OBSERVED_FACT.value,
                                     collected_at=it.retrieved_at, source_available=True, source_name=it.source_name,
                                     published_at=it.published_at, execution_id=state["execution_id"],
                                     reliability_notes=_reliability(it))
                        db.add(e)
                        db.flush()
                        existing[key] = e
                    c.evidence_by_item[idx] = str(e.id)
            db.commit()
        logger.info("Contacts %s: %d people kept, %d not in a relevant role", state["execution_id"], len(candidates),
                    skipped)
        return {"candidates": candidates, "skipped": skipped}

    def has_candidates(state: CState) -> str:
        return "evaluate" if state["candidates"] else "finish_without_contacts"

    def evaluate(state: CState) -> CState:
        cands = state["candidates"]
        for c in cands:
            ev.responsibility_from_evidence(c)
            c.alignment, c.basis = ev.deterministic_alignment(c, state["ctx"])
            ev.score(c, state["ctx"], settings)
        # Gemini is used only when context is needed: technical/executive roles near the top (does the CTO own
        # compliance here?), conflicting titles, or several plausible people to tell apart.
        top = sorted(cands, key=lambda c: -c.overall)[:3]
        needed = (any(c.group in (roles.TECHNICAL_LEADERSHIP, roles.EXECUTIVE) for c in top)
                  or any(c.conflicts for c in cands) or sum(1 for c in cands if c.role_score >= 50) >= 2)
        if not needed:
            return {"interpretation": {"status": "not_needed", "note": "The ranking was clear from titles and "
                                                                      "evidence; no AI call was made."}}
        if provider is None:
            return {"interpretation": {"status": "not_configured",
                                       "note": "Gemini is not configured (GEMINI_API_KEY is empty). Responsibilities "
                                               "were judged by the fixed rules only."}}
        return {"interpretation": {"status": "pending"}}

    # ------------------------------------------------------------------ Gemini (optional)
    def needs_interpretation(state: CState) -> str:
        return "interpret" if state["interpretation"]["status"] == "pending" else "rank"

    def interpret(state: CState) -> CState:
        attempts = state.get("attempts", 0) + 1
        if attempts == 1:
            _set_status(state["execution_id"], ExecutionStatus.ASSESSING)
        prompt = state.get("prompt") or _prompt(state)
        try:
            result = provider.generate_json(system=SYSTEM_PROMPT, prompt=prompt, schema=ContactInterpretation)
        except LLMError as exc:
            return {"attempts": attempts, "prompt": prompt, "error": exc.public_message}
        llm = {"provider": result.provider, "model": result.model, "latency_ms": result.latency_ms,
               "usage": result.usage, "transport_attempts": result.attempts}
        return {"attempts": attempts, "prompt": prompt, "raw": result.text, "llm": llm}

    def _prompt(state: CState) -> str:
        ctx = state["ctx"]
        cands = []
        for c in state["candidates"]:
            cands.append({"candidate_id": c.id, "name": c.full_name, "title": c.job_title,
                          "titles_seen": c.titles_seen, "role_group": c.group, "possibly_outdated": c.outdated,
                          "evidence": [{"evidence_id": c.evidence_by_item[i], "source": it.source_name,
                                        "url": it.source_url, "excerpt": it.excerpt[:500],
                                        "published": it.published_at.date().isoformat() if it.published_at
                                        else "unknown"} for i, it in enumerate(c.items) if i in c.evidence_by_item]})
        context = [{"evidence_id": s["evidence_id"], "buying_signal": s["category"], "text": s["description"]}
                   for s in ctx.signals if s["evidence_id"]][:10]
        return build_prompt({"name": ctx.name, "domain": ctx.domain, "employees": ctx.employees,
                             "size_band": ctx.size_band, "icp_status": ctx.icp_status,
                             "security_function": ctx.security_function_reason,
                             "departments": ctx.departments}, cands, context)

    def validate_interpretation(state: CState) -> CState:
        if state.get("error"):
            return {}
        try:
            return {"parsed": ContactInterpretation.model_validate_json(state["raw"])}
        except (ValidationError, ValueError) as exc:
            return {"malformed": [*state.get("malformed", []), str(exc).splitlines()[0][:300]]}

    def after_interpretation(state: CState) -> str:
        if state.get("error") or state.get("parsed") is not None:
            return "rank"
        return "interpret" if state["attempts"] <= settings.llm_malformed_retries else "rank"

    # ------------------------------------------------------------------ ranking and persistence
    def rank(state: CState) -> CState:
        cands, issues = state["candidates"], state["issues"]
        interp = state.get("interpretation") or {}
        parsed: ContactInterpretation | None = state.get("parsed")
        if parsed is not None:
            with session_factory() as db:
                company_evidence = {str(i) for i in db.scalars(select(Evidence.id).where(
                    Evidence.company_id == state["company_id"]))}
            by_id = {c.id: c for c in cands}
            seen = set()
            for j in parsed.candidates:
                c = by_id.get(j.candidate_id.strip())
                if c is None or c.id in seen:
                    issues.append({"candidate_id": j.candidate_id[:20], "reason": "unknown or duplicate candidate_id; "
                                                                                 "ignored"})
                    continue
                seen.add(c.id)
                ev.apply_interpretation(c, j, company_evidence, issues)
            interp = {"status": "completed", "model": state["llm"]["model"], "prompt_version": CONTACT_PROMPT_VERSION,
                      "suggested_candidate": parsed.suggested_contact_id, "suggestion_reason": parsed.suggestion_reason,
                      "missing_information": parsed.missing_information,
                      "ignored_instructions": parsed.ignored_instructions, "llm": state["llm"]}
        elif interp.get("status") == "pending":
            reason = state.get("error") or (f"The AI model returned malformed output {state.get('attempts', 0)} "
                                            "time(s).")
            interp = {"status": "failed", "note": f"{reason} Responsibilities were judged by the fixed rules only; no "
                                                  "AI interpretation is shown.",
                      "malformed_responses": state.get("malformed", [])}
        for c in cands:
            ev.score(c, state["ctx"], settings)
        recommended = ev.rank(cands)
        if parsed is not None and parsed.suggested_contact_id:
            agrees = recommended is not None and parsed.suggested_contact_id.strip() == recommended.id
            interp["suggestion_agrees_with_ranking"] = agrees
        return {"interpretation": interp, "recommended": recommended.id if recommended else None}

    def persist_contacts(state: CState) -> CState:
        _set_status(state["execution_id"], ExecutionStatus.SAVING_RECORDS)
        interp = state["interpretation"]
        stamp = now()
        ids: dict[str, str] = {}
        with session_factory() as db:
            existing = {c.person_key: c for c in db.scalars(select(Contact).where(
                Contact.company_id == state["company_id"]))}
            for c in state["candidates"]:
                row = existing.get(c.person_key)
                if row is None:
                    row = Contact(company_id=state["company_id"], person_key=c.person_key, full_name=c.full_name,
                                  discovered_at=stamp)
                    db.add(row)
                elif row.job_title and c.job_title and row.job_title != c.job_title:
                    c.uncertainties.append(f"Title changed since the last run: was '{row.job_title}'. The earlier "
                                           "title is kept in the history.")
                _apply(row, c, interp, state, stamp)
                db.flush()
                for idx, it in enumerate(c.items):
                    db.add(ContactObservation(
                        contact_id=row.id, company_id=state["company_id"], execution_id=state["execution_id"],
                        evidence_id=uuid.UUID(c.evidence_by_item[idx]) if idx in c.evidence_by_item else None,
                        source_name=it.source_name, source_url=it.source_url, job_title=it.job_title,
                        department=it.department, profile_url=it.profile_url, excerpt=it.excerpt[:2000],
                        published_at=it.published_at, last_confirmed_at=it.last_confirmed_at, observed_at=stamp))
                    if it.email and not row.email:
                        accept_found_email(row, email=it.email, provenance=it.email_provenance, score=it.email_score,
                                           source=it.source_name, domain=state["company"].domain,
                                           provider_status=it.email_provider_status,
                                           provider_checked_on=it.email_provider_checked_on)
                ev_ids = [uuid.UUID(i) for i in c.evidence_ids]
                linked = {e.id for e in row.evidence}
                row.evidence.extend(db.scalars(select(Evidence).where(Evidence.id.in_(
                    [i for i in ev_ids if i not in linked])))) if ev_ids else None
                ids[c.id] = str(row.id)
            _mark_unseen(db, state, {c.person_key for c in state["candidates"]}, stamp)
            db.commit()
        return {"contact_ids": ids}

    def _apply(row: Contact, c: ev.Candidate, interp: dict, state: CState, stamp: datetime) -> None:
        row.full_name, row.job_title, row.department = c.full_name, c.job_title, c.department
        row.profile_url = c.profile_url or row.profile_url
        best = max(c.items, key=lambda i: ev.SOURCE_RELIABILITY.get(i.source_name, 50))
        row.source_name, row.source_url = best.source_name, best.source_url
        row.last_seen_at, row.still_listed, row.is_outdated = stamp, True, c.outdated
        row.role_key, row.role_group = (c.role.key if c.role else None), c.group
        row.role_relevance, row.role_relevance_score = c.role_band, c.role_score
        row.responsibility_alignment, row.responsibility_basis = c.alignment, c.basis
        row.responsibilities = c.responsibilities
        row.company_context_score, row.evidence_quality_score = c.context_score, c.evidence_score
        row.identity_confidence = round(c.evidence_score / 100, 2)
        row.contact_confidence, row.overall_score, row.rank = c.confidence, c.overall, c.rank
        row.recommendation, row.selection_reason = c.recommendation, c.reason
        row.uncertainties = list(dict.fromkeys(c.uncertainties))
        row.conflicts = c.conflicts
        row.score_components = {**c.components, "interpretation": c.interpretation or None}
        row.scoring_version, row.evaluated_at = ev.CONTACT_SCORING_VERSION, stamp
        row.interpretation_status = interp.get("status")
        row.model_name = interp.get("model") if interp.get("status") == "completed" else None
        row.prompt_version = CONTACT_PROMPT_VERSION if interp.get("status") == "completed" else None
        row.execution_id = state["execution_id"]

    def _mark_unseen(db, state: CState, seen: set[str], stamp: datetime) -> None:
        """People found before but not now. Only marked as no longer listed when every source they came from
        was read successfully in this run; otherwise their absence says nothing."""
        ok_sources = {s["source"] for s in state["sources"] if s["status"] in (SourceStatus.RETRIEVED.value,
                                                                              SourceStatus.NO_RESULTS.value)}
        if COMPANY_WEBSITE in ok_sources:
            ok_sources.add("company_newsroom")
        for row in db.scalars(select(Contact).where(Contact.company_id == state["company_id"],
                                                    Contact.person_key.not_in(seen) if seen else true())):
            sources = set(db.scalars(select(ContactObservation.source_name).where(
                ContactObservation.contact_id == row.id)))
            if row.still_listed and sources and sources <= ok_sources:
                row.still_listed = False
                row.rank, row.recommendation = None, None
                row.uncertainties = [*(row.uncertainties or []),
                                     f"Not found in the run of {stamp.date().isoformat()}; the person may have changed "
                                     "role or left. Earlier records are kept."]

    def email_discovery(state: CState) -> CState:
        enrichment = _enrichment(state)
        summary = {"configured": enrichment.configured, "lookups": []}
        if not enrichment.configured:
            summary["note"] = "Hunter.io is not configured; no email discovery was attempted."
            return {"email": summary}
        targets = [c for c in state["candidates"] if c.recommendation in ("recommended", "alternative")]
        targets = targets[: settings.contact_email_lookup_top_n]
        for c in targets:
            with session_factory() as db:
                row = db.get(Contact, uuid.UUID(state["contact_ids"][c.id]))
                if row.email:
                    continue
                first, last = roles.split_name(row.full_name)
                outcome = enrichment.email_finder(row.id, state["company"].domain, first, last)
                result = apply_finder(row, outcome, state["company"].domain)
                db.commit()
                summary["lookups"].append({"contact_id": str(row.id), "result": result, "status": outcome.status})
        return {"email": summary}

    def email_verification(state: CState) -> CState:
        enrichment, summary = _enrichment(state), state["email"]
        if not (enrichment.configured and settings.contact_verify_recommended and state.get("recommended")):
            return {}
        with session_factory() as db:
            row = db.get(Contact, uuid.UUID(state["contact_ids"][state["recommended"]]))
            if row.email and row.email_verification_status == EmailVerificationStatus.NOT_CHECKED.value:
                outcome = enrichment.email_verifier(row.id, row.email)
                summary["verification"] = {"contact_id": str(row.id), "status": outcome.status,
                                           "result": apply_verification(row, outcome)}
                db.commit()
        return {"email": summary}

    def finalize(state: CState) -> CState:
        cands = state["candidates"]
        ids = state["contact_ids"]
        rec = state.get("recommended")
        missing = []
        if rec is None:
            missing.append("No current, publicly identifiable person in a relevant role was found.")
        if not any(c.group == roles.SECURITY_COMPLIANCE_LEADERSHIP for c in cands):
            missing.append("No security or compliance leader is named publicly.")
        missing += (state["interpretation"].get("missing_information") or [])
        suggested = state["interpretation"].pop("suggested_candidate", None)
        if suggested:
            state["interpretation"]["suggested_contact_id"] = ids.get(suggested.strip())
        _complete(state, summary=(f"{len(cands)} candidate(s) in relevant roles; recommended: "
                                  f"{next((c.full_name for c in cands if c.id == rec), 'none')}."),
                  extra={"recommended_contact_id": ids.get(rec) if rec else None,
                         "ranking": [{"contact_id": ids[c.id], "name": c.full_name, "title": c.job_title,
                                      "overall_score": c.overall, "recommendation": c.recommendation}
                                     for c in cands],
                         "missing_information": list(dict.fromkeys(missing)), "email": state.get("email") or {}})
        return {}

    def finish_without_contacts(state: CState) -> CState:
        with session_factory() as db:
            _mark_unseen(db, state, set(), now())
            db.commit()
        state = {**state, "interpretation": {"status": "not_needed", "note": "No candidates to interpret."}}
        _complete(state, summary="No publicly identifiable decision-maker was found in the sources that could be "
                                 "read. This does not mean the company has no such person.",
                  extra={"recommended_contact_id": None, "ranking": [],
                         "missing_information": ["No named person in a security, compliance or technical leadership "
                                                 "role was found on the company's public pages or in the enabled "
                                                 "providers."], "email": {}})
        return {}

    def _complete(state: CState, *, summary: str, extra: dict):
        failed = [s["source"] for s in state["sources"] if s["status"] in _SOURCE_FAILURES]
        hunter_errors = [c for c in _enrichment(state).calls if c["status"] not in ("success", "not_found", "refused")]
        interp = state.get("interpretation") or {}
        notes = []
        if failed:
            notes.append(f"Some sources could not be read: {', '.join(failed)}.")
        if interp.get("status") == "failed":
            notes.append(interp["note"])
        if hunter_errors:
            notes.append("Some Hunter.io requests did not complete: " + "; ".join(
                f"{c['operation']} ({c.get('error') or c['status']})" for c in hunter_errors) + ".")
        ctx: ev.CompanyContext = state["ctx"]
        with session_factory() as db:
            ex = db.get(WorkflowExecution, state["execution_id"])
            ex.status = (ExecutionStatus.PARTIALLY_COMPLETED if notes else ExecutionStatus.COMPLETED).value
            ex.completed_at = now()
            ex.error_details = " ".join(notes)[:1000] or None
            ex.details = {
                "summary": summary, "sources": state["sources"], "candidates": len(state.get("candidates") or []),
                "people_not_in_relevant_roles": state.get("skipped", 0),
                "departments": ctx.departments,
                "company_context": {"employees": ctx.employees, "size_band": ctx.size_band,
                                    "has_security_function": ctx.has_security_function,
                                    "security_function": ctx.security_function_reason,
                                    "icp_status": ctx.icp_status, "signals_considered": len(ctx.signals)},
                "interpretation": interp, "hunter_requests": _enrichment(state).calls,
                "validation_issues": state.get("issues", []), "scoring_version": ev.CONTACT_SCORING_VERSION,
                **extra}
            db.commit()

    g = StateGraph(CState)
    for name, fn in [("load_context", load_context), ("retrieve_signals", retrieve_signals),
                     ("identify_departments", identify_departments), ("discover_profiles", discover_profiles),
                     ("extract_candidates", extract_candidates), ("evaluate", evaluate), ("interpret", interpret),
                     ("validate_interpretation", validate_interpretation), ("rank", rank),
                     ("persist_contacts", persist_contacts), ("email_discovery", email_discovery),
                     ("email_verification", email_verification), ("finalize", finalize),
                     ("finish_without_contacts", finish_without_contacts)]:
        g.add_node(name, fn)
    g.add_edge(START, "load_context")
    g.add_edge("load_context", "retrieve_signals")
    g.add_edge("retrieve_signals", "identify_departments")
    g.add_edge("identify_departments", "discover_profiles")
    g.add_edge("discover_profiles", "extract_candidates")
    g.add_conditional_edges("extract_candidates", has_candidates,
                            {"evaluate": "evaluate", "finish_without_contacts": "finish_without_contacts"})
    g.add_conditional_edges("evaluate", needs_interpretation, {"interpret": "interpret", "rank": "rank"})
    g.add_edge("interpret", "validate_interpretation")
    g.add_conditional_edges("validate_interpretation", after_interpretation,
                            {"interpret": "interpret", "rank": "rank"})
    g.add_edge("rank", "persist_contacts")
    g.add_edge("persist_contacts", "email_discovery")
    g.add_edge("email_discovery", "email_verification")
    g.add_edge("email_verification", "finalize")
    g.add_edge("finalize", END)
    g.add_edge("finish_without_contacts", END)
    return g.compile()


def _reliability(it) -> str:
    if it.source_name == HUNTER_DOMAIN_SEARCH:
        return ("Third-party record from Hunter.io's index of public pages; title as reported by the provider"
                + (f", last seen {it.last_confirmed_at.date().isoformat()}" if it.last_confirmed_at else "") + ".")
    return (f"Quoted from the company's {'announcement' if it.kind == 'press_mention' else 'public page'}. "
            f"Publication date: {it.published_at.date().isoformat() if it.published_at else 'unknown'}.")


def run_contact_discovery(execution_id: uuid.UUID, company_id: uuid.UUID, *, session_factory: sessionmaker,
                          provider: LLMProvider | None, fetcher_for: Callable, hunter: HunterClient | None,
                          adapters_factory: Callable | None = None) -> dict[str, Any]:
    try:
        return build_graph(session_factory, provider, fetcher_for, hunter, adapters_factory).invoke(
            {"execution_id": execution_id, "company_id": company_id})
    except Exception:  # noqa: BLE001
        logger.exception("Contact discovery %s crashed", execution_id)
        with session_factory() as db:
            ex = db.get(WorkflowExecution, execution_id)
            if ex is not None and not ExecutionStatus(ex.status).is_terminal:
                ex.status, ex.completed_at = ExecutionStatus.FAILED.value, now()
                ex.started_at = ex.started_at or ex.completed_at
                ex.error_details = "Unexpected error during contact discovery; see server logs."
                db.commit()
        return {"error": "crashed"}
