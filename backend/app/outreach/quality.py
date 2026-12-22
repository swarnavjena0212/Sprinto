"""Quality score of a sent email (method `quality-v2`, 0–100, deterministic).

Measured from how much the Growth Lead had to change Gemini's draft before sending it:

1. Magnitude of change — share of the wording (subject + body) that differs from the AI draft.
   Major changes are a penalty; few changes are a positive sign.
      points = weight × 100 × similarity            (similarity = 1 − changed share, difflib on words)
2. Number of changes — separate edits (insertions, deletions, replacements) in subject and body.
   Few changes are a positive sign; many are a red flag.
      points = weight × 100 × e^(−n / 6)

score = sum of the points. Sent exactly as written → 100. Rejected drafts are not scored (they count as
100 disagreement instead). Weights come from OUTREACH_QUALITY_WEIGHT_* and are stored with every score,
so changing them never rewrites a past score.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from app.outreach import diff
from app.outreach.scoring import CHANGE_COUNT_SCALE, _magnitude_label

METHOD_VERSION = "quality-v2"


@dataclass(frozen=True)
class Criterion:
    key: str
    label: str
    asks: str


CRITERIA: tuple[Criterion, ...] = (
    Criterion("magnitude", "Magnitude of change",
              "How much of the wording you changed. Major changes are a penalty; few changes are a positive sign."),
    Criterion("changes", "Number of changes",
              "How many separate edits you made. Few are a positive sign; many are a red flag."),
)


def normalise(weights: dict[str, float]) -> dict[str, float]:
    total = sum(max(0.0, weights.get(c.key, 0.0)) for c in CRITERIA)
    if total <= 0:
        return {c.key: 1 / len(CRITERIA) for c in CRITERIA}
    return {c.key: max(0.0, weights.get(c.key, 0.0)) / total for c in CRITERIA}


def _changes_note(n: int) -> str:
    if n == 0:
        return "No changes — a positive sign."
    if n <= 2:
        return "Few changes — a positive sign."
    if n <= 6:
        return "Several changes."
    return "Many changes — a red flag."


def comparison(ai_subject: str, ai_body: str, sent_subject: str, sent_body: str) -> dict:
    """The text before, the text sent, and the word-level changes between them — stored with each score."""
    body = diff.count_changes(ai_body, sent_body)
    subj = diff.count_changes(ai_subject, sent_subject)
    return {
        "before": {"subject": ai_subject, "body": ai_body},
        "after": {"subject": sent_subject, "body": sent_body},
        "changes": {"subject": diff.word_diff(ai_subject, sent_subject), "body": diff.word_diff(ai_body, sent_body)},
        "summary": {"changes": body.total + subj.total, "words_added": body.words_added + subj.words_added,
                    "words_removed": body.words_removed + subj.words_removed,
                    "unchanged": body.total + subj.total == 0},
    }


def score(ai_subject: str, ai_body: str, sent_subject: str, sent_body: str,
          weights: dict[str, float]) -> tuple[int, list[dict], dict[str, float]]:
    """Returns (score 0–100, criteria rows, normalised weights)."""
    w = normalise(weights)
    whole = diff.count_changes(f"{ai_subject}\n\n{ai_body}", f"{sent_subject}\n\n{sent_body}")
    body = diff.count_changes(ai_body, sent_body)
    subj = diff.count_changes(ai_subject, sent_subject)
    changed = 1.0 - whole.ratio
    n = body.total + subj.total

    mag_max, chg_max = 100 * w["magnitude"], 100 * w["changes"]
    mag_pts = mag_max * whole.ratio
    chg_pts = chg_max * math.exp(-n / CHANGE_COUNT_SCALE)
    pct = round(changed * 100)
    mag_reason = ("You sent Gemini's wording unchanged — a positive sign." if n == 0 else
                  f"You changed {pct}% of the wording ({_magnitude_label(1.0 - body.ratio).lower()})"
                  + (" — a penalty." if changed >= 0.2 else " — a light touch."))
    chg_reason = (_changes_note(n) if n == 0 else
                  f"{n} separate change{'s' if n != 1 else ''} ({body.total} in the body, {subj.total} in the "
                  f"subject). {_changes_note(n)}")
    rows = [
        {"key": "magnitude", "label": CRITERIA[0].label, "points": round(mag_pts), "max_points": round(mag_max),
         "graded_by": "measured", "reason": mag_reason, "weight": round(w["magnitude"], 4),
         "details": {"similarity": round(whole.ratio, 4), "changed_share": round(changed, 4),
                     "words_added": whole.words_added, "words_removed": whole.words_removed}},
        {"key": "changes", "label": CRITERIA[1].label, "points": round(chg_pts), "max_points": round(chg_max),
         "graded_by": "measured", "reason": chg_reason, "weight": round(w["changes"], 4),
         "details": {"total": n, "body": body.total, "subject": subj.total, "scale": CHANGE_COUNT_SCALE}},
    ]
    return min(100, max(0, round(mag_pts + chg_pts))), rows, w
