"""Deterministic ICP scoring. The model judges each dimension; this code computes the score.

Method (SCORING_VERSION "icp-score-v1"):
- Each dimension status maps to points: strong 100, moderate 65, weak 30, not_fit 0.
- `unknown` dimensions are EXCLUDED from the score, not counted as zero: missing information
  is never treated as negative. The weights of the remaining dimensions are re-normalised.
- Evidence coverage = share of total weight whose dimensions have evidence-backed judgements.
- Score = round(Σ weight × points / Σ weight) over known dimensions.

Decision rules, applied in order (each one that fires is recorded):
  R1  coverage below the minimum, or business-model fit unknown   → insufficient_evidence (no score)
  R2  business-model fit is not_fit                               → not_qualified
  R3  score ≥ qualified threshold → qualified; score < not-qualified threshold → not_qualified;
      otherwise needs_review
  R4  contradictions reported and R3 gave a definite answer        → needs_review
  R5  the model's own recommendation differs from R3's definite answer → needs_review

Confidence is separate from the score: the model's confidence, capped by evidence coverage
(≥ 0.85 high, ≥ 0.6 medium, else low) and lowered one level if any evidence reference
the model returned was rejected.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from app.core.config import Settings, get_settings

SCORING_VERSION = "icp-score-v1"

POINTS = {"strong": 100, "moderate": 65, "weak": 30, "not_fit": 0}
DIMENSIONS = ("business_model_fit", "company_stage", "enterprise_orientation", "compliance_relevance")
_CONF_ORDER = ["low", "medium", "high"]


def weights(settings: Settings | None = None) -> dict[str, float]:
    s = settings or get_settings()
    return {
        "business_model_fit": s.icp_weight_business_model_fit,
        "company_stage": s.icp_weight_company_stage,
        "enterprise_orientation": s.icp_weight_enterprise_orientation,
        "compliance_relevance": s.icp_weight_compliance_relevance,
    }


@dataclass
class ScoreResult:
    score: int | None
    status: str
    confidence: str
    coverage: float
    details: dict = field(default_factory=dict)


def score_assessment(
    dimension_status: dict[str, str],
    *,
    model_recommendation: str,
    model_confidence: str,
    has_contradictions: bool,
    rejected_references: int,
    settings: Settings | None = None,
) -> ScoreResult:
    s = settings or get_settings()
    w = weights(s)
    total_weight = sum(w.values())
    known = {d: st for d, st in dimension_status.items() if st != "unknown"}
    known_weight = sum(w[d] for d in known)
    coverage = round(known_weight / total_weight, 3) if total_weight else 0.0
    raw = (sum(w[d] * POINTS[st] for d, st in known.items()) / known_weight) if known_weight else None
    score = round(raw) if raw is not None else None

    rules: list[str] = []
    business = dimension_status.get("business_model_fit", "unknown")
    if coverage < s.icp_min_evidence_coverage or business == "unknown":
        status, score = "insufficient_evidence", None
        rules.append(
            "R1: business-model fit unknown" if business == "unknown"
            else f"R1: evidence coverage {coverage:.0%} below minimum {s.icp_min_evidence_coverage:.0%}"
        )
    elif business == "not_fit":
        status = "not_qualified"
        rules.append("R2: business model is not a fit for Sprinto")
    else:
        if score >= s.icp_qualified_threshold:
            status = "qualified"
        elif score < s.icp_not_qualified_threshold:
            status = "not_qualified"
        else:
            status = "needs_review"
        rules.append(
            f"R3: score {score} vs thresholds qualified ≥{s.icp_qualified_threshold}, "
            f"not qualified <{s.icp_not_qualified_threshold} → {status}"
        )
        if status in ("qualified", "not_qualified") and has_contradictions:
            status = "needs_review"
            rules.append("R4: contradictory evidence reported → needs_review")
        elif status in ("qualified", "not_qualified") and model_recommendation != status:
            rules.append(f"R5: model recommended {model_recommendation}, score indicates {status} → needs_review")
            status = "needs_review"

    cap = "high" if coverage >= 0.85 else "medium" if coverage >= 0.6 else "low"
    level = min(_CONF_ORDER.index(model_confidence), _CONF_ORDER.index(cap))
    if rejected_references:
        level = max(0, level - 1)
    confidence = _CONF_ORDER[level]

    details = {
        "version": SCORING_VERSION,
        "weights": w,
        "points": POINTS,
        "dimension_points": {d: POINTS.get(st) for d, st in dimension_status.items()},
        "known_dimensions": sorted(known),
        "evidence_coverage": coverage,
        "raw_score": round(raw, 2) if raw is not None else None,
        "thresholds": {"qualified": s.icp_qualified_threshold, "not_qualified": s.icp_not_qualified_threshold,
                       "min_evidence_coverage": s.icp_min_evidence_coverage},
        "rules_applied": rules,
        "confidence": {"model": model_confidence, "coverage_cap": cap,
                       "lowered_for_rejected_references": bool(rejected_references), "final": confidence},
    }
    return ScoreResult(score=score, status=status, confidence=confidence, coverage=coverage, details=details)
