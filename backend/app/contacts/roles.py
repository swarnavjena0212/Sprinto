"""Role taxonomy for decision-maker discovery (deterministic).

A title is mapped to a role by fixed patterns, most specific first. Each role has a base *role relevance*
(how closely the role relates to security, compliance, privacy or technical leadership). Relevance is a
property of the role, not of the person; whether the person actually owns the work is judged separately
(responsibility alignment) from the evidence.

These roles are candidates, not a fixed ranking: company size and whether a dedicated security/compliance
function exists change which one is most likely to own the problem (see `company_context_score`).
"""

from __future__ import annotations

import re
from dataclasses import dataclass

SECURITY_COMPLIANCE_LEADERSHIP = "security_compliance_leadership"
TECHNICAL_LEADERSHIP = "technical_leadership"
OTHER_STAKEHOLDER = "other_stakeholder"
EXECUTIVE = "executive"
OTHER = "other"

GROUP_LABEL = {
    SECURITY_COMPLIANCE_LEADERSHIP: "Security and compliance leadership",
    TECHNICAL_LEADERSHIP: "Technical leadership",
    OTHER_STAKEHOLDER: "Other relevant stakeholder",
    EXECUTIVE: "Executive",
    OTHER: "Other role",
}


@dataclass(frozen=True)
class Role:
    key: str
    label: str
    group: str
    department: str
    relevance: int  # 0–100
    pattern: re.Pattern


def _r(rx: str) -> re.Pattern:
    return re.compile(rx, re.I)


_VP = r"(?:vp|v\.p\.|svp|evp|vice[- ]president)"

# Order matters: the first match wins, so more specific titles come first.
ROLES: tuple[Role, ...] = (
    Role("ciso", "Chief Information Security Officer", SECURITY_COMPLIANCE_LEADERSHIP, "Security", 100,
         _r(r"\b(?:chief information security officer|ciso)\b")),
    Role("cso", "Chief Security Officer", SECURITY_COMPLIANCE_LEADERSHIP, "Security", 100,
         _r(r"\bchief (?:trust and )?security officer\b|\bchief trust officer\b")),
    Role("compliance_executive", "Chief Compliance / Risk Officer", SECURITY_COMPLIANCE_LEADERSHIP, "Compliance", 95,
         _r(r"\bchief (?:compliance|risk)(?: and \w+)? officer\b|\bcco\b(?=.*compliance)")),
    Role("director_security_engineering", "Director of Security Engineering", SECURITY_COMPLIANCE_LEADERSHIP,
         "Security", 85,
         _r(r"\b(?:director|head),? (?:of )?security engineering\b|\bsecurity engineering (?:director|lead|manager)\b")),
    Role("security_leader", "Head of Information Security", SECURITY_COMPLIANCE_LEADERSHIP, "Security", 95,
         _r(rf"\b(?:head|director|{_VP}),? (?:of )?(?:information |cyber ?|product |cloud |platform )?"
            r"(?:security|trust)\b|\b(?:information|cyber) ?security (?:director|lead)\b")),
    Role("compliance_leader", "Head of Compliance / GRC", SECURITY_COMPLIANCE_LEADERSHIP, "Compliance", 95,
         _r(rf"\b(?:head|director|{_VP}),? (?:of )?(?:compliance|grc|governance|risk(?: and compliance)?|"
            r"security (?:and|&) compliance|trust (?:and|&) compliance)\b")),
    Role("grc_manager", "GRC Manager", SECURITY_COMPLIANCE_LEADERSHIP, "Compliance", 90,
         _r(r"\b(?:grc|governance,? risk(?:,| and| &) compliance|risk (?:and|&) compliance)\b.{0,25}"
            r"\b(?:manager|lead|owner|specialist)\b|\b(?:manager|lead),? grc\b")),
    Role("compliance_manager", "Compliance Manager", SECURITY_COMPLIANCE_LEADERSHIP, "Compliance", 90,
         _r(r"\b(?:security )?compliance (?:manager|lead|officer|program manager)\b")),
    Role("infosec_manager", "Information Security Manager", OTHER_STAKEHOLDER, "Security", 85,
         _r(r"\b(?:information|cyber)? ?security (?:program )?manager\b")),
    Role("secops_manager", "Security Operations Manager", OTHER_STAKEHOLDER, "Security", 80,
         _r(r"\bsecurity operations (?:manager|lead|director)\b|\bsoc manager\b")),
    Role("privacy_officer", "Privacy Officer", OTHER_STAKEHOLDER, "Privacy", 75,
         _r(r"\b(?:chief )?privacy officer\b|\bdata protection officer\b|\bhead of (?:data )?privacy\b|\bdpo\b")),
    Role("security_engineer", "Security Engineer", OTHER_STAKEHOLDER, "Security", 55,
         _r(r"\b(?:application |product |cloud |infrastructure |platform |offensive )?security engineer\b|"
            r"\bappsec engineer\b")),
    Role("cto", "Chief Technology Officer", TECHNICAL_LEADERSHIP, "Engineering", 70,
         _r(r"\bchief technology officer\b|\bchief technical officer\b|\bcto\b")),
    Role("cio", "Chief Information Officer", TECHNICAL_LEADERSHIP, "IT", 65,
         _r(r"\bchief information officer\b|\bcio\b")),
    Role("vp_engineering", "VP of Engineering", TECHNICAL_LEADERSHIP, "Engineering", 60,
         _r(rf"\b{_VP},? (?:of )?(?:engineering|technology|infrastructure|platform)\b")),
    Role("head_engineering", "Head of Engineering", TECHNICAL_LEADERSHIP, "Engineering", 55,
         _r(r"\b(?:head|director),? (?:of )?(?:engineering|technology|infrastructure|platform|it)\b|"
            r"\bengineering (?:director|lead)\b")),
    Role("ceo_founder", "CEO / Founder", EXECUTIVE, "Executive", 35,
         _r(r"\bchief executive officer\b|\bceo\b|\bco-?founder\b|\bfounder\b|\bmanaging director\b")),
    Role("coo", "Chief Operating Officer", EXECUTIVE, "Executive", 35,
         _r(r"\bchief operating officer\b|\bcoo\b")),
)

# A title for a role we do not target (e.g. Head of Marketing). Such people are counted, never stored.
GENERIC_TITLE = _r(r"\b(?:chief \w+ officer|c[a-z]o|head of|director|manager|vp|vice[- ]president|president|"
                   r"founder|lead|engineer|officer|partner|principal|architect|counsel|analyst)\b")

STORED_GROUPS = {SECURITY_COMPLIANCE_LEADERSHIP, TECHNICAL_LEADERSHIP, OTHER_STAKEHOLDER, EXECUTIVE}


def classify(title: str | None) -> Role | None:
    if not title:
        return None
    for role in ROLES:
        if role.pattern.search(title):
            return role
    return None


def is_title(text: str) -> bool:
    text = text.strip()
    return 2 <= len(text) <= 90 and bool(classify(text) or GENERIC_TITLE.search(text))


# Words that are never part of a person's name (headings, nav, company words).
_NOT_NAME = {
    "team", "our", "the", "leadership", "management", "company", "about", "careers", "security", "trust",
    "engineering", "board", "directors", "advisors", "investors", "news", "press", "contact", "product",
    "products", "platform", "pricing", "blog", "inc", "ltd", "llc", "gmbh", "meet", "join", "us", "we", "read",
    "more", "learn", "view", "profile", "linkedin", "twitter", "officer", "chief", "head", "director", "manager",
    "founder", "co-founder", "ceo", "cto", "ciso", "vp", "president", "executive", "of", "and", "people", "staff",
    "customers", "solutions", "resources", "privacy", "policy", "terms", "compliance", "soc", "iso", "gdpr",
    "hipaa", "cloud", "data", "series", "funding", "announces", "today", "new",
}
_NAME_TOKEN = re.compile(r"^[A-Z][a-zA-Z'’\-]+\.?$|^[A-Z]\.$")
_HONORIFIC = re.compile(r"^(?:dr|prof|mr|mrs|ms)\.?\s+", re.I)


def clean_name(text: str) -> str | None:
    """Return `text` as a person's name if it looks like one (2–4 capitalised words), else None."""
    text = re.sub(r"\s+", " ", (text or "").strip(" \t-–—,|:•·"))
    text = _HONORIFIC.sub("", text)
    tokens = text.split(" ")
    if not 2 <= len(tokens) <= 4 or len(text) > 60:
        return None
    if any(t.lower().strip(".") in _NOT_NAME for t in tokens):
        return None
    if not all(_NAME_TOKEN.match(t) for t in tokens):
        return None
    if all(t.isupper() and len(t) > 1 for t in tokens):  # ALL-CAPS headings
        return None
    return text


_DEPARTMENT_WORDS = re.compile(
    r"\b(?:security|compliance|engineering|product|platform|operations|marketing|sales|risk|it|infrastructure|data|"
    r"privacy|trust|grc|governance|technology|people|finance|legal|research|design|customer|success|growth|support|"
    r"cloud|enterprise|emea|apac|americas|europe|global|and|&)\b", re.I)


def external_org(title: str, company_name: str) -> str | None:
    """The other organisation a title names ('Head of Engineering, Scale', 'CISO at Otherco'), if any.
    Such people appear on a company's site as customers or partners (testimonials) and are not its staff."""
    segments = [x.strip(" .") for x in re.split(r"\s*(?:,|\bat\b|@|\||\s[-–—]\s)\s*", title)]
    for seg in segments[1:]:
        if not seg or seg.lower() == company_name.lower() or seg.lower().startswith(company_name.lower() + " "):
            continue
        if classify(seg) or GENERIC_TITLE.search(seg):
            continue
        words = seg.split()
        if all(_DEPARTMENT_WORDS.fullmatch(w) or not w[:1].isupper() for w in words):
            continue
        if seg[:1].isupper():
            return seg
    return None


def person_key(name: str) -> str:
    return re.sub(r"\s+", " ", _HONORIFIC.sub("", name.strip())).lower()


def split_name(name: str) -> tuple[str, str]:
    parts = name.split(" ")
    return parts[0], " ".join(parts[1:])


def relevance_band(score: int) -> str:
    return "high" if score >= 80 else "medium" if score >= 50 else "low"
