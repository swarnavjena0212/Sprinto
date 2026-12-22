"""Data access for companies and their discovery sources. No business rules here."""

import uuid
from collections.abc import Iterable

from sqlalchemy import func, or_, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session, selectinload

from app.models import Company, DiscoverySource
from app.schemas.company import CompanySort

_SORT_COLUMNS = {
    CompanySort.DISCOVERED_DESC: Company.discovered_at.desc(),
    CompanySort.DISCOVERED_ASC: Company.discovered_at.asc(),
    CompanySort.NAME_ASC: func.lower(Company.name).asc(),
    CompanySort.NAME_DESC: func.lower(Company.name).desc(),
    CompanySort.UPDATED_DESC: Company.updated_at.desc(),
}


def _escape_like(term: str) -> str:
    return term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def list_companies(
    db: Session,
    *,
    search: str | None,
    statuses: list[str] | None,
    sort: CompanySort,
    page: int,
    page_size: int,
) -> tuple[list[Company], int]:
    query = select(Company)
    if search:
        pattern = f"%{_escape_like(search.strip())}%"
        query = query.where(
            or_(Company.name.ilike(pattern, escape="\\"), Company.domain.ilike(pattern, escape="\\"))
        )
    if statuses:
        query = query.where(Company.workflow_status.in_(statuses))

    total = db.scalar(select(func.count()).select_from(query.subquery())) or 0
    rows = db.scalars(
        query.order_by(_SORT_COLUMNS[sort], Company.id)  # id tie-break keeps pages stable
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()
    return list(rows), total


def get_company(db: Session, company_id: uuid.UUID, *, with_sources: bool = False) -> Company | None:
    query = select(Company).where(Company.id == company_id)
    if with_sources:
        query = query.options(selectinload(Company.discovery_sources))
    return db.scalar(query)


def company_exists(db: Session, company_id: uuid.UUID) -> bool:
    return db.scalar(select(func.count()).where(Company.id == company_id)) == 1


def find_by_domains(db: Session, domains: Iterable[str]) -> dict[str, Company]:
    domains = list(domains)
    if not domains:
        return {}
    rows = db.scalars(select(Company).where(Company.domain.in_(domains))).all()
    return {c.domain: c for c in rows}


def insert_company_if_absent(db: Session, values: dict) -> uuid.UUID | None:
    """INSERT ... ON CONFLICT (domain) DO NOTHING. Returns the new id, or None if the domain exists.

    Safe under concurrent submissions: the unique constraint decides, not a prior SELECT.
    """
    stmt = (
        insert(Company)
        .values(**values)
        .on_conflict_do_nothing(index_elements=[Company.domain])
        .returning(Company.id)
    )
    return db.scalar(stmt)


def add_discovery_source(db: Session, **values) -> DiscoverySource:
    source = DiscoverySource(**values)
    db.add(source)
    return source
