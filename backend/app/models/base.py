import uuid
from datetime import datetime
from enum import StrEnum

from sqlalchemy import CheckConstraint, DateTime, MetaData, String, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

# Deterministic constraint names so Alembic autogenerate produces stable diffs.
NAMING_CONVENTION = {
    "ix": "ix_%(column_0_label)s",
    "uq": "uq_%(table_name)s_%(column_0_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=NAMING_CONVENTION)


def uuid_pk() -> Mapped[uuid.UUID]:
    return mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)


def utc_now_column(**kwargs) -> Mapped[datetime]:
    """timestamptz defaulting to now() on the server (stored in UTC)."""
    return mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False, **kwargs)


class TimestampMixin:
    created_at: Mapped[datetime] = utc_now_column()
    updated_at: Mapped[datetime] = utc_now_column(onupdate=func.now())


def enum_check(enum_cls: type[StrEnum], column: str) -> CheckConstraint:
    """CHECK constraint limiting a VARCHAR column to the enum's values."""
    values = ", ".join(f"'{v.value}'" for v in enum_cls)
    return CheckConstraint(f"{column} IN ({values})", name=f"{column}_valid")


def enum_str(length: int = 40, *, nullable: bool = False, **kwargs) -> Mapped[str]:
    return mapped_column(String(length), nullable=nullable, **kwargs)
