"""Feedback loop: make the next cold email better every time one is sent or rejected.

    Act ─► Signal ─► Capture ─► Store ─► Retrieve ─► Apply ─┐
     ▲                                                       │
     └───────────────────────────────────────────────────────┘

* Act      — Gemini drafts the email (generate.py).
* Signal   — the delta between Gemini's draft and what the Growth Lead sent: 100 − quality-v2 score
             (0 = sent as written, 100 = rejected or fully rewritten).
* Capture  — which parts changed: the hook (opening), the angle (problem + value proposition), the CTA,
             the subject and the length, with the text before and after. Deterministic, using the same
             section rules (sections-v1) as the disagreement score.
* Store    — one append-only `outreach_learnings` row per decision, with an ICP snapshot of the company
             and the recipient taken at that moment.
* Retrieve — past learnings ranked by how closely their ICP matches the company being drafted for.
* Apply    — the top learnings go into the drafting prompt (generate.py, prompt.py).

Nothing here calls a model, so the same decisions always produce the same learnings.
"""

from __future__ import annotations

import re
import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Company, OutreachDraft, OutreachLearning, OutreachSend
from app.models.enums import LearningDecision
from app.outreach import diff, quality, scoring, sections
from app.outreach.insights import persona
from app.outreach.markers import TEST_PROVIDER

METHOD_VERSION = "capture-v1"

# The parts of an email the loop learns about, and the sections (sections-v1) each one is made of.
PARTS: tuple[tuple[str, str, tuple[str, ...]], ...] = (
    ("hook", "Hook (opening)", ("opening",)),
    ("angle", "Angle (problem and pitch)", ("problem", "value_proposition")),
    ("cta", "Call to action", ("cta",)),
)
PART_LABELS = {k: label for k, label, _ in PARTS} | {"subject": "Subject line", "length": "Length"}
LENGTH_CHANGE = 0.2  # a body more than 20% shorter or longer counts as a length decision

ICP_FIELDS = ("industry", "company_size", "geographic_market", "funding_stage", "business_model", "persona")


# ============================================================================ Capture


def _norm(value: str | None) -> str | None:
    """Comparable form of an ICP value: lower case, no 'Headquarters:'-style prefix, single spaces."""
    if not value:
        return None
    value = re.sub(r"^\s*[A-Za-z ]{2,20}:\s*", "", str(value))
    value = " ".join(value.lower().split())
    return value or None


def icp_snapshot(company: Company | None, recipient_title: str | None, recipient_email: str | None) -> dict:
    snap = {k: _norm(getattr(company, k, None)) for k in ICP_FIELDS if k != "persona"}
    snap["persona"] = persona(recipient_title, recipient_email)
    return snap


def _strip_greeting(text: str) -> str:
    """The greeting names the recipient, so it is not part of the hook a reviewer chose."""
    return re.sub(r"^(hi|hello|hey|dear)\b[^,.!?\n]{0,30}[,!.]\s*", "", text, flags=re.I).strip()


def capture(ai_subject: str, ai_body: str, sent_subject: str, sent_body: str) -> list[dict]:
    """What the Growth Lead changed, part by part. Unchanged parts are left out."""
    before, after = sections.section_texts(ai_body), sections.section_texts(sent_body)
    out: list[dict] = []
    for key, label, secs in PARTS:
        a = " ".join(before[s] for s in secs if before[s]).strip()
        b = " ".join(after[s] for s in secs if after[s]).strip()
        if key == "hook":
            a, b = _strip_greeting(a), _strip_greeting(b)
        change = scoring._section_change(a, b)
        if change is None or change[1] == "unchanged":
            continue
        row = {"part": key, "label": label, "change": change[1], "amount": round(change[0], 3),
               "before": a or None, "after": b or None}
        if key == "cta" and a and b and scoring._ask_signature(a) != scoring._ask_signature(b):
            row["ask_changed"] = True
        out.append(row)
    if (ai_subject or "").strip() != (sent_subject or "").strip():
        out.append({"part": "subject", "label": PART_LABELS["subject"], "change": "rewritten"
                    if diff.similarity(ai_subject, sent_subject) < 0.5 else "modified",
                    "amount": round(1 - diff.similarity(ai_subject, sent_subject), 3),
                    "before": ai_subject, "after": sent_subject})
    wa, wb = len(diff.words(ai_body)), len(diff.words(sent_body))
    if wa and abs(wb - wa) / wa > LENGTH_CHANGE:
        out.append({"part": "length", "label": PART_LABELS["length"],
                    "change": "shortened" if wb < wa else "lengthened", "amount": round(abs(wb - wa) / wa, 3),
                    "before": f"{wa} words", "after": f"{wb} words"})
    return out


# ============================================================================ Store


def record_send(db: Session, draft: OutreachDraft, send: OutreachSend) -> OutreachLearning | None:
    """Called after a successful send (each review round). Hand-written test drafts teach nothing about
    Gemini, so they are not stored."""
    if draft.provider == TEST_PROVIDER:
        return None
    value, _rows, _w = quality.score(draft.original_subject, draft.original_body, send.subject, send.body,
                                     _weights())
    changes = capture(draft.original_subject, draft.original_body, send.subject, send.body)
    decision = LearningDecision.EDITED if send.version_id and changes else LearningDecision.SENT_AS_WRITTEN
    row = OutreachLearning(
        draft_id=draft.id, send_id=send.id, company_id=draft.company_id, decision=decision.value,
        delta_score=100 - value, icp=icp_snapshot(db.get(Company, draft.company_id), draft.recipient_title,
                                                   draft.recipient_email),
        before={"subject": draft.original_subject, "body": draft.original_body},
        after={"subject": send.subject, "body": send.body}, changes=changes, is_test=send.is_test,
        method_version=METHOD_VERSION)
    db.add(row)
    return row


def record_rejection(db: Session, draft: OutreachDraft, reason: str) -> OutreachLearning | None:
    if draft.provider == TEST_PROVIDER:
        return None
    row = OutreachLearning(
        draft_id=draft.id, send_id=None, company_id=draft.company_id, decision=LearningDecision.REJECTED.value,
        delta_score=100, icp=icp_snapshot(db.get(Company, draft.company_id), draft.recipient_title,
                                          draft.recipient_email),
        before={"subject": draft.original_subject, "body": draft.original_body}, after=None, changes=[],
        reason=reason, method_version=METHOD_VERSION)
    db.add(row)
    return row


def _weights() -> dict[str, float]:
    from app.core.config import get_settings
    return get_settings().outreach_quality_weights


# ============================================================================ Retrieve


def matched_fields(target: dict, candidate: dict) -> list[str]:
    """ICP fields both sides know and agree on (shown to the reviewer as the reason a learning was picked)."""
    return [k for k in ICP_FIELDS if target.get(k) and target.get(k) == candidate.get(k)]


def relevance(target: dict, candidate: dict) -> float:
    """How relevant a past learning is to the company being drafted for, from 0 (unrelated) to 1.

    Both arguments are ICP snapshots with the keys in ICP_FIELDS: industry, company_size, geographic_market,
    funding_stage, business_model, persona. Values are normalised strings, or None when unknown.
    """
    # TODO(human): score the match between `target` and `candidate`.
    raise NotImplementedError


def _relevance(target: dict, candidate: dict) -> float:
    """`relevance`, or until it is written the share of the target's known ICP fields that match, so that
    drafting works after the first sent email."""
    try:
        return relevance(target, candidate)
    except NotImplementedError:
        known = [k for k in ICP_FIELDS if target.get(k)]
        return len(matched_fields(target, candidate)) / len(known) if known else 0.0


def _latest_per_draft(db: Session, exclude_company_id: uuid.UUID | None) -> list[OutreachLearning]:
    """Only a draft's latest decision counts: later review rounds supersede earlier ones."""
    q = select(OutreachLearning).order_by(OutreachLearning.created_at.desc())
    if exclude_company_id is not None:
        q = q.where(OutreachLearning.company_id != exclude_company_id)
    seen: set[uuid.UUID] = set()
    out = []
    for row in db.scalars(q.limit(500)):
        if row.draft_id not in seen:
            seen.add(row.draft_id)
            out.append(row)
    return out


def retrieve(db: Session, target_icp: dict, *, exclude_company_id: uuid.UUID | None, limit: int) -> list[dict]:
    """The `limit` most relevant learnings for this ICP. Ties go to the more informative decision (larger
    delta), then the more recent one. A draft sent as written is kept: it shows what already works."""
    if limit <= 0:
        return []
    ranked = []
    for row in _latest_per_draft(db, exclude_company_id):
        r = max(0.0, min(1.0, float(_relevance(target_icp, row.icp))))
        ranked.append((r, row.delta_score, row.created_at, row))
    ranked.sort(key=lambda t: (t[0], t[1], t[2]), reverse=True)
    return [{"learning": row, "relevance": round(r, 3), "matched": matched_fields(target_icp, row.icp)}
            for r, _d, _c, row in ranked[:limit]]


# ============================================================================ Apply


def _trim(text: str | None, limit: int = 600) -> str | None:
    text = (text or "").strip()
    return text if len(text) <= limit else text[: limit - 1] + "…"


def for_prompt(picked: list[dict]) -> list[dict]:
    """What Gemini sees: the decision, why it was picked, and the captured changes. Company names are left
    out, so facts about another company are less likely to leak into this email."""
    out = []
    for p in picked:
        row: OutreachLearning = p["learning"]
        item = {"decision": row.decision, "same_icp_on": p["matched"], "delta_score": row.delta_score}
        if row.decision == LearningDecision.REJECTED.value:
            item["rejected_draft_subject"] = row.before["subject"]
            item["rejection_reason"] = row.reason
        elif row.decision == LearningDecision.SENT_AS_WRITTEN.value:
            item["sent_unchanged_subject"] = row.before["subject"]
            item["sent_unchanged_body"] = _trim(row.before["body"])
        else:
            item["what_changed"] = [{"part": c["part"], "change": c["change"],
                                     "gemini_wrote": _trim(c["before"], 300), "growth_lead_sent": _trim(c["after"], 300),
                                     **({"ask_changed": True} if c.get("ask_changed") else {})}
                                    for c in row.changes]
            item["sent_body"] = _trim(row.after["body"])
        out.append(item)
    return out


def used_summary(db: Session, picked: list[dict]) -> list[dict]:
    """Stored on the new draft, so the reviewer can see which learnings shaped it."""
    out = []
    for p in picked:
        row: OutreachLearning = p["learning"]
        company = db.get(Company, row.company_id)
        out.append({"learning_id": str(row.id), "draft_id": str(row.draft_id), "decision": row.decision,
                    "company": company.name if company else None, "relevance": p["relevance"],
                    "matched": p["matched"], "parts": [c["part"] for c in row.changes]})
    return out
