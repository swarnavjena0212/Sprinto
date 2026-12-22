"""Deterministic candidate-signal extraction, normalisation and de-duplication.

Rules find *candidates*: sentences in retrieved source items that match a signal category. They do
not decide anything — Gemini interprets them later, and validation checks Gemini against them.
A candidate always carries the exact text that matched, so it can be stored as evidence.
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field
from urllib.parse import urlsplit, urlunsplit

from app.models.enums import ComplianceStage, EvidenceCategory, SignalCategory
from app.signals.sources import SourceItem

FRAMEWORK = re.compile(r"\b(soc ?2|soc ii|iso[ /]?(?:iec )?27001|gdpr|hipaa|pci[- ]dss|fedramp|"
                       r"governance,? risk,? (?:and|&) compliance|grc)\b", re.I)

_SECURITY_ROLE = re.compile(
    r"\b(security engineer\w*|information security|infosec|security operations|secops|soc analyst|"
    r"application security|appsec|cloud security|product security|security architect|security analyst|"
    r"compliance (?:manager|analyst|officer|lead|specialist|engineer)|grc (?:analyst|manager|lead|engineer)|"
    r"governance,? risk,? (?:and|&) compliance|risk (?:and|&) compliance|privacy (?:engineer|counsel|officer)|"
    r"ciso|head of security|security lead)\b", re.I)

_RULES: dict[SignalCategory, re.Pattern] = {
    SignalCategory.SECURITY_TEAM_DEVELOPMENT: re.compile(
        r"\b((?:appoint|hire|welcome|name)[sd]?\b.{0,80}\b(?:ciso|chief information security officer|"
        r"chief security officer|vp,? (?:of )?security|head of (?:information )?security)|"
        r"(?:ciso|chief information security officer|head of security)\b.{0,40}\bjoin|"
        r"security team (?:is )?(?:grow|expand|doubl)\w*|(?:launch|establish|build)\w* (?:a |our )?"
        r"(?:dedicated )?security (?:team|program(?:me)?|function))", re.I),
    SignalCategory.COMPLIANCE_INITIATIVE: re.compile(
        r"\b(soc ?2|soc ii|iso[ /]?(?:iec )?27001|gdpr|hipaa|pci[- ]dss|fedramp|trust (?:center|centre)|"
        r"compliance program(?:me)?)\b", re.I),
    SignalCategory.ENTERPRISE_EXPANSION: re.compile(
        r"\b(enterprise (?:plan|tier|edition|offering|customers?|segment|market|sales|version|grade|ready|launch)|"
        r"(?:launch|introduc|unveil|announc)\w* .{0,60}\benterprise|for (?:the )?enterprises?|"
        r"fortune \d{2,3}|strategic partnership|new partnership|"
        r"(?:announc|form|enter|sign)\w* (?:a |an |into a |into an )?(?:new |strategic )?partnership)\b", re.I),
    SignalCategory.FUNDING_GROWTH: re.compile(
        r"\b(rais(?:es|ed|ing) \$?[\d.,]+ ?(?:m|mn|million|b|bn|billion)|series [a-f]\b|seed round|funding round|"
        r"(?:expand|expansion)\w* (?:into|to) (?:new )?\w+|opens? (?:a )?new office|new (?:market|region)s?|"
        r"(?:launch|unveil)\w* (?:its |a |the )?(?:new )?(?:product|platform))", re.I),
}

_ACHIEVED = re.compile(r"\b(achiev|complet|attain|receiv|obtain|earn|award|certified|is (?:now )?soc ?2|"
                       r"compliant\b|type (?:i|ii|1|2) report (?:is )?available|passed)\w*", re.I)
_IN_PROGRESS = re.compile(r"\b(pursu|working (?:toward|on)|in progress|underway|preparing for|prepare for|"
                          r"kick(?:ed)? off|undergoing|on track|road ?map|plan(?:s|ning)? to (?:achieve|obtain|get)|"
                          r"currently (?:being )?audit|will (?:achieve|obtain|complete))\w*", re.I)

EVIDENCE_CATEGORY = {
    SignalCategory.SECURITY_COMPLIANCE_HIRING: EvidenceCategory.HIRING,
    SignalCategory.ENTERPRISE_EXPANSION: EvidenceCategory.ENTERPRISE,
    SignalCategory.COMPLIANCE_INITIATIVE: EvidenceCategory.COMPLIANCE,
    SignalCategory.SECURITY_TEAM_DEVELOPMENT: EvidenceCategory.SECURITY,
    SignalCategory.FUNDING_GROWTH: EvidenceCategory.FUNDING,
    SignalCategory.OTHER: EvidenceCategory.OTHER,
}

_SENTENCE = re.compile(r"(?<=[.!?])\s+|\n+")
MAX_CANDIDATES = 30


@dataclass
class Candidate:
    id: str  # c1, c2… — only meaningful inside one run
    category: SignalCategory
    excerpt: str
    item: SourceItem
    rule: str  # the text that matched
    compliance_stage: ComplianceStage | None = None
    framework_mentioned: bool = False
    event_key: str = ""
    evidence_id: str | None = None  # set when stored as evidence
    duplicates: list[str] = field(default_factory=list)  # other URLs with the same content


def canonical_url(url: str) -> str:
    p = urlsplit(url.strip())
    return urlunsplit((p.scheme.lower(), (p.hostname or "").lower(), p.path.rstrip("/") or "/", "", ""))


def normalise(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", text.lower()).strip()


def _sentences(text: str) -> list[str]:
    return [s.strip() for s in _SENTENCE.split(text) if 20 <= len(s.strip()) <= 400]


def compliance_stage(text: str) -> ComplianceStage:
    if _IN_PROGRESS.search(text):
        return ComplianceStage.IN_PROGRESS
    if _ACHIEVED.search(text):
        return ComplianceStage.ACHIEVED
    return ComplianceStage.GENERAL_POSITIONING


def dedupe_items(items: list[SourceItem]) -> tuple[list[SourceItem], int]:
    """Drop items with the same canonical URL or the same normalised content (syndicated copies).
    When copies differ, keep the one with a publication date, then the first-party one."""
    def rank(i: SourceItem) -> tuple:
        return (i.published_at is None, i.source_name not in ("company_website", "greenhouse", "lever", "ashby"))

    kept: dict[str, SourceItem] = {}
    seen_url: dict[str, str] = {}
    dropped = 0
    for item in sorted(items, key=rank):
        url_key = canonical_url(item.url)
        content_key = hashlib.sha256(normalise(f"{item.title or ''} {item.content}")[:2000].encode()).hexdigest()
        # The same headline syndicated by several outlets is one event.
        title_key = f"title:{normalise(item.title)}" if item.kind == "article" and item.title else None
        if (url_key in seen_url and item.kind != "page") or content_key in kept or (title_key and title_key in seen_url):
            dropped += 1
            continue
        if title_key:
            seen_url[title_key] = content_key
        seen_url[url_key] = content_key
        kept[content_key] = item
    return list(kept.values()), dropped


def _boilerplate(items: list[SourceItem]) -> set[str]:
    """Sentences repeated on several pages of the company's own site (navigation, footers, banners).
    They describe the site, not an event, so they never become candidates."""
    counts: dict[str, int] = {}
    pages = [i for i in items if i.source_name == "company_website"]
    for item in pages:
        for sentence in set(normalise(x) for x in _sentences(item.content)):
            counts[sentence] = counts.get(sentence, 0) + 1
    return {s for s, n in counts.items() if n >= 2} if len(pages) >= 3 else set()


def extract_candidates(items: list[SourceItem]) -> list[Candidate]:
    candidates: list[Candidate] = []
    seen: set[str] = set()
    seen_text: set[tuple[str, str]] = set()  # (category, normalised excerpt) — same text on several pages
    boilerplate = _boilerplate(items)
    for item in items:
        text = f"{item.title or ''}\n{item.content}" if item.title and item.title not in item.content else item.content
        found: dict[SignalCategory, list[str]] = {}
        matches: dict[SignalCategory, str] = {}
        if item.kind == "job_posting":
            title = item.title or text.splitlines()[0]
            m = _SECURITY_ROLE.search(title) or FRAMEWORK.search(text)
            if m:
                found[SignalCategory.SECURITY_COMPLIANCE_HIRING] = [title] + [
                    s for s in _sentences(text) if FRAMEWORK.search(s) or _SECURITY_ROLE.search(s)][:2]
                matches[SignalCategory.SECURITY_COMPLIANCE_HIRING] = m.group(0)
            # Any other job posting is not a buying signal and produces no candidate.
        else:
            for sentence in _sentences(text):
                if item.source_name == "company_website" and normalise(sentence) in boilerplate:
                    continue
                for category, rx in _RULES.items():
                    m = rx.search(sentence)
                    if m and len(found.setdefault(category, [])) < 2:
                        found[category].append(sentence)
                        matches.setdefault(category, m.group(0))
                if _SECURITY_ROLE.search(sentence) and re.search(r"\b(hiring|join|open role|we.re looking)", sentence, re.I):
                    found.setdefault(SignalCategory.SECURITY_COMPLIANCE_HIRING, []).append(sentence)
                    matches.setdefault(SignalCategory.SECURITY_COMPLIANCE_HIRING, _SECURITY_ROLE.search(sentence).group(0))
        for category, sentences in found.items():
            if not sentences:
                continue
            excerpt = " … ".join(dict.fromkeys(sentences))[:900]
            key = event_key(category, item.url, excerpt)
            text_key = (category.value, normalise(excerpt))
            if key in seen or text_key in seen_text:
                continue
            seen.add(key)
            seen_text.add(text_key)
            candidates.append(Candidate(
                id=f"c{len(candidates) + 1}", category=category, excerpt=excerpt, item=item, rule=matches[category],
                compliance_stage=compliance_stage(excerpt) if category == SignalCategory.COMPLIANCE_INITIATIVE else None,
                framework_mentioned=bool(FRAMEWORK.search(excerpt)), event_key=key,
            ))
            if len(candidates) >= MAX_CANDIDATES:
                return candidates
    return candidates


def event_key(category: SignalCategory, url: str, excerpt: str) -> str:
    """Same source + same event → same key, so re-analysis never creates a duplicate signal."""
    return hashlib.sha256(f"{category.value}|{canonical_url(url)}|{normalise(excerpt)[:400]}".encode()).hexdigest()
