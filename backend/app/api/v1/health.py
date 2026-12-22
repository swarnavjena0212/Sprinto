import logging
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, Response, status
from pydantic import BaseModel
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.core.database import check_database, get_db

router = APIRouter(tags=["health"])
logger = logging.getLogger("app.health")


class HealthOut(BaseModel):
    status: str  # "ok" | "degraded"
    backend: str
    database: str  # "ok" | "unavailable"
    version: str
    time: datetime


@router.get("/health", response_model=HealthOut, summary="Backend and database health")
def health(response: Response, db: Session = Depends(get_db)) -> HealthOut:
    try:
        check_database(db)
        database = "ok"
    except SQLAlchemyError as exc:
        logger.warning("Health check: database unavailable (%s)", type(exc).__name__)
        database = "unavailable"

    overall = "ok" if database == "ok" else "degraded"
    if overall != "ok":
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    return HealthOut(status=overall, backend="ok", database=database, version="0.7.0", time=datetime.now(UTC))
