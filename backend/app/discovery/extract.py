"""Deterministic company-field extraction from retrieved pages.

Every result says where it came from:
  - observed: the value is stated on the page (meta tags, JSON-LD, a quoted sentence);
  - derived:  a fixed, documented rule applied to observed text (e.g. keywords → industry);
              the excerpt shows the text the rule matched;
  - not_available: nothing reliable was found — no value is invented.

No language model is used here. An optional LLM interpretation step can be added
later as a separate stage whose output is stored as `ai_inference`.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from app.discovery.html import ParsedPage, clean, organization_ld
from app.models.enums import (
    Confidence,
    EvidenceCategory,
    EvidenceKind,
    ExtractionMethod,
    FieldStatus,
    FundingStage,
    PageType,
)

FIELDS = (
    "name",
    "website",
    "description",
    "product_or_service",
    "industry",
    "business_model",
    "target_customers",
    "geographic_market",
    "company_size",
    "funding_stage",
)

FIELD_CATEGORY = {
    "name": EvidenceCategory.COMPANY_PROFILE,
    "website": EvidenceCategory.COMPANY_PROFILE,
    "description": EvidenceCategory.COMPANY_PROFILE,
    "product_or_service": EvidenceCategory.PRODUCT,
    "industry": EvidenceCategory.COMPANY_PROFILE,
    "business_model": EvidenceCategory.COMPANY_PROFILE,
    "target_customers": EvidenceCategory.CUSTOMERS,
    "geographic_market": EvidenceCategory.COMPANY_PROFILE,
    "company_size": EvidenceCategory.COMPANY_PROFILE,
    "funding_stage": EvidenceCategory.FUNDING,
}


@dataclass
class FieldResult:
    field: str
    value: str | None
    status: FieldStatus
    method: ExtractionMethod
    confidence: Confidence | None = None
    source_url: str | None = None
    excerpt: str | None = None

    @property
    def evidence_kind(self) -> EvidenceKind:
        return EvidenceKind.OBSERVED_FACT if self.status == FieldStatus.OBSERVED else EvidenceKind.RULE_INFERENCE

    @classmethod
    def missing(cls, field: str) -> FieldResult:
        return cls(field, None, FieldStatus.NOT_AVAILABLE, ExtractionMethod.NONE)


@dataclass
class SourcePage:
    page_type: PageType
    url: str
    parsed: ParsedPage


# --------------------------------------------------------------------------- helpers

_SENTENCE_SPLIT = re.compile(r"(?<=[.!?])\s+|\n")
_GENERIC_TITLES = {"home", "homepage", "welcome", "index", "untitled", "home page"}


def _sentences(text: str) -> list[str]:
    return [s.strip() for s in _SENTENCE_SPLIT.split(text) if 15 <= len(s.strip()) <= 400]


def _sentence_with(text: str, start: int, end: int) -> str:
    """The sentence around a regex match, as the supporting excerpt."""
    left = max(text.rfind(".", 0, start), text.rfind("\n", 0, start)) + 1
    right_candidates = [i for i in (text.find(".", end), text.find("\n", end)) if i != -1]
    right = min(right_candidates) + 1 if right_candidates else len(text)
    return clean(text[left:right])[:400]


def _stem(domain: str) -> str:
    return re.sub(r"[^a-z0-9]", "", domain.split(".")[0].lower())


def _pages(pages: list[SourcePage], *types: PageType) -> list[SourcePage]:
    return [p for p in pages if p.page_type in types] if types else pages


# --------------------------------------------------------------------------- field extractors


def extract_name(home: SourcePage, domain: str) -> FieldResult:
    stem = _stem(domain)
    site_name = home.parsed.og.get("site_name")
    if site_name and site_name.lower() not in _GENERIC_TITLES and len(site_name) <= 80:
        return FieldResult("name", site_name, FieldStatus.OBSERVED, ExtractionMethod.OPEN_GRAPH, Confidence.HIGH,
                           home.url, f'og:site_name = "{site_name}"')
    org = organization_ld(home.parsed)
    if org and isinstance(org.get("name"), str) and 1 < len(org["name"].strip()) <= 80:
        name = clean(org["name"])
        return FieldResult("name", name, FieldStatus.OBSERVED, ExtractionMethod.JSON_LD, Confidence.HIGH,
                           home.url, f'Organization.name = "{name}"')
    title = home.parsed.title
    if title:
        segments = [clean(s) for s in re.split(r"\s+[|\-–—:·•]\s+", title) if clean(s)]
        for seg in segments:
            if re.sub(r"[^a-z0-9]", "", seg.lower()) in (stem, stem + "inc", stem + "hq") or (
                stem and seg.lower().replace(" ", "").startswith(stem) and len(seg) <= 40
            ):
                return FieldResult("name", seg, FieldStatus.OBSERVED, ExtractionMethod.HTML_TITLE, Confidence.MEDIUM,
                                   home.url, f"<title>{title}</title>")
    return FieldResult.missing("name")


def extract_description(pages: list[SourcePage]) -> FieldResult:
    home = pages[0]
    for method, value in (
        (ExtractionMethod.META_TAG, home.parsed.meta_description),
        (ExtractionMethod.OPEN_GRAPH, home.parsed.og.get("description")),
        (ExtractionMethod.JSON_LD, (organization_ld(home.parsed) or {}).get("description")),
    ):
        if isinstance(value, str) and 30 <= len(value.strip()) <= 600:
            v = clean(value)
            return FieldResult("description", v, FieldStatus.OBSERVED, method, Confidence.HIGH, home.url, v)
    # Fall back to the first substantial paragraph of the About page, then the homepage.
    for page in _pages(pages, PageType.ABOUT) + [home]:
        for sentence in _sentences(page.parsed.text):
            if 60 <= len(sentence) <= 400 and not sentence.endswith("?"):
                return FieldResult("description", sentence, FieldStatus.OBSERVED, ExtractionMethod.PAGE_TEXT,
                                   Confidence.MEDIUM, page.url, sentence)
    return FieldResult.missing("description")


def extract_product(pages: list[SourcePage]) -> FieldResult:
    for page in _pages(pages, PageType.HOMEPAGE, PageType.PRODUCT):
        for heading in page.parsed.h1:
            if 8 <= len(heading) <= 200 and heading.lower() not in _GENERIC_TITLES:
                return FieldResult("product_or_service", heading, FieldStatus.OBSERVED, ExtractionMethod.HTML_HEADING,
                                   Confidence.MEDIUM, page.url, f"<h1>{heading}</h1>")
    return FieldResult.missing("product_or_service")


_INDUSTRIES: dict[str, tuple[str, ...]] = {
    "Fintech": ("payments", "banking", "lending", "invoicing", "accounts payable", "expense management",
                "fintech", "treasury", "payroll"),
    "HR Tech": ("hiring", "recruiting", "applicant tracking", "employee onboarding", "hris", "people ops",
                "performance reviews", "workforce"),
    "Healthcare / Health Tech": ("patients", "clinical", "healthcare", "ehr", "hipaa", "clinicians", "telehealth"),
    "Security & Compliance": ("soc 2", "iso 27001", "compliance automation", "cybersecurity", "grc",
                              "vulnerability", "threat detection", "security posture"),
    "Developer Tools": ("developers", "api", "sdk", "ci/cd", "devops", "open source", "observability"),
    "Marketing Tech": ("marketing automation", "campaigns", "seo", "email marketing", "attribution", "ad spend"),
    "Sales Tech": ("sales teams", "pipeline", "crm", "revenue teams", "prospecting", "sales engagement"),
    "Legal Tech": ("contracts", "legal teams", "contract management", "e-signature", "clm"),
    "E-commerce": ("online store", "storefront", "shopify", "checkout", "merchants", "add to cart"),
    "Logistics": ("shipping", "freight", "fleet", "warehouse", "last-mile", "supply chain"),
    "Data & Analytics": ("analytics", "data warehouse", "business intelligence", "dashboards", "data pipeline"),
    "Education": ("students", "teachers", "learning", "courses", "classroom", "edtech"),
}


def _count(term: str, text: str) -> list[re.Match]:
    return list(re.finditer(rf"(?<![a-z0-9]){re.escape(term)}(?![a-z0-9])", text))


def extract_industry(pages: list[SourcePage]) -> FieldResult:
    """Keyword rule. Headline text (title, description, h1) counts triple."""
    weighted: list[tuple[SourcePage, str, int]] = []
    for page in pages:
        headline = " ".join(filter(None, [page.parsed.title, page.parsed.meta_description, *page.parsed.h1]))
        weighted.append((page, headline.lower(), 3))
        weighted.append((page, page.parsed.text.lower(), 1))
    scores: dict[str, int] = {}
    best_hit: dict[str, tuple[int, SourcePage, str, re.Match]] = {}
    for industry, terms in _INDUSTRIES.items():
        for page, text, weight in weighted:
            for term in terms:
                for m in _count(term, text):
                    scores[industry] = scores.get(industry, 0) + weight
                    if industry not in best_hit or weight > best_hit[industry][0]:
                        best_hit[industry] = (weight, page, text, m)
    if not scores:
        return FieldResult.missing("industry")
    ranked = sorted(scores.items(), key=lambda kv: kv[1], reverse=True)
    top, top_score = ranked[0]
    runner_up = ranked[1][1] if len(ranked) > 1 else 0
    if top_score < 4 or top_score < runner_up * 1.5:
        return FieldResult.missing("industry")  # too weak or too ambiguous to state
    weight, page, text, m = best_hit[top]
    source_text = (
        " ".join(filter(None, [page.parsed.title, page.parsed.meta_description, *page.parsed.h1]))
        if weight == 3 else page.parsed.text
    )
    excerpt = _sentence_with(source_text, m.start(), m.end())
    confidence = Confidence.MEDIUM if weight == 3 and top_score >= 8 else Confidence.LOW
    return FieldResult("industry", top, FieldStatus.DERIVED, ExtractionMethod.KEYWORD_RULE, confidence,
                       page.url, excerpt)


_SAAS = ("free trial", "start free", "request a demo", "book a demo", "get a demo", "schedule a demo",
         "per user", "per seat", "per month", "/mo", "software", "platform", "sign up free", "api")
_B2B = ("for teams", "enterprise", "businesses", "companies", "your team", "customers like", "soc 2", "sso",
        "b2b", "organizations", "organisations")
_B2C = ("download the app", "app store", "google play", "for you and your family", "personal use")
_ECOM = ("add to cart", "shop now", "free shipping", "checkout")


def extract_business_model(pages: list[SourcePage]) -> FieldResult:
    text = "\n".join(p.parsed.text.lower() for p in pages)
    hits = {name: [t for t in terms if _count(t, text)] for name, terms in
            {"saas": _SAAS, "b2b": _B2B, "b2c": _B2C, "ecom": _ECOM}.items()}
    has_pricing = any(p.page_type == PageType.PRICING for p in pages)
    saas = len(hits["saas"]) + (1 if has_pricing else 0)
    b2b, b2c, ecom = len(hits["b2b"]), len(hits["b2c"]), len(hits["ecom"])
    if saas >= 2 and b2b >= 2:
        value, terms = "B2B SaaS", hits["saas"] + hits["b2b"]
    elif ecom >= 2:
        value, terms = "E-commerce", hits["ecom"]
    elif b2c >= 2 and b2b < 2:
        value, terms = "Consumer (B2C)", hits["b2c"]
    elif b2b >= 3:
        value, terms = "B2B", hits["b2b"]
    else:
        return FieldResult.missing("business_model")
    excerpt = "Matched phrases: " + ", ".join(f'"{t}"' for t in terms[:6])
    confidence = Confidence.MEDIUM if len(terms) >= 5 else Confidence.LOW
    return FieldResult("business_model", value, FieldStatus.DERIVED, ExtractionMethod.KEYWORD_RULE, confidence,
                       pages[0].url, excerpt)


_AUDIENCE = re.compile(
    r"\b(?:built|made|designed|purpose-built)\s+for\s+((?:modern\s+|fast-growing\s+|growing\s+)?"
    r"[a-z0-9&,\- ]{3,60}?(?:teams|companies|businesses|startups|enterprises|organi[sz]ations|"
    r"developers|engineers|founders|agencies|retailers|merchants|clinics|hospitals|banks|lenders|schools))\b",
    re.IGNORECASE,
)
_TRUSTED = re.compile(
    r"\btrusted by\s+((?:over\s+|more than\s+)?[\d,.]+\+?\s*k?\+?\s*"
    r"(?:companies|teams|businesses|customers|organi[sz]ations|startups))",
    re.IGNORECASE,
)


def extract_target_customers(pages: list[SourcePage]) -> FieldResult:
    for regex in (_AUDIENCE, _TRUSTED):
        for page in _pages(pages, PageType.HOMEPAGE, PageType.CUSTOMERS, PageType.PRODUCT, PageType.SOLUTIONS,
                           PageType.ABOUT):
            for source in (page.parsed.meta_description or "", page.parsed.text):
                m = regex.search(source)
                if m:
                    value = clean(m.group(1))
                    if regex is _TRUSTED:
                        value = f"Trusted by {value}"
                    return FieldResult("target_customers", value[:300], FieldStatus.OBSERVED,
                                       ExtractionMethod.TEXT_PATTERN, Confidence.MEDIUM, page.url,
                                       _sentence_with(source, m.start(), m.end()))
    return FieldResult.missing("target_customers")


_PLACE = r"((?:the\s+)?[A-Z][A-Za-z\-]+(?:(?:\s+|,\s*|\s+and\s+)[A-Z][A-Za-z\-]+){0,4})"
_MARKET = re.compile(
    rf"\b(?:serving|serve|customers|clients|teams|companies|businesses)\s+(?:in|across|throughout)\s+"
    rf"((?:\d+\+?\s+countries)|{_PLACE})"
)
_HQ = re.compile(rf"\b(?:headquartered|based|HQ'd)\s+in\s+{_PLACE}")


def extract_geographic_market(pages: list[SourcePage]) -> FieldResult:
    for page in pages:
        m = _MARKET.search(page.parsed.text)
        if m:
            value = clean(m.group(1))
            return FieldResult("geographic_market", value, FieldStatus.OBSERVED, ExtractionMethod.TEXT_PATTERN,
                               Confidence.MEDIUM, page.url, _sentence_with(page.parsed.text, m.start(), m.end()))
    home = pages[0]
    org = organization_ld(home.parsed) or {}
    address = org.get("address")
    if isinstance(address, list):
        address = address[0] if address else None
    if isinstance(address, dict):
        country = address.get("addressCountry")
        if isinstance(country, dict):
            country = country.get("name")
        if isinstance(country, str) and country.strip():
            value = f"Headquarters: {clean(country)}"
            return FieldResult("geographic_market", value, FieldStatus.OBSERVED, ExtractionMethod.JSON_LD,
                               Confidence.LOW, home.url, f'Organization.address.addressCountry = "{country}"')
    for page in pages:
        m = _HQ.search(page.parsed.text)
        if m:
            value = f"Headquarters: {clean(m.group(1))}"
            return FieldResult("geographic_market", value, FieldStatus.OBSERVED, ExtractionMethod.TEXT_PATTERN,
                               Confidence.LOW, page.url, _sentence_with(page.parsed.text, m.start(), m.end()))
    return FieldResult.missing("geographic_market")


_SIZE = re.compile(
    r"\b(?:team of\s+((?:over\s+|more than\s+)?\d[\d,]*\+?)|"
    r"((?:over\s+|more than\s+)?\d[\d,]*\+?)\s+(?:employees|people|team members|staff))\b",
    re.IGNORECASE,
)


def extract_company_size(pages: list[SourcePage]) -> FieldResult:
    org = organization_ld(pages[0].parsed) or {}
    employees = org.get("numberOfEmployees")
    if isinstance(employees, dict):
        employees = employees.get("value") or (
            f"{employees.get('minValue')}–{employees.get('maxValue')}" if employees.get("minValue") else None
        )
    if employees:
        value = f"{employees} employees"
        return FieldResult("company_size", value, FieldStatus.OBSERVED, ExtractionMethod.JSON_LD, Confidence.HIGH,
                           pages[0].url, f"Organization.numberOfEmployees = {employees}")
    for page in _pages(pages, PageType.ABOUT, PageType.CAREERS, PageType.HOMEPAGE):
        m = _SIZE.search(page.parsed.text)
        if m:
            number = clean(m.group(1) or m.group(2))
            return FieldResult("company_size", f"{number} employees (stated)", FieldStatus.OBSERVED,
                               ExtractionMethod.TEXT_PATTERN, Confidence.MEDIUM, page.url,
                               _sentence_with(page.parsed.text, m.start(), m.end()))
    return FieldResult.missing("company_size")


_FUNDING = re.compile(
    r"\b(?:raised|closes?|closed|announc\w+|secured?)\b[^.\n]{0,80}?\b(pre-seed|seed|series\s+[a-f])\b"
    r"|\b(pre-seed|seed|series\s+[a-f])\s+(?:round|funding|financing|investment)\b",
    re.IGNORECASE,
)
_STAGE_MAP = {
    "seed": FundingStage.SEED, "pre-seed": FundingStage.SEED, "series a": FundingStage.SERIES_A,
    "series b": FundingStage.SERIES_B, "series c": FundingStage.SERIES_C,
}


def extract_funding_stage(pages: list[SourcePage]) -> FieldResult:
    """Only when a funding round is explicitly stated on the company's own pages."""
    for page in _pages(pages, PageType.ABOUT, PageType.NEWS, PageType.HOMEPAGE, PageType.CAREERS):
        m = _FUNDING.search(page.parsed.text)
        if m:
            stage_text = re.sub(r"\s+", " ", (m.group(1) or m.group(2)).lower())
            stage = _STAGE_MAP.get(stage_text, FundingStage.SERIES_D_PLUS)
            return FieldResult("funding_stage", stage.value, FieldStatus.OBSERVED, ExtractionMethod.TEXT_PATTERN,
                               Confidence.MEDIUM, page.url, _sentence_with(page.parsed.text, m.start(), m.end()))
    return FieldResult.missing("funding_stage")


def extract_all(pages: list[SourcePage], *, domain: str, website_url: str) -> list[FieldResult]:
    """`pages[0]` must be the homepage."""
    home = pages[0]
    website = FieldResult("website", website_url, FieldStatus.OBSERVED, ExtractionMethod.NONE, Confidence.HIGH,
                          home.url, f"Retrieved homepage: {home.url}")
    return [
        extract_name(home, domain),
        website,
        extract_description(pages),
        extract_product(pages),
        extract_industry(pages),
        extract_business_model(pages),
        extract_target_customers(pages),
        extract_geographic_market(pages),
        extract_company_size(pages),
        extract_funding_stage(pages),
    ]
