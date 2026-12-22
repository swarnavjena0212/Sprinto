import uuid

from sqlalchemy.orm import Session

from app.core.errors import ConflictError, NotFoundError
from app.models import Company
from app.models.enums import SourceType, WorkflowStatus
from app.repositories import companies as repo
from app.schemas.company import CompanyCreate
from app.utils.url import name_from_domain, normalise_website


def create_company(db: Session, payload: CompanyCreate) -> Company:
    site = normalise_website(payload.website_url)
    values = {
        "name": payload.name or name_from_domain(site.domain),
        "website_url": site.url,
        "domain": site.domain,
        "industry": payload.industry,
        "business_model": payload.business_model,
        "funding_stage": payload.funding_stage.value if payload.funding_stage else None,
        "description": payload.description,
        "workflow_status": WorkflowStatus.NEW.value,
    }
    new_id = repo.insert_company_if_absent(db, values)
    if new_id is None:
        existing = repo.find_by_domains(db, [site.domain])[site.domain]
        db.rollback()
        raise ConflictError(
            f"A company with domain {site.domain} already exists.",
            details={"company_id": str(existing.id), "domain": site.domain},
        )
    repo.add_discovery_source(
        db, company_id=new_id, source_type=SourceType.API.value, source_url=None, discovery_method="api_create"
    )
    db.commit()
    return get_company_or_404(db, new_id, with_sources=True)


def get_company_or_404(db: Session, company_id: uuid.UUID, *, with_sources: bool = False) -> Company:
    company = repo.get_company(db, company_id, with_sources=with_sources)
    if company is None:
        raise NotFoundError("Company not found.")
    return company


def ensure_company_exists(db: Session, company_id: uuid.UUID) -> None:
    if not repo.company_exists(db, company_id):
        raise NotFoundError("Company not found.")
