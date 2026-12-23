"""The automatic run behind the Home page.

    find 20 companies ─► read their websites ─► check ICP fit ─► find the person and email ─► draft ─► email you
         (Hunter)            (scraper)           (Gemini)        top 3 (scraper + Hunter)    (Gemini)   (Resend)

It calls the same services as the buttons on the website, so their rules still apply. Every step skips what is already
done: a run cut short by a restart continues when the site is opened again. It never emails a company.
"""

from __future__ import annotations

import logging
import threading
import time
import uuid
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from app.contacts.hunter import HunterClient
from app.core.config import get_settings
from app.core.errors import AppError, ConflictError, NotFoundError
from app.discovery.research import WORKFLOW_NAME as DISCOVERY_WORKFLOW
from app.discovery.research import FetcherFactory, run_execution
from app.models import (
    Company, Contact, DraftFeedback, DraftPreview, HumanDecision, IcpAssessment, OutreachDraft, OutreachDraftVersion,
    PipelineRun, WorkflowExecution)
from app.models.enums import (
    DecisionType, ExecutionStatus, FeedbackAction, OutreachEventType, OutreachStatus, ProviderStatus, QualificationStatus, RunStatus, RunStep, SourceType)
from app.outreach import proof, style
from app.schemas.research import DecisionCreate
from app.services import ai_runs, contacts, decisions, discovery, draft_review, outreach, qualification

logger = logging.getLogger("app.services.pipeline")
ACTOR = "Automatic run"
# Sprinto's ICP as Hunter filters: US software companies of roughly Series A–C size. The strict search goes first,
# the wider one fills up to 20.
_BASE = {"industry": {"include": ["Software Development"]}, "headcount": ["51-200", "201-500"],
         "headquarters_location": {"include": [{"country": "US"}]}, "limit": 100}
SEARCHES = ({**_BASE, "keywords": {"include": ["saas", "enterprise", "security"], "match": "all"}},
            {**_BASE, "keywords": {"include": ["saas", "enterprise"], "match": "all"}})
READ_ROUNDS = 4  # companies whose website cannot be read are replaced, at most this many times
MAX_EARLIER = 30  # top companies of earlier searches kept on the page
AI_PASSES = 4  # a company Gemini was too busy for is tried again, after a pause
AI_PAUSE_S = 20.0
_AI_BUSY = ("The AI provider rate-limited", "The AI provider is unavailable")
_READ = (ExecutionStatus.COMPLETED.value, ExecutionStatus.PARTIALLY_COMPLETED.value)
MIN_PEOPLE = 5  # Hunter knows this many people there, so an email address is likely to be found


class RunActiveError(ConflictError):
    code = "run_in_progress"


class RestyleFailedError(AppError):
    status_code = 502
    code = "restyle_failed"


@dataclass(frozen=True)
class Deps:
    """Everything a run needs from outside; tests pass fakes."""

    session_factory: sessionmaker
    fetcher_factory: FetcherFactory
    provider_factory: Callable
    hunter_factory: Callable[[], HunterClient | None]
    sender_factory: Callable
    pool_factory: Callable
    adapters_factory: Callable | None = None
    sleep: Callable[[float], None] = time.sleep


class _Now:
    """A runner that does the work at once: the run is already in the background."""

    def __init__(self, session_factory: sessionmaker):
        self.session_factory = session_factory

    def submit(self, job: Callable[[], object]) -> None:
        job()


class _Stop(Exception):
    """The run cannot continue; the message is shown on the Home page."""


# ============================================================================ start


_active: set[uuid.UUID] = set()  # runs this process is working on
_guard = threading.Lock()


def _in_thread(fn: Callable[[], None]) -> None:
    threading.Thread(target=fn, name="pipeline-run", daemon=True).start()


def get_launcher() -> Callable[[Callable[[], None]], None]:
    """FastAPI dependency; tests run it inline."""
    return _in_thread


def latest(db: Session) -> PipelineRun | None:
    return db.scalar(select(PipelineRun).order_by(PipelineRun.created_at.desc()).limit(1))


def open_site(db: Session, deps: Deps, launch) -> PipelineRun | None:
    """The website was opened: start the first run, or continue one a restart interrupted. Otherwise do nothing, so
    refreshing the page never spends anything."""
    run = latest(db)
    if run is None:
        if not get_settings().run_auto_start:
            return None
        try:
            return start(db, deps, launch)
        except RunActiveError:  # two tabs opened at once
            return latest(db)
    if run.status == RunStatus.RUNNING:
        _launch(run.id, deps, launch)
        db.refresh(run)
    return run


def start(db: Session, deps: Deps, launch) -> PipelineRun:
    deps.provider_factory()  # a missing Gemini key is reported now, before a run is recorded
    run = PipelineRun(status=RunStatus.RUNNING.value, step=RunStep.FIND.value)
    db.add(run)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise RunActiveError("A run is already in progress. Wait for it to finish.") from exc
    _launch(run.id, deps, launch)
    db.refresh(run)
    return run


def retry(db: Session, deps: Deps, launch) -> PipelineRun:
    """Continue the latest run after it failed, from the step that failed."""
    run = latest(db)
    if run is None or run.status != RunStatus.FAILED:
        raise ConflictError("There is no failed run to continue.")
    run.status, run.error, run.completed_at = RunStatus.RUNNING.value, None, None
    db.commit()
    _launch(run.id, deps, launch)
    db.refresh(run)
    return run


def _launch(run_id: uuid.UUID, deps: Deps, launch) -> None:
    with _guard:
        if run_id in _active:
            return
        _active.add(run_id)

    def job():
        try:
            execute(run_id, deps)
        finally:
            with _guard:
                _active.discard(run_id)
    launch(job)


# ============================================================================ the run


def _save(deps: Deps, run_id: uuid.UUID, *, note: str | None = None, **fields) -> None:
    with deps.session_factory() as db:
        run = db.scalar(select(PipelineRun).where(PipelineRun.id == run_id).with_for_update())
        for k, v in fields.items():
            setattr(run, k, v)
        if note and note not in run.notes:
            run.notes = [*run.notes, note]
        db.commit()


def execute(run_id: uuid.UUID, deps: Deps) -> None:
    done = {"completed_at": None}
    try:
        ids = _readable_companies(run_id, deps)
        _save(deps, run_id, step=RunStep.FIT.value)
        _fit(ids, deps)
        _save(deps, run_id, step=RunStep.CONTACTS.value)
        _shortlist(run_id, ids, deps)
        _save(deps, run_id, step=RunStep.DRAFTS.value)
        _drafts(run_id, deps)
        done = {"status": RunStatus.READY.value, "step": RunStep.REVIEW.value}
    except (_Stop, AppError) as exc:
        done = {"status": RunStatus.FAILED.value, "error": getattr(exc, "message", None) or str(exc)}
    except Exception:  # noqa: BLE001 — the page must show that it stopped, whatever happened
        logger.exception("Run %s crashed", run_id)
        done = {"status": RunStatus.FAILED.value, "error": "The run stopped unexpectedly. Try continuing it."}
    _save(deps, run_id, **{**done, "completed_at": datetime.now(UTC)})


def _readable_companies(run_id: uuid.UUID, deps: Deps) -> list[uuid.UUID]:
    """The companies of this run, with websites that could be read. Many sites block robots or time out, so spare
    companies are read at the same time and the first ones that work are kept. When the search has no more, the run
    goes on with what it has."""
    s = get_settings()
    count = s.run_company_count
    with deps.session_factory() as db:
        run = db.get(PipelineRun, run_id)
        ids = [uuid.UUID(x) for x in run.company_ids]
        if run.shortlist:  # a restart after the top 3 were picked
            return ids
    for rounds_left in range(READ_ROUNDS, -1, -1):
        finished: set[uuid.UUID] = set()
        if ids:
            _save(deps, run_id, step=RunStep.RESEARCH.value)
            finished = _research(ids, deps, enough=count)
        with deps.session_factory() as db:
            good = _read_ids(db, ids)
        keep = sorted((i for i in ids if i in good), key=lambda i: i not in finished)[:count]
        missing = count - len(keep)
        new = _find(deps, missing + s.run_spare_companies) if missing > 0 and rounds_left else []
        if not new:
            ids = [*keep, *(i for i in ids if i not in good)][:count]
            _save(deps, run_id, company_ids=[str(i) for i in ids])
            break
        ids = keep + new
        _save(deps, run_id, company_ids=[str(i) for i in ids])
    if not ids:
        raise _Stop("Hunter.io returned no new companies for this ICP.")
    return ids


def _read_ids(db: Session, ids: list[uuid.UUID]) -> set[uuid.UUID]:
    return set(db.scalars(select(WorkflowExecution.company_id).where(
        WorkflowExecution.company_id.in_(ids), WorkflowExecution.workflow_name == DISCOVERY_WORKFLOW,
        WorkflowExecution.status.in_(_READ)))) if ids else set()


def _find(deps: Deps, count: int) -> list[uuid.UUID]:
    """Up to `count` companies that match the ICP and are not in the app yet, queued for reading. Hunter's company
    search costs no credits."""
    s = get_settings()
    with deps.session_factory() as db:
        known = {d.lower() for d in db.scalars(select(Company.domain))}
    skip = known | {d.strip().lower() for d in s.run_excluded_domains.split(",") if d.strip()}
    hunter = deps.hunter_factory()
    if hunter is None:
        raise _Stop("Finding companies needs a Hunter.io key. Set HUNTER_API_KEY in backend/.env.")
    picked: list[str] = []
    try:
        for filters in SEARCHES:
            out = hunter.discover(filters)
            if out.status != ProviderStatus.SUCCESS:
                raise _Stop(f"Hunter.io could not search for companies: {out.error or out.status}")
            for c in out.data["companies"]:
                domain = c["domain"].lower()
                if domain not in skip and c["people"] >= MIN_PEOPLE and len(picked) < count:
                    skip.add(domain)
                    picked.append(domain)
            if len(picked) >= count:
                break
    finally:
        hunter.close()
    if not picked:
        return []
    with deps.session_factory() as db:
        result, _executions = discovery.submit(db, [discovery.Entry(raw=d) for d in picked], SourceType.API)
        return [r.company_id for r in result.results if r.company_id]


def _research(ids: list[uuid.UUID], deps: Deps, enough: int) -> set[uuid.UUID]:
    """Read the websites, and score each company as soon as its own is read. Stops waiting once `enough` are done:
    slow sites finish on their own and are left out. Returns the companies that were read in time."""
    active = [s.value for s in ExecutionStatus if not s.is_terminal]
    with deps.session_factory() as db:
        done = _read_ids(db, ids)
        rows = db.execute(select(WorkflowExecution.id, WorkflowExecution.company_id).where(
            WorkflowExecution.company_id.in_(ids), WorkflowExecution.workflow_name == DISCOVERY_WORKFLOW,
            WorkflowExecution.status.in_(active))).all()
    todo = [x for x, _cid in rows]
    stop = threading.Event()

    def one(row) -> uuid.UUID | None:
        if stop.is_set():
            _skip_reading(row[0], deps)
            return None
        run_execution(row[0], session_factory=deps.session_factory, fetcher_factory=deps.fetcher_factory)
        if stop.is_set():
            return None
        _score(row[1], deps)
        with deps.session_factory() as db:
            return next(iter(_read_ids(db, [row[1]])), None)

    pool = ThreadPoolExecutor(get_settings().run_read_workers, thread_name_prefix="run-research")
    try:
        for future in as_completed([pool.submit(one, row) for row in rows]):
            if (cid := future.result()) is not None:
                done.add(cid)
            if len(done) >= enough:
                return done
    finally:
        stop.set()
        pool.shutdown(wait=False)
    deadline = time.monotonic() + 180  # sites that startup recovery is already reading
    while time.monotonic() < deadline:
        with deps.session_factory() as db:
            if not db.scalar(select(func.count()).select_from(WorkflowExecution).where(
                    WorkflowExecution.id.in_(todo), WorkflowExecution.status.in_(active))):
                break
        time.sleep(2)
    return done


def _skip_reading(execution_id: uuid.UUID, deps: Deps) -> None:
    """A spare company that was not needed: its website is never opened."""
    with deps.session_factory() as db:
        ex = db.scalar(select(WorkflowExecution).where(WorkflowExecution.id == execution_id).with_for_update())
        if ex is not None and ex.status == ExecutionStatus.QUEUED.value:
            ex.status, ex.completed_at = ExecutionStatus.CANCELLED.value, datetime.now(UTC)
            db.commit()


def _score(cid: uuid.UUID, deps: Deps) -> None:
    with deps.session_factory() as db:
        try:
            qualification.start(db, cid, runner=_Now(deps.session_factory), provider_factory=deps.provider_factory,
                                reassess=False)
        except (ai_runs.ResearchRequiredError, qualification.AlreadyAssessedError, ai_runs.RunInProgressError):
            pass  # the website could not be read, or this was done already


def _fit(ids: list[uuid.UUID], deps: Deps) -> None:
    """Score whatever was not scored while the websites were read, mostly because Gemini was too busy."""
    todo = ids
    for attempt in range(AI_PASSES):
        if attempt:
            deps.sleep(AI_PAUSE_S)
        with ThreadPoolExecutor(4, thread_name_prefix="run-fit") as pool:
            list(pool.map(lambda cid: _score(cid, deps), todo))
        with deps.session_factory() as db:
            todo = [cid for cid in todo if (r := qualification.latest_run(db, cid)) is not None
                    and r.status == ExecutionStatus.FAILED and _ai_busy(r.error_details)]
        if not todo:
            break
    with deps.session_factory() as db:
        if not db.scalar(select(func.count()).select_from(IcpAssessment).where(IcpAssessment.company_id.in_(ids))):
            error = db.scalar(select(WorkflowExecution.error_details).where(
                WorkflowExecution.company_id.in_(ids), WorkflowExecution.workflow_name == qualification.WORKFLOW_NAME)
                .order_by(WorkflowExecution.created_at.desc()).limit(1))
            raise _Stop(f"No company could be checked. {error or 'None of the websites could be read.'}")


def _ai_busy(error: str | None) -> bool:
    return (error or "").startswith(_AI_BUSY)


def _accept_cautious(db: Session, a: IcpAssessment) -> bool:
    """The score is above the bar, and the only objection is that the model asked for a second look (rule R5). That
    look happens when you review the draft, so the run goes on, and its choice is recorded under its own name.
    Contradictory evidence (rule R4) still needs you."""
    rules = (a.scoring_details or {}).get("rules_applied", [])
    if (a.qualification_status != QualificationStatus.NEEDS_REVIEW or
            (a.icp_score or 0) < get_settings().icp_qualified_threshold or
            not any(r.startswith("R5") for r in rules) or any(r.startswith("R4") for r in rules)):
        return False
    if db.scalar(select(HumanDecision.id).where(HumanDecision.assessment_id == a.id,
                                                HumanDecision.qualification_status.is_not(None)).limit(1)):
        return False  # you already decided
    decisions.record_decision(db, a.company_id, DecisionCreate(
        decision_type=DecisionType.QUALIFICATION_OVERRIDE, reviewer=ACTOR, assessment_id=a.id,
        qualification_status=QualificationStatus.QUALIFIED,
        comments=f"Score {a.icp_score} is above the bar. The AI asked for a second look, which is your review of the "
                 "draft."))
    return True


def ranked(db: Session, ids: list[uuid.UUID]) -> list[tuple[Company, IcpAssessment]]:
    """Every checked company of the run, best ICP score first."""
    newest: dict[uuid.UUID, IcpAssessment] = {}
    for a in db.scalars(select(IcpAssessment).where(IcpAssessment.company_id.in_(ids))
                        .order_by(IcpAssessment.assessed_at)):
        newest[a.company_id] = a
    names = {c.id: c for c in db.scalars(select(Company).where(Company.id.in_(ids)))}
    return sorted(((names[k], a) for k, a in newest.items()), key=lambda x: (-(x[1].icp_score or 0), x[0].name.lower()))


def _shortlist(run_id: uuid.UUID, ids: list[uuid.UUID], deps: Deps) -> None:
    """The best-fitting companies where a person to write to was found. One with an email address comes before one
    without; the next company down the list replaces one where nobody was found."""
    s = get_settings()
    with deps.session_factory() as db:
        if db.get(PipelineRun, run_id).shortlist:
            return
        order = [c.id for c, a in ranked(db, ids)
                 if contacts.effective_icp_status(db, c.id) == QualificationStatus.QUALIFIED.value
                 or _accept_cautious(db, a)][: s.run_max_contact_lookups]
    if not order:
        raise _Stop("None of these companies is a clear fit. Start a new run to look at other ones.")
    with_email: list[uuid.UUID] = []
    without: list[uuid.UUID] = []
    # All at once: someone is often missing at one of the best three, and a second round would double the wait.
    with ThreadPoolExecutor(len(order), thread_name_prefix="run-people") as pool:
        for cid, person in zip(order, pool.map(lambda c: _person(c, deps), order)):
            if person is not None:
                (with_email if person.email else without).append(cid)
    chosen = (with_email + without)[: s.run_shortlist_size]
    chosen.sort(key=order.index)
    if not chosen:
        raise _Stop("No decision-maker was found at the best-fitting companies. Start a new run to try others.")
    note = None
    if len(chosen) < s.run_shortlist_size:
        note = f"Only {len(chosen)} of the {s.run_shortlist_size} places could be filled."
    _save(deps, run_id, shortlist=[{"company_id": str(c), "draft_id": None} for c in chosen], note=note)


def _person(cid: uuid.UUID, deps: Deps):
    """Find the person to write to, and choose the best-ranked one (recorded as the automatic run's choice)."""
    with deps.session_factory() as db:
        rec = contacts.recommendation(db, cid)
        if rec.contact_discovery_status in ("not_started", "failed"):
            contacts.start(db, cid, runner=_Now(deps.session_factory), provider_factory=deps.provider_factory,
                           pool_factory=deps.pool_factory, hunter_factory=deps.hunter_factory,
                           adapters_factory=deps.adapters_factory)
            db.expire_all()
            rec = contacts.recommendation(db, cid)
        if rec.recommended_contact is not None and rec.recommended_by != "reviewer":
            decisions.record_decision(db, cid, DecisionCreate(
                decision_type=DecisionType.SELECT_CONTACT, reviewer=ACTOR, contact_id=rec.recommended_contact.contact_id,
                comments="Best-ranked person, chosen by the automatic run."))
        return rec.recommended_contact


def _drafts(run_id: uuid.UUID, deps: Deps) -> None:
    with deps.session_factory() as db:
        rows = [dict(r) for r in db.get(PipelineRun, run_id).shortlist]
        style.refresh(db, deps.provider_factory)  # new drafts start from everything learned so far
    saving = threading.Lock()

    def write(row: dict) -> str | None:
        """Write one draft; returns why it could not be written."""
        if row["draft_id"]:
            return None
        cid = uuid.UUID(row["company_id"])
        with deps.session_factory() as db:
            for attempt in range(AI_PASSES):
                if attempt:
                    deps.sleep(AI_PAUSE_S)
                run = outreach.start_drafting(db, cid, runner=_Now(deps.session_factory), contact_id=None,
                                              provider_factory=deps.provider_factory, requested_by=ACTOR,
                                              hunter_factory=deps.hunter_factory)
                if not _ai_busy(run.error_details):
                    break
            with saving:
                if run.result_id is None:
                    _save(deps, run_id, note=f"No draft for {db.get(Company, cid).name}: {run.error_details}")
                    return run.error_details or "Unknown reason."
                row["draft_id"] = str(run.result_id)
                _save(deps, run_id, shortlist=[dict(r) for r in rows])
        return None

    with ThreadPoolExecutor(3, thread_name_prefix="run-drafts") as pool:
        errors = [e for e in pool.map(write, rows) if e]
    if not any(r["draft_id"] for r in rows):
        raise _Stop(f"No draft could be written. {errors[-1] if errors else ''}".strip())
    if get_settings().outreach_email_drafts:
        _email_drafts(run_id, [uuid.UUID(r["draft_id"]) for r in rows if r["draft_id"]], deps)


def _email_drafts(run_id: uuid.UUID, draft_ids: list[uuid.UUID], deps: Deps) -> None:
    for draft_id in draft_ids:
        with deps.session_factory() as db:
            if db.scalar(select(DraftPreview.id).where(DraftPreview.draft_id == draft_id,
                                                       DraftPreview.status == "sent").limit(1)):
                continue
            try:
                error = draft_review.send_preview(db, draft_id, sender_factory=deps.sender_factory).error
            except AppError as exc:  # the drafts are still on the website
                error = exc.message
            if error:
                _save(deps, run_id, note=f"The drafts could not be emailed to you: {error}")


def write_in_my_style(db: Session, draft_id: uuid.UUID, deps: Deps) -> None:
    """Replace a draft nobody has touched with a new one that follows the style learned since it was written."""
    run, old = latest(db), db.get(OutreachDraft, draft_id)
    row = next((x for x in (run.shortlist if run else []) if x["draft_id"] == str(draft_id)), None)
    if old is None or row is None:
        raise NotFoundError("This draft is not in the latest run.")
    if run.status == RunStatus.RUNNING.value or not _can_restyle(old, outreach._current(db, old).version_number,
                                                                style.rules(db)):
        raise ConflictError("Only a waiting draft you have not changed can be written again in your style.")
    run_id, company_id = run.id, old.company_id
    made = outreach.start_drafting(db, company_id, runner=_Now(deps.session_factory), contact_id=None,
                                   provider_factory=deps.provider_factory, requested_by=ACTOR,
                                   hunter_factory=deps.hunter_factory)
    if made.result_id is None:
        raise RestyleFailedError(made.error_details or "The new draft could not be written. Try again.")
    db.expire_all()
    run, old = db.get(PipelineRun, run_id), db.get(OutreachDraft, draft_id)
    run.shortlist = [{**x, "draft_id": str(made.result_id)} if x["draft_id"] == str(draft_id) else x
                     for x in run.shortlist]
    # Closed, but not recorded as a rejection: that would teach the agent something I never said.
    outreach._event(db, old, OutreachEventType.REJECTED, ACTOR, to=OutreachStatus.REJECTED.value,
                    comment="Replaced by a draft in your style.")
    db.commit()


def _can_restyle(d: OutreachDraft, version: int, rules: list[str]) -> bool:
    return bool(rules) and version == 0 and d.status == OutreachStatus.AWAITING_REVIEW.value \
        and (d.generation_details or {}).get("style_rules") != rules


# ============================================================================ read


def _history(db: Session, draft_id: uuid.UUID) -> list[dict]:
    """What was asked for and what was changed on a draft, newest first. An approval is not a change."""
    notes = db.scalars(select(DraftFeedback).where(DraftFeedback.draft_id == draft_id,
                                                   DraftFeedback.action != FeedbackAction.APPROVE.value))
    edits = db.scalars(select(OutreachDraftVersion).where(OutreachDraftVersion.draft_id == draft_id))
    return sorted([*({"kind": "asked", "text": n.message, "at": n.created_at} for n in notes),
                   *({"kind": "rewritten" if v.edited_by == draft_review.REVISER else "edited", "text": None,
                      "at": v.created_at} for v in edits)],
                  key=lambda x: x["at"], reverse=True)


def _top(db: Session, c: Company, a: IcpAssessment | None, draft_id: str | None, rules: list[str], *,
         restyle: bool) -> dict:
    """One chosen company: its score, the person and the email as they stand now."""
    item = {"company_id": c.id, "name": c.name, "domain": c.domain, "score": a.icp_score if a else None,
            "why": a.explanation if a else None, "draft_id": draft_id, "contact_name": None,
            "contact_title": None, "email": None, "draft_status": None, "version": 0, "subject": None,
            "body": None, "previews": 0, "last_feedback": None, "disagreement": None, "times_changed": 0,
            "history": [], "in_my_style": False, "can_restyle": False, "proof": []}
    d = db.get(OutreachDraft, uuid.UUID(draft_id)) if draft_id else None
    if d is not None:
        current = outreach._current(db, d)
        fb = db.scalar(select(DraftFeedback).where(DraftFeedback.draft_id == d.id)
                       .order_by(DraftFeedback.created_at.desc()).limit(1))
        disagreement, times = draft_review.disagreement(db, d.id)
        item.update(
            disagreement=disagreement, times_changed=times, history=_history(db, d.id),
            proof=proof.of(d.generation_details, current.body, d.recipient_name),
            in_my_style=bool((d.generation_details or {}).get("style_rules")),
            can_restyle=restyle and _can_restyle(d, current.version_number, rules),
            contact_name=d.recipient_name, contact_title=d.recipient_title, email=d.recipient_email,
            draft_status=d.status, version=current.version_number, subject=current.subject, body=current.body,
            previews=db.scalar(select(func.count()).select_from(DraftPreview).where(
                DraftPreview.draft_id == d.id, DraftPreview.status == "sent")),
            last_feedback=None if fb is None else {"action": fb.action, "message": fb.message,
                                                   "result": fb.result, "channel": fb.channel,
                                                   "at": fb.created_at})
    else:
        person = contacts.recommendation(db, c.id).recommended_contact
        if person is not None:
            item.update(contact_name=person.full_name, contact_title=person.job_title, email=person.email)
    return item


_seen: dict[str | None, tuple[tuple, dict]] = {}  # draft id -> (what it looked like, what the page shows)


def _earlier(db: Session, run: PipelineRun, rules: list[str]) -> list[dict]:
    """The top companies of earlier searches, newest search first. A new search adds to them, it never replaces them."""
    rows: dict[uuid.UUID, str | None] = {}
    now = {row["company_id"] for row in run.shortlist}
    for shortlist in db.scalars(select(PipelineRun.shortlist).where(PipelineRun.id != run.id)
                                .order_by(PipelineRun.created_at.desc())):
        for row in shortlist or []:
            if row["company_id"] not in now:
                rows.setdefault(uuid.UUID(row["company_id"]), row["draft_id"])
    ids = list(rows)[:MAX_EARLIER]
    if not ids:
        return []
    found = {c.id: (c, a) for c, a in ranked(db, ids)}
    restyle = run.status != RunStatus.RUNNING.value
    # The page asks every few seconds: an email is read again only after something about it changed.
    count = lambda model: select(func.count()).select_from(model).where(  # noqa: E731
        model.draft_id == OutreachDraft.id).correlate(OutreachDraft).scalar_subquery()
    marks = {str(m[0]): tuple(m[1:]) for m in db.execute(select(
        OutreachDraft.id, OutreachDraft.status, count(OutreachDraftVersion), count(DraftFeedback),
        select(func.count()).where(DraftPreview.draft_id == OutreachDraft.id, DraftPreview.status == "sent")
        .correlate(OutreachDraft).scalar_subquery()).where(OutreachDraft.id.in_([d for d in rows.values() if d])))}
    out = []
    for i in ids:
        if i not in found:
            continue
        c, a = found[i]
        mark = (marks.get(rows[i]), c.name, a.id, tuple(rules), restyle)
        if mark[0] is None or _seen.get(rows[i], (None,))[0] != mark:
            _seen[rows[i]] = (mark, _top(db, c, a, rows[i], rules, restyle=restyle))
        out.append(_seen[rows[i]][1])
    return out


def out(db: Session, run: PipelineRun | None) -> dict | None:
    if run is None:
        return None
    ids = [uuid.UUID(x) for x in run.company_ids]
    companies = {c.id: c for c in db.scalars(select(Company).where(Company.id.in_(ids)))} if ids else {}
    order = ranked(db, ids) if ids else []
    scored = {c.id: a for c, a in order}
    read = _read_ids(db, ids)
    unscored = [companies[i] for i in ids if i in companies and i not in scored]
    guide = style.current(db)
    rules = list(guide.rules) if guide else []
    top = []
    for row in run.shortlist:
        cid = uuid.UUID(row["company_id"])
        if (c := companies.get(cid)) is not None:
            top.append(_top(db, c, scored.get(cid), row["draft_id"], rules,
                            restyle=run.status != RunStatus.RUNNING.value))
    s = get_settings()
    # Spare companies are read too while the run is going; the page counts up to the number asked for.
    shown = s.run_company_count if run.status == RunStatus.RUNNING.value else len(ids)
    return {
        "id": run.id, "status": run.status, "step": run.step, "error": run.error, "notes": run.notes,
        "started_at": run.created_at, "completed_at": run.completed_at, "target": s.run_company_count,
        "found": min(len(ids), shown), "read": min(len(read), shown), "checked": min(len(scored), shown),
        "style": {"rules": rules, "learned_from": guide.learned_from, "updated_at": guide.created_at} if guide else None,
        "earlier": _earlier(db, run, rules),
        "all_sent": bool(top) and all(t["draft_status"] == OutreachStatus.SENT for t in top),
        "company_email_set": bool(s.company_email) or s.outreach_send_mode != "test_only",
        "companies": [{"company_id": c.id, "name": c.name, "domain": c.domain, "score": a.icp_score,
                       "status": a.qualification_status, "read": True} for c, a in order]
        + [{"company_id": c.id, "name": c.name, "domain": c.domain, "score": None, "status": None,
            "read": c.id in read} for c in unscored],
        "top": top}
