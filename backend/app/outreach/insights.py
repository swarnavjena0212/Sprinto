"""Outreach insights: disagreement by week and kind of person, and the history of sent emails.

Disagreement of a finished draft (deterministic):
* sent exactly as Gemini wrote it -> 0
* edited, then sent             -> the stored disagreement score of the version that was sent (disagreement-v1)
* rejected                      -> 100
A (week, kind of person) row shows its mean only once it has MIN_EMAILS finished drafts, so one email does not
read as a trend. The week is the ISO week (Monday) of the decision.
"""

from __future__ import annotations

import re
from datetime import timedelta

from sqlalchemy import select

from app.outreach.markers import TEST_PROVIDER
from sqlalchemy.orm import Session

from app.models import (
    Company,
    DisagreementScore,
    EmailQualityScore,
    OutreachDraft,
    OutreachEvent,
    OutreachSend,
)
from app.models.enums import OutreachEventType, OutreachStatus, QualityScoreStatus, SendStatus
from app.outreach import quality

MIN_EMAILS = 3

_GENERIC_INBOX = re.compile(
    r"^(info|hello|hi|team|contact|contactus|support|help|sales|security|compliance|privacy|legal|admin|office|"
    r"partners?|press|media|careers|jobs|hr|founders|ops|operations|billing|accounts?|enquiries|inquiries)$", re.I)
PERSONAS: tuple[tuple[str, re.Pattern], ...] = (
    ("CEO or founder", re.compile(r"\b(ceo|chief executive|founder|co-?founder|owner|president|managing director)\b",
                                  re.I)),
    ("Security or compliance lead", re.compile(r"\b(ciso|cso|security|compliance|grc|risk|privacy|trust|audit)\b",
                                               re.I)),
    ("Engineering or IT lead", re.compile(r"\b(cto|cio|engineering|engineer|devops|infrastructure|platform|it|"
                                          r"technology|technical)\b", re.I)),
    ("Operations or finance lead", re.compile(r"\b(coo|cfo|operations|finance|financial|revops)\b", re.I)),
)


def persona(title: str | None, email: str | None) -> str:
    """Kind of person, by fixed rules on the recipient's title and address (same rules for every draft)."""
    local = (email or "").split("@", 1)[0]
    if local and _GENERIC_INBOX.match(local):
        return "Team inbox"
    for label, rx in PERSONAS:
        if title and rx.search(title):
            return label
    return "Other"


def _monday(dt) -> str:
    d = dt.date()
    return (d - timedelta(days=d.weekday())).isoformat()


def build(db: Session) -> dict:
    # Test drafts are hand-written templates, so they say nothing about how far you disagree with Gemini.
    drafts = db.scalars(select(OutreachDraft).where(OutreachDraft.status.in_(
        [OutreachStatus.SENT.value, OutreachStatus.REJECTED.value]), OutreachDraft.provider != TEST_PROVIDER)).all()
    ids = [d.id for d in drafts]
    # Ordered so the latest review round of each draft wins.
    sends = {s.draft_id: s for s in db.scalars(select(OutreachSend).where(
        OutreachSend.draft_id.in_(ids), OutreachSend.status == SendStatus.SENT.value)
        .order_by(OutreachSend.attempted_at))} if ids else {}
    rejected_at = {}
    if ids:
        for ev in db.scalars(select(OutreachEvent).where(
                OutreachEvent.draft_id.in_(ids), OutreachEvent.event_type == OutreachEventType.REJECTED.value)
                .order_by(OutreachEvent.seq)):
            rejected_at[ev.draft_id] = ev.created_at
    version_ids = [s.version_id for s in sends.values() if s.version_id]
    dscore = {}
    if version_ids:
        for sc in db.scalars(select(DisagreementScore).where(DisagreementScore.version_id.in_(version_ids))
                             .order_by(DisagreementScore.computed_at)):
            dscore[sc.version_id] = sc.score
    send_ids = [s.id for s in sends.values()]
    qscore = {}
    if send_ids:
        for q in db.scalars(select(EmailQualityScore).where(EmailQualityScore.send_id.in_(send_ids))
                            .order_by(EmailQualityScore.created_at)):
            qscore[q.send_id] = q
    companies = {c.id: c for c in db.scalars(select(Company).where(
        Company.id.in_({d.company_id for d in drafts})))} if drafts else {}

    groups: dict[tuple[str, str], list[tuple[int, bool]]] = {}
    history = []
    for d in drafts:
        who = persona(d.recipient_title, d.recipient_email)
        sent = sends.get(d.id)
        if d.status == OutreachStatus.SENT.value and sent is not None:
            value = dscore.get(sent.version_id, 0) if sent.version_id else 0
            when, was_rejected = sent.attempted_at, False
            q = qscore.get(sent.id)
            history.append({
                "draft_id": d.id, "send_id": sent.id, "subject": sent.subject, "company_id": d.company_id,
                "company_name": companies[d.company_id].name, "persona": who,
                "what_you_did": "Sent as written" if sent.version_id is None else "Edited, then sent",
                "sent_to": sent.to_email, "is_test": sent.is_test, "sent_at": sent.attempted_at,
                "disagreement": value,
                "quality_score": q.score if q and q.status == QualityScoreStatus.SCORED.value else None,
                "quality_status": q.status if q else "pending"})
        elif d.status == OutreachStatus.REJECTED.value and d.id in rejected_at:
            value, when, was_rejected = 100, rejected_at[d.id], True
        else:
            continue
        groups.setdefault((_monday(when), who), []).append((value, was_rejected))

    weekly = []
    for (week, who), vals in sorted(groups.items(), key=lambda kv: (kv[0][0], kv[0][1]), reverse=True):
        n = len(vals)
        weekly.append({"week_of": week, "persona": who, "emails": n,
                       "sent": sum(1 for _, r in vals if not r), "rejected": sum(1 for _, r in vals if r),
                       "disagreement": round(sum(v for v, _ in vals) / n, 1) if n >= MIN_EMAILS else None,
                       "needs": max(0, MIN_EMAILS - n)})
    history.sort(key=lambda h: h["sent_at"])
    for i, h in enumerate(history, start=1):
        h["number"] = i
    scored = [h["quality_score"] for h in history if h["quality_score"] is not None]
    return {"min_emails": MIN_EMAILS, "weekly": weekly, "emails": list(reversed(history)),
            "first_score": scored[0] if scored else None, "latest_score": scored[-1] if scored else None,
            "best_score": max(scored) if scored else None,
            "rubric": [{"key": c.key, "label": c.label, "asks": c.asks} for c in quality.CRITERIA],
            "quality_method": quality.METHOD_VERSION}
