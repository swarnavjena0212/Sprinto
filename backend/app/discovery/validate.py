"""Data validation step between extraction and persistence.

Rejects values that are clearly not company information (empty, boilerplate,
error-page text, absurd lengths) and turns them into `not_available` rather
than storing something misleading.
"""

from __future__ import annotations

import re

from app.discovery.extract import FieldResult
from app.discovery.html import clean
from app.models.enums import FieldStatus, FundingStage

_MAX_LEN = {
    "name": 120,
    "website": 2048,
    "description": 600,
    "product_or_service": 300,
    "industry": 120,
    "business_model": 120,
    "target_customers": 300,
    "geographic_market": 200,
    "company_size": 120,
    "funding_stage": 40,
}
_MIN_LEN = {"name": 2, "description": 30, "product_or_service": 8}
_BOILERPLATE = re.compile(
    r"^(home|homepage|welcome|index|untitled|loading\.*|page not found|404|not found|access denied|"
    r"just a moment\.*|error|coming soon|under construction|log ?in|sign ?in)$",
    re.IGNORECASE,
)


def validate_fields(fields: list[FieldResult]) -> list[FieldResult]:
    out = []
    for f in fields:
        if f.status == FieldStatus.NOT_AVAILABLE:
            out.append(f)
            continue
        value = clean(f.value)
        problem = None
        if not value:
            problem = "empty"
        elif len(value) < _MIN_LEN.get(f.field, 1):
            problem = "too short"
        elif _BOILERPLATE.match(value):
            problem = "boilerplate"
        elif f.field == "funding_stage" and value not in FundingStage._value2member_map_:
            problem = "unknown stage"
        if problem:
            out.append(FieldResult.missing(f.field))
            continue
        if len(value) > _MAX_LEN[f.field]:
            value = value[: _MAX_LEN[f.field] - 1].rstrip() + "…"
        f.value = value
        if f.excerpt:
            f.excerpt = clean(f.excerpt)[:600]
        out.append(f)
    return out
