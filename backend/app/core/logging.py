import logging

from app.core.config import get_settings


def configure_logging() -> None:
    logging.basicConfig(
        level=get_settings().log_level.upper(),
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    # SQL echo stays off; connection strings are never logged.
    logging.getLogger("sqlalchemy.engine").setLevel(logging.WARNING)
