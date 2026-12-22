"""Deterministic signal-strength scoring and freshness. Gemini never sets the number.

Signal score (SIGNAL_SCORING_VERSION "signal-score-v1") — an indicator of how strong the observed
buying signal is, NOT a probability of purchase:

    score = Σ weight_c × component_c   (weights configurable, normalised to sum 1)

    relevance    how closely the category relates to compliance automation
                 compliance in progress 100, security/compliance hiring 90 (GRC/compliance titles 100),
                 security team development 75, compliance achieved 70, enterprise expansion 60,
                 compliance general positioning 50, funding/growth 30 (context only), other 20
    evidence     source reliability: first-party site or ATS job board 90, TechCrunch 80, news
                 aggregator 65; −15 if the model classed it as an inference; −20 if any of its
                 evidence references were rejected
    recency      from freshness: fresh 100, recent 75, aging 45, stale 15, unknown 40
                 (an unknown date is neither treated as current nor as old)
    specificity  names a compliance framework (SOC 2, ISO 27001, GDPR, GRC…) 100, a security role
                 or team 70, enterprise-specific 45, general business 25

Strength band: strong ≥ 70, moderate ≥ 40, else weak.
Confidence: the model's, capped at medium when the publication date is unknown, the signal is an
inference, or it needs review; lowered one level when a reference was rejected.
"""

from __future__ import annotations

from datetime import UTC, datetime

from app.core.config import Settings, get_settings
from app.models.enums import ComplianceStage, Freshness, SignalCategory, SignalStatus

SIGNAL_SCORING_VERSION = "signal-score-v1"

_RELEVANCE = {
    SignalCategory.SECURITY_COMPLIANCE_HIRING.value: 90,
    SignalCategory.SECURITY_TEAM_DEVELOPMENT.value: 75,
    SignalCategory.ENTERPRISE_EXPANSION.value: 60,
    SignalCategory.FUNDING_GROWTH.value: 30,
    SignalCategory.OTHER.value: 20,
}
_STAGE_RELEVANCE = {ComplianceStage.IN_PROGRESS.value: 100, ComplianceStage.ACHIEVED.value: 70,
                    ComplianceStage.GENERAL_POSITIONING.value: 50}
_SOURCE_QUALITY = {"company_website": 90, "greenhouse": 90, "lever": 90, "ashby": 90, "techcrunch": 80,
                   "google_news_rss": 65}
_RECENCY = {Freshness.FRESH.value: 100, Freshness.RECENT.value: 75, Freshness.AGING.value: 45,
            Freshness.STALE.value: 15, Freshness.UNKNOWN.value: 40}
_CONF = ["low", "medium", "high"]


def freshness(published_at: datetime | None, *, now: datetime | None = None, settings: Settings | None = None) -> str:
    if published_at is None:
        return Freshness.UNKNOWN.value
    s = settings or get_settings()
    age = ((now or datetime.now(UTC)) - published_at).days
    if age <= s.signal_fresh_days:
        return Freshness.FRESH.value
    if age <= s.signal_recent_days:
        return Freshness.RECENT.value
    if age <= s.signal_aging_days:
        return Freshness.AGING.value
    return Freshness.STALE.value


def strength_band(score: int) -> str:
    return "strong" if score >= 70 else "moderate" if score >= 40 else "weak"


def score_signal(*, category: str, compliance_stage: str | None, source_name: str, observation_type: str,
                 rejected_references: bool, fresh: str, framework_mentioned: bool, security_role: bool,
                 senior_compliance_role: bool, settings: Settings | None = None) -> tuple[int, dict]:
    s = settings or get_settings()
    if category == SignalCategory.COMPLIANCE_INITIATIVE.value:
        relevance = _STAGE_RELEVANCE.get(compliance_stage or "", 50)
    elif category == SignalCategory.SECURITY_COMPLIANCE_HIRING.value and senior_compliance_role:
        relevance = 100
    else:
        relevance = _RELEVANCE.get(category, 20)
    evidence = _SOURCE_QUALITY.get(source_name, 60)
    if observation_type == "inference":
        evidence -= 15
    if rejected_references:
        evidence -= 20
    evidence = max(0, evidence)
    recency = _RECENCY[fresh]
    if framework_mentioned:
        specificity = 100
    elif security_role or category in (SignalCategory.SECURITY_TEAM_DEVELOPMENT.value,
                                       SignalCategory.SECURITY_COMPLIANCE_HIRING.value):
        specificity = 70
    elif category == SignalCategory.ENTERPRISE_EXPANSION.value:
        specificity = 45
    else:
        specificity = 25
    weights = {"relevance": s.signal_weight_relevance, "evidence_quality": s.signal_weight_evidence_quality,
               "recency": s.signal_weight_recency, "specificity": s.signal_weight_specificity}
    total = sum(weights.values())
    components = {"relevance": relevance, "evidence_quality": evidence, "recency": recency,
                  "specificity": specificity}
    raw = sum(weights[k] * components[k] for k in components) / total
    return round(raw), {"version": SIGNAL_SCORING_VERSION, "components": components,
                        "weights": {k: round(v / total, 3) for k, v in weights.items()}, "raw_score": round(raw, 2),
                        "note": "Indicator of observed buying-signal strength, not a purchase probability."}


def signal_confidence(model_confidence: str, *, status: str, observation_type: str, date_known: bool,
                      rejected_references: bool) -> str:
    level = _CONF.index(model_confidence)
    if not date_known or observation_type == "inference" or status == SignalStatus.NEEDS_REVIEW.value:
        level = min(level, 1)
    if rejected_references:
        level = max(0, level - 1)
    return _CONF[level]
