"""Deterministic disagreement score: how much human intervention turned the AI draft into the human version.

No model is involved. Every parameter is computed from the two texts with fixed formulas (documented in
`PARAMETERS` and docs/OUTREACH_REVIEW.md), produces 0–100, and contributes `weight × value` to a weighted
mean. The method version and the weights are stored with every score, so changing either later never
rewrites a historical score.

A high score means the reviewer changed a lot. It does not, on its own, mean the AI draft was bad: the
reviewer may have changed the strategy, added context the AI never had, or simply preferred their own voice.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass

from app.outreach import diff
from app.outreach.sections import RULES_VERSION, SECTION_LABELS, SECTIONS, section_order, section_texts

METHODOLOGY_VERSION = "disagreement-v1"

DEFAULT_WEIGHTS: dict[str, float] = {
    "magnitude": 0.30,
    "change_count": 0.15,
    "semantic": 0.25,
    "structural": 0.20,
    "subject": 0.10,
}

PARAMETERS = {
    "magnitude": {
        "label": "Magnitude of changes",
        "method": "(1 − word-level similarity of the bodies) × 100. Similarity is difflib's ratio: "
                  "2 × matching words ÷ words in both versions.",
    },
    "change_count": {
        "label": "Number of changes",
        "method": "n = insertions + deletions + replacements in the body + the same in the subject. "
                  "Score = 100 × (1 − e^(−n/6)): 1 change ≈ 15, 3 ≈ 39, 6 ≈ 63, 12 ≈ 86.",
    },
    "semantic": {
        "label": "Semantic changes",
        "method": "60% × share of intent checks that fired (opening approach, problem statement, value "
                  "proposition, call to action, overall strategy) + 40% × content-vocabulary distance "
                  "(1 − Jaccard overlap of content words). A deterministic proxy for meaning, not an "
                  "understanding of it.",
    },
    "structural": {
        "label": "Structural changes",
        "method": "Each of the six sections (opening, problem, value proposition, context, CTA, closing) "
                  "present in either version scores its change (1 − similarity; 1 if added or removed). "
                  "80% × mean section change + 20% × reordering (1 if the section order changed, else the "
                  "share of sentences that moved).",
    },
    "subject": {
        "label": "Subject-line changes",
        "method": "(1 − word-level similarity of the subjects) × 100; 0 when unchanged.",
    },
}

CHANGE_COUNT_SCALE = 6.0
REWRITE_THRESHOLD = 0.6  # a section changed by at least this much counts as rewritten

LEVELS = [  # (upper bound inclusive, key, label, explanation)
    (0, "none", "No intervention", "The draft was approved exactly as the AI wrote it."),
    (20, "light", "Light intervention", "A few wording changes; the AI draft was largely kept."),
    (45, "moderate", "Moderate intervention", "Several sentences were changed; the structure was mostly kept."),
    (70, "substantial", "Substantial intervention", "Large parts were rewritten or restructured."),
    (100, "heavy", "Heavy intervention", "The email was substantially rewritten by the reviewer."),
]

INTERPRETATION = ("The disagreement score measures how much human intervention was needed to turn the AI draft "
                  "into this version. A high score does not by itself mean the AI performed poorly — the "
                  "reviewer may have changed strategy, added context the AI did not have, or preferred their "
                  "own voice. A low score means the AI draft needed relatively few modifications.")

_STOP = set("""a an the and or but if then so of to in on at by for with from as is are was were be been being it its
this that these those i you we they he she our your their my me us them his her do does did have has had not no
can could would should will just also very really about into over than which who what when where how there here
hi hello hey dear best thanks regards cheers""".split())


def validate_weights(weights: dict[str, float]) -> dict[str, float]:
    unknown = set(weights) - set(DEFAULT_WEIGHTS)
    if unknown:
        raise ValueError(f"Unknown disagreement weight(s): {', '.join(sorted(unknown))}")
    merged = {**DEFAULT_WEIGHTS, **weights}
    if any(v < 0 for v in merged.values()) or sum(merged.values()) <= 0:
        raise ValueError("Disagreement weights must be non-negative and not all zero.")
    return merged


def level_for(score: int) -> dict:
    for upper, key, label, text in LEVELS:
        if score <= upper:
            return {"key": key, "label": label, "explanation": text}
    raise AssertionError(score)


def _content_words(text: str) -> set[str]:
    return {w.lower() for w in re.findall(r"[A-Za-z][A-Za-z0-9'’-]+", text or "")
            if len(w) >= 3 and w.lower() not in _STOP}


def _section_change(a: str, b: str) -> tuple[float, str] | None:
    if not a and not b:
        return None
    if not a:
        return 1.0, "added"
    if not b:
        return 1.0, "removed"
    change = 1.0 - diff.similarity(a, b)
    if change == 0:
        return 0.0, "unchanged"
    if change < 0.25:
        return change, "lightly edited"
    if change < REWRITE_THRESHOLD:
        return change, "modified"
    return change, "rewritten"


def _ask_signature(cta: str) -> tuple:
    """What the call to action asks for: meeting length and kind of ask."""
    minutes = tuple(sorted(re.findall(r"(\d+)[- ]?(?:min|minute)", cta, re.I)))
    kinds = []
    for key, pat in (("call", r"\b(call|chat|meeting|meet|talk)\b"), ("reply", r"\b(reply|let me know)\b"),
                     ("resource", r"\b(send|share|guide|checklist|case study)\b"), ("demo", r"\bdemo\b")):
        if re.search(pat, cta, re.I):
            kinds.append(key)
    return minutes, tuple(kinds)


def _magnitude_label(change: float) -> str:
    if change == 0:
        return "No change"
    if change < 0.05:
        return "Minor wording correction"
    if change < 0.2:
        return "Sentence-level edits"
    if change < 0.45:
        return "Paragraph-level rewrite"
    return "Substantially rewritten"


@dataclass(frozen=True)
class ScoreResult:
    score: int
    level: dict
    methodology_version: str
    weights: dict[str, float]
    breakdown: dict


def score(original_subject: str, original_body: str, edited_subject: str, edited_body: str,
          weights: dict[str, float] | None = None) -> ScoreResult:
    w = validate_weights(weights or {})
    body_counts = diff.count_changes(original_body, edited_body)
    subject_counts = diff.count_changes(original_subject, edited_subject)
    align = diff.sentence_alignment(original_body, edited_body)

    # 1. Magnitude
    magnitude_change = 1.0 - body_counts.ratio
    magnitude = 100.0 * magnitude_change

    # 2. Number of changes
    n_changes = body_counts.total + subject_counts.total
    change_count = 100.0 * (1.0 - math.exp(-n_changes / CHANGE_COUNT_SCALE))

    # 4. Structural (computed before semantic, which reuses the per-section changes)
    sa, sb = section_texts(original_body), section_texts(edited_body)
    sections = []
    for key in SECTIONS:
        res = _section_change(sa[key], sb[key])
        if res is None:
            continue
        sections.append({"key": key, "label": SECTION_LABELS[key], "change": round(res[0], 3), "status": res[1],
                         "original": sa[key], "edited": sb[key]})
    by_key = {s["key"]: s for s in sections}
    order_a, order_b = section_order(original_body), section_order(edited_body)
    common = [k for k in order_a if k in order_b]
    order_changed = common != [k for k in order_b if k in order_a]
    matched = sum(align["counts"][k] for k in ("unchanged", "modified", "rewritten"))
    moved_share = align["counts"]["moved"] / matched if matched else 0.0
    reorder = 1.0 if order_changed else moved_share
    mean_section = sum(s["change"] for s in sections) / len(sections) if sections else 0.0
    structural = 100.0 * (0.8 * mean_section + 0.2 * reorder)

    # 3. Semantic (deterministic proxy)
    def rewritten(key: str) -> bool | None:
        s = by_key.get(key)
        return None if s is None else s["change"] >= REWRITE_THRESHOLD

    checks = []
    for key, label in (("opening", "Opening approach changed"), ("problem", "Problem statement changed"),
                       ("value_proposition", "Value proposition changed")):
        fired = rewritten(key)
        if fired is not None:
            checks.append({"key": key, "label": label, "fired": fired})
    cta = by_key.get("cta")
    if cta is not None:
        cta_fired = cta["status"] in ("added", "removed") or cta["change"] >= 0.5 or (
            _ask_signature(cta["original"]) != _ask_signature(cta["edited"]))
        checks.append({"key": "cta", "label": "Call to action changed", "fired": cta_fired})
    len_a, len_b = body_counts.words_original, body_counts.words_edited
    length_shift = abs(len_b - len_a) / max(len_a, 1)
    sections_rewritten = sum(1 for s in sections if s["change"] >= REWRITE_THRESHOLD)
    strategy = length_shift > 0.4 or sections_rewritten >= 3 or order_changed
    checks.append({"key": "strategy", "label": "Overall communication strategy changed", "fired": strategy})
    ca, cb = _content_words(original_body), _content_words(edited_body)
    vocab_distance = 1.0 - (len(ca & cb) / len(ca | cb)) if (ca | cb) else 0.0
    fired_share = sum(c["fired"] for c in checks) / len(checks) if checks else 0.0
    semantic = 100.0 * (0.6 * fired_share + 0.4 * vocab_distance)
    if body_counts.total == 0:
        semantic = 0.0  # identical bodies cannot differ in meaning
        for c in checks:
            c["fired"] = False

    # 5. Subject
    subject = 0.0 if original_subject == edited_subject else 100.0 * (1.0 - subject_counts.ratio)
    if original_subject != edited_subject and subject == 0.0:
        subject = 5.0  # changed only in spacing: recorded, but nearly free

    values = {"magnitude": magnitude, "change_count": change_count, "semantic": semantic,
              "structural": structural, "subject": subject}
    total_w = sum(w.values())
    params = []
    weighted = 0.0
    for key, value in values.items():
        v = round(min(100.0, max(0.0, value)), 1)
        nw = w[key] / total_w
        weighted += nw * v
        params.append({"key": key, "label": PARAMETERS[key]["label"], "value": v, "weight": w[key],
                       "normalized_weight": round(nw, 4), "contribution": round(nw * v, 2),
                       "method": PARAMETERS[key]["method"]})
    final = int(round(weighted))
    if n_changes == 0 and original_subject == edited_subject:
        final = 0

    # Explanations a reviewer can check against the comparison view.
    details = {
        "magnitude": {"label": _magnitude_label(magnitude_change), "similarity": body_counts.ratio,
                      "words_original": len_a, "words_edited": len_b, "words_added": body_counts.words_added,
                      "words_removed": body_counts.words_removed},
        "change_count": {"total": n_changes, "body_insertions": body_counts.insertions,
                         "body_deletions": body_counts.deletions, "body_replacements": body_counts.replacements,
                         "subject_changes": subject_counts.total, "scale": CHANGE_COUNT_SCALE},
        "semantic": {"checks": checks, "vocabulary_distance": round(vocab_distance, 3),
                     "length_change": round(length_shift, 3),
                     "pitch": ("removed" if sa["value_proposition"] and not sb["value_proposition"] else
                               "added" if sb["value_proposition"] and not sa["value_proposition"] else
                               "kept" if sa["value_proposition"] else "none")},
        "structural": {"sections": sections, "section_order_original": order_a, "section_order_edited": order_b,
                       "order_changed": order_changed, "sentences_moved": align["counts"]["moved"],
                       "sentence_counts": align["counts"], "rules_version": RULES_VERSION},
        "subject": {"original": original_subject, "edited": edited_subject, "similarity": subject_counts.ratio,
                    "changes": subject_counts.total},
    }
    for p in params:
        p["details"] = details[p["key"]]
    breakdown = {"parameters": params, "interpretation": INTERPRETATION, "level": level_for(final),
                 "formula": "score = round(Σ weightᵢ × valueᵢ ÷ Σ weightᵢ)"}
    return ScoreResult(final, level_for(final), METHODOLOGY_VERSION, w, breakdown)
