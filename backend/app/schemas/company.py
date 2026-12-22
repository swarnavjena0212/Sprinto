import uuid
from datetime import datetime
from enum import StrEnum

from pydantic import Field, field_validator

from app.models.enums import FundingStage, ResearchStatus, SourceType, WorkflowStatus
from app.schemas.common import ApiModel
from app.utils.url import InvalidWebsiteError, normalise_website


class DiscoverySourceOut(ApiModel):
    id: uuid.UUID
    source_type: SourceType
    source_url: str | None
    submitted_url: str | None
    batch_id: uuid.UUID | None
    discovery_method: str
    discovered_at: datetime


class CompanyOut(ApiModel):
    id: uuid.UUID
    name: str
    website_url: str
    domain: str
    industry: str | None
    business_model: str | None
    funding_stage: FundingStage | None
    description: str | None
    product_or_service: str | None
    target_customers: str | None
    geographic_market: str | None
    company_size: str | None
    discovered_at: datetime
    workflow_status: WorkflowStatus
    research_status: ResearchStatus
    last_researched_at: datetime | None
    created_at: datetime
    updated_at: datetime


class CompanyDetailOut(CompanyOut):
    discovery_sources: list[DiscoverySourceOut]


class CompanyCreate(ApiModel):
    """Manual creation of a single company record."""

    website_url: str = Field(min_length=1, max_length=2048, examples=["https://ledgerline.io"])
    name: str | None = Field(default=None, min_length=1, max_length=200)
    industry: str | None = Field(default=None, max_length=120)
    business_model: str | None = Field(default=None, max_length=300)
    funding_stage: FundingStage | None = None
    description: str | None = Field(default=None, max_length=5000)

    @field_validator("website_url")
    @classmethod
    def website_must_be_valid(cls, value: str) -> str:
        try:
            normalise_website(value)
        except InvalidWebsiteError as exc:
            raise ValueError(str(exc)) from exc
        return value.strip()

    @field_validator("name", "industry", "business_model", "description")
    @classmethod
    def strip_blank(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.strip()
        return value or None


class CompanySort(StrEnum):
    DISCOVERED_DESC = "-discovered_at"
    DISCOVERED_ASC = "discovered_at"
    NAME_ASC = "name"
    NAME_DESC = "-name"
    UPDATED_DESC = "-updated_at"
