"""Candidate merging and deterministic evaluation (`contact-score-v1`).

Components (0–100 each), combined with configurable weights:
- role relevance:          how closely the role relates to security / compliance / privacy / technical leadership
- responsibility alignment: public evidence that this person owns or influences the work
- company context:         whether the role makes sense for this company's size and structure
- evidence quality:        how reliable and current the source for the person's title is

Gemini may refine responsibility alignment only (validated in `apply_interpretation`); it never ranks.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta

from app.contacts import roles
from app.contacts.sources import HUNTER_DOMAIN_SEARCH, SOURCE_RELIABILITY, PersonItem

CONTACT_SCORING_VERSION = "contact-score-v1"
ALIGNMENT_POINTS = {"strong": 100, "moderate": 65, "weak": 30, "unknown": 15}
_ALIGN_ORDER = ["unknown", "weak", "moderate", "strong"]

# A sentence where someone leads / owns / is responsible for security or compliance work.
RESPONSIBILITY = re.compile(
    r"\b(?:responsib\w* for|accountable for|leads?|leading|led|oversees?|overseeing|owns?|owning|in charge of|"
    r"heads?|heading|manages?|managing|runs?|running|built|building|drives?|driving)\b[^.;]{0,90}?"
    r"\b(?:security|compliance|soc ?2|iso ?27001|gdpr|hipaa|privacy|risk|governance|audits?|trust|grc)\b", re.I)


def now() -> datetime:
    return datetime.now(UTC)


@dataclass
class CompanyContext:
    name: str
    domain: str
    employees: int | None
    size_band: str  # small | mid | large | unknown
    has_security_function: bool = False
    security_function_reason: str | None = None
    has_technical_leader: bool = False
    icp_status: str | None = None
    signals: list[dict] = field(default_factory=list)
    departments: list[dict] = field(default_factory=list)


@dataclass
class Candidate:
    id: str
    person_key: str
    full_name: str
    job_title: str | None
    department: str | None
    role: roles.Role | None
    items: list[PersonItem]
    profile_url: str | None = None
    titles_seen: list[str] = field(default_factory=list)
    conflicts: list[str] = field(default_factory=list)
    outdated: bool = False
    uncertainties: list[str] = field(default_factory=list)
    evidence_by_item: dict[int, str] = field(default_factory=dict)  # item index → evidence id
    responsibilities: list[dict] = field(default_factory=list)  # {statement, evidence_ids, basis}
    alignment: str = "unknown"
    basis: str | None = None
    role_score: int = 0
    context_score: int = 0
    evidence_score: int = 0
    components: dict = field(default_factory=dict)
    overall: int = 0
    confidence: str = "low"
    recommendation: str = "not_relevant"
    rank: int | None = None
    reason: str = ""
    interpretation: dict = field(default_factory=dict)

    @property
    def evidence_ids(self) -> list[str]:
        return list(dict.fromkeys(self.evidence_by_item.values()))

    @property
    def group(self) -> str:
        return self.role.group if self.role else roles.OTHER

    @property
    def role_band(self) -> str:
        return roles.relevance_band(self.role_score)


# ============================================================================ company context


def parse_employees(text: str | None) -> int | None:
    if not text:
        return None
    nums = [int(n.replace(",", "")) for n in re.findall(r"\d[\d,]*", text)]
    nums = [n for n in nums if 0 < n < 2_000_000]
    return max(nums) if nums else None


def size_band(employees: int | None) -> str:
    if employees is None:
        return "unknown"
    return "small" if employees <= 150 else "mid" if employees <= 1000 else "large"


def identify_departments(ctx: CompanyContext) -> list[dict]:
    """Which functions are likely to own compliance automation here, and why (deterministic)."""
    cats = {s["category"] for s in ctx.signals}
    out = [{"department": "Security & Compliance",
            "reason": "Compliance automation is usually owned by the security or compliance function."}]
    if ctx.size_band in ("small", "unknown"):
        out.append({"department": "Engineering leadership",
                    "reason": ("A company of this size" if ctx.size_band == "small" else "With its size unknown, the "
                               "company") + " may not have a dedicated security team; the CTO or engineering lead "
                               "often owns security and compliance."})
    if cats & {"security_compliance_hiring", "security_team_development"}:
        out.append({"department": "Security (hiring)",
                    "reason": "Buying signals show security or compliance hiring — the hiring manager is a likely "
                              "stakeholder."})
    if "compliance_initiative" in cats:
        out.append({"department": "Compliance / GRC",
                    "reason": "A compliance initiative was observed; its owner is a likely stakeholder."})
    if "enterprise_expansion" in cats:
        out.append({"department": "Technical leadership",
                    "reason": "Enterprise expansion brings security reviews, often owned by the CTO or security lead."})
    return out


# ============================================================================ merging


def _item_date(item: PersonItem) -> datetime | None:
    return item.last_confirmed_at or item.published_at


def merge_items(items: list[PersonItem], *, outdated_days: int) -> tuple[list[Candidate], int]:
    """Group sightings by person; keep only roles worth storing. Returns (candidates, people not stored)."""
    groups: dict[str, list[PersonItem]] = {}
    for it in items:
        groups.setdefault(roles.person_key(it.full_name), []).append(it)
    candidates: list[Candidate] = []
    skipped = 0
    cutoff = now() - timedelta(days=outdated_days)
    for key, its in groups.items():
        ranked = sorted(its, key=lambda i: (-SOURCE_RELIABILITY.get(i.source_name, 50),
                                            -(_item_date(i) or i.retrieved_at).timestamp()))
        best = ranked[0]
        role = roles.classify(best.job_title)
        if role is None:
            role = next((r for r in (roles.classify(i.job_title) for i in ranked) if r), None)
        if role is None or role.group not in roles.STORED_GROUPS:
            skipped += 1
            continue
        c = Candidate(id="", person_key=key, full_name=best.full_name, job_title=best.job_title,
                      department=role.department, role=role, items=its,
                      profile_url=next((i.profile_url for i in ranked if i.profile_url), None))
        titles = list(dict.fromkeys(i.job_title for i in ranked if i.job_title))
        c.titles_seen = titles
        keys = {(roles.classify(t).key if roles.classify(t) else t.lower()) for t in titles}
        if len(keys) > 1:
            c.conflicts.append("Sources give different titles: " + "; ".join(
                f"'{i.job_title}' ({i.source_name.replace('_', ' ')})" for i in ranked if i.job_title) +
                f". Using '{best.job_title}' from the most reliable source.")
        on_current_page = any(i.kind == "team_page" for i in its)
        dated = [d for d in (_item_date(i) for i in its) if d]
        if not on_current_page:
            if any(i.still_on_page is False for i in its) and not any(i.still_on_page for i in its):
                c.outdated = True
                c.uncertainties.append("The provider reports the source pages no longer show this person.")
            elif dated and max(dated) < cutoff:
                c.outdated = True
                c.uncertainties.append(f"Last public mention is from {max(dated).date().isoformat()}; the person may "
                                       "have changed role or left.")
            elif not dated:
                c.uncertainties.append("No date for the source; whether the role is current is unknown.")
        candidates.append(c)
    for i, c in enumerate(candidates, 1):
        c.id = f"p{i}"
    return candidates, skipped


# ============================================================================ scoring


def responsibility_from_evidence(c: Candidate) -> None:
    """Deterministic responsibility statements: a source sentence linking this person to security work."""
    for idx, it in enumerate(c.items):
        m = RESPONSIBILITY.search(it.excerpt)
        if m and c.full_name.split(" ")[-1].lower() in it.excerpt.lower():
            c.responsibilities.append({"statement": it.excerpt[:300], "evidence_ids": [c.evidence_by_item[idx]]
                                       if idx in c.evidence_by_item else [], "basis": "stated"})


def deterministic_alignment(c: Candidate, ctx: CompanyContext) -> tuple[str, str | None]:
    if any(r["basis"] == "stated" for r in c.responsibilities):
        return "strong", "stated"
    key, group = (c.role.key if c.role else None), c.group
    if group == roles.SECURITY_COMPLIANCE_LEADERSHIP or key in ("infosec_manager", "secops_manager",
                                                                 "privacy_officer"):
        return "moderate", "title"
    if key == "security_engineer":
        return "weak", "title"
    if group == roles.TECHNICAL_LEADERSHIP:
        return ("weak", "title") if ctx.has_security_function else ("moderate", "context")
    if group == roles.EXECUTIVE:
        if ctx.size_band == "small" and not ctx.has_security_function and not ctx.has_technical_leader:
            return "weak", "context"
        return "unknown", None
    return "unknown", None


def company_context_score(c: Candidate, ctx: CompanyContext) -> int:
    key, group = (c.role.key if c.role else None), c.group
    if group == roles.SECURITY_COMPLIANCE_LEADERSHIP:
        return 100
    if key in ("infosec_manager", "secops_manager"):
        return 85 if not ctx.has_security_function else 70
    if key == "privacy_officer":
        return 70
    if key == "security_engineer":
        return 50 if ctx.has_security_function else 65
    if group == roles.TECHNICAL_LEADERSHIP:
        if ctx.has_security_function:
            return 40
        return {"small": 95, "mid": 80, "unknown": 80, "large": 55}[ctx.size_band]
    if group == roles.EXECUTIVE:
        if ctx.size_band == "small" and not ctx.has_security_function and not ctx.has_technical_leader:
            return 70
        return 40 if ctx.size_band == "small" else 20
    return 10


def evidence_quality(c: Candidate) -> int:
    base = max(SOURCE_RELIABILITY.get(i.source_name, 50) for i in c.items)
    if len({i.source_name for i in c.items}) > 1 and not c.conflicts:
        base += 10  # independent sources agree
    if c.conflicts:
        base -= 20
    if c.outdated:
        base -= 30
    return max(0, min(100, base))


def score(c: Candidate, ctx: CompanyContext, settings) -> None:
    c.role_score = c.role.relevance if c.role else 10
    c.context_score = company_context_score(c, ctx)
    c.evidence_score = evidence_quality(c)
    resp = ALIGNMENT_POINTS[c.alignment]
    w = {"role_relevance": settings.contact_weight_role_relevance,
         "responsibility_alignment": settings.contact_weight_responsibility,
         "company_context": settings.contact_weight_company_context,
         "evidence_quality": settings.contact_weight_evidence_quality}
    comp = {"role_relevance": c.role_score, "responsibility_alignment": resp, "company_context": c.context_score,
            "evidence_quality": c.evidence_score}
    raw = sum(w[k] * comp[k] for k in w) / sum(w.values())
    c.overall = round(raw)
    c.components = {"version": CONTACT_SCORING_VERSION, "components": comp, "weights": w, "raw_score": round(raw, 2),
                    "note": "Ranks how likely this person is to be a relevant stakeholder from public evidence. It is "
                            "not a probability that they hold the budget or will buy."}
    if c.outdated or c.evidence_score < 50:
        c.confidence = "low"
    elif (c.evidence_score >= 85 and not c.conflicts and c.basis in ("stated", "title")
          and c.alignment in ("strong", "moderate")):
        c.confidence = "high"
    else:
        c.confidence = "medium"
    if c.conflicts and c.confidence == "high":
        c.confidence = "medium"


def rank(candidates: list[Candidate]) -> Candidate | None:
    ordered = sorted(candidates, key=lambda c: (-c.overall, -c.role_score, -c.evidence_score, c.full_name))
    recommended = None
    for i, c in enumerate(ordered, 1):
        c.rank = i
        eligible = c.role_score >= 50 and c.overall >= 45 and not c.outdated
        if recommended is None and eligible:
            c.recommendation, recommended = "recommended", c
        elif c.role_score >= 50:
            c.recommendation = "alternative"
        else:
            c.recommendation = "not_relevant"
    candidates.sort(key=lambda c: c.rank)
    for c in candidates:
        c.reason = selection_reason(c, recommended, candidates)
    return recommended


_SOURCE_LABEL = {"company_website": "the company's website", "company_newsroom": "a company announcement",
                 HUNTER_DOMAIN_SEARCH: "Hunter.io's index of public pages"}


def selection_reason(c: Candidate, recommended: Candidate | None, ordered: list[Candidate]) -> str:
    src = _SOURCE_LABEL.get(max(c.items, key=lambda i: SOURCE_RELIABILITY.get(i.source_name, 50)).source_name,
                            "a public source")
    parts = [f"{c.full_name} is listed as {c.job_title} on {src}."]
    if c.basis == "stated":
        parts.append("A public source describes them as responsible for security or compliance work.")
    elif c.basis == "title":
        parts.append(f"Their title places them in {roles.GROUP_LABEL[c.group].lower()}; ownership of compliance is "
                     "inferred from the title, not stated.")
    elif c.basis == "context":
        parts.append("No dedicated security or compliance leader was found publicly, so this role likely covers "
                     "security and compliance — an inference from company context, not a stated responsibility.")
    if c is recommended:
        others = [o for o in ordered if o is not c and o.recommendation == "alternative"]
        if others:
            o = others[0]
            diffs = []
            for key, label in (("role_relevance", "role relevance"), ("responsibility_alignment", "responsibility "
                               "evidence"), ("company_context", "fit for this company's structure"),
                               ("evidence_quality", "source reliability")):
                if c.components["components"][key] > o.components["components"][key]:
                    diffs.append(label)
            parts.append(f"Preferred over {o.full_name} ({o.job_title})" + (
                f" on {', '.join(diffs)}." if diffs else " on overall score."))
        parts.append("This is a likely stakeholder, not a confirmed budget owner.")
    elif recommended is not None and c.recommendation == "alternative":
        parts.append(f"Ranked below {recommended.full_name} ({c.overall} vs {recommended.overall}).")
    if c.outdated:
        parts.append("Not recommended: the role may be outdated.")
    return " ".join(parts)


# ============================================================================ Gemini interpretation (validated)


def apply_interpretation(c: Candidate, j, company_evidence: set[str], issues: list[dict]) -> None:
    """Apply one validated model judgement to a candidate. The model may:
    - lower the alignment freely (its reason is kept as an uncertainty);
    - raise it by one level when it cites valid company evidence;
    - reach `strong` only when it cites this person's own evidence containing a responsibility statement."""
    own = set(c.evidence_ids)
    valid, rejected = [], []
    for ref in j.evidence_ids:
        ref = ref.strip().lower()
        (valid if ref in company_evidence and ref not in valid else rejected).append(ref)
    for ref in rejected:
        issues.append({"candidate_id": c.id, "evidence_id": ref[:80],
                       "reason": "not evidence stored for this company"})
    responsibilities = []
    for r in j.responsibilities:
        refs = [x.strip().lower() for x in r.evidence_ids if x.strip().lower() in company_evidence]
        if refs:
            responsibilities.append({"statement": r.statement[:300], "evidence_ids": refs,
                                     "basis": "stated" if set(refs) & own else "context"})
        else:
            issues.append({"candidate_id": c.id, "reason": "responsibility without valid evidence dropped",
                           "statement": r.statement[:120]})
    current = _ALIGN_ORDER.index(c.alignment)
    proposed = _ALIGN_ORDER.index(j.responsibility_alignment)
    own_stated = [e for e in c.items if RESPONSIBILITY.search(e.excerpt)]
    if proposed < current:
        c.alignment = j.responsibility_alignment
        c.uncertainties.append(f"AI interpretation lowered responsibility alignment: {j.reasoning[:240]}")
    elif proposed > current:
        allowed = min(proposed, current + 1) if valid else current
        if _ALIGN_ORDER[allowed] == "strong" and not (set(valid) & own and own_stated):
            allowed = _ALIGN_ORDER.index("moderate") if current < 2 else current
        if allowed != proposed:
            issues.append({"candidate_id": c.id, "reason": f"model proposed '{j.responsibility_alignment}' alignment; "
                           f"capped at '{_ALIGN_ORDER[allowed]}' by the evidence rules"})
        c.alignment = _ALIGN_ORDER[allowed]
        if allowed > current and c.basis is None:
            c.basis = "context"
    c.responsibilities.extend(x for x in responsibilities if x not in c.responsibilities)
    c.uncertainties.extend(u[:240] for u in j.uncertainties)
    c.interpretation = {"reasoning": j.reasoning[:600], "model_alignment": j.responsibility_alignment,
                        "evidence_ids": valid, "rejected_evidence_ids": rejected}
