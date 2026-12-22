"""Publication-date extraction. Deterministic, and never guesses: no date found → None ("unknown")."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from email.utils import parsedate_to_datetime

from bs4 import BeautifulSoup

_EARLIEST = datetime(1995, 1, 1, tzinfo=UTC)


def parse_date(value: object) -> datetime | None:
    """ISO-8601, RFC-822 (RSS) or epoch milliseconds. Returns None for anything unparseable,
    implausibly old, or more than a day in the future."""
    if value is None or value == "":
        return None
    dt: datetime | None = None
    if isinstance(value, (int, float)):
        try:
            dt = datetime.fromtimestamp(value / 1000 if value > 10_000_000_000 else value, UTC)
        except (OverflowError, OSError, ValueError):
            return None
    elif isinstance(value, str):
        text = value.strip()
        try:
            dt = datetime.fromisoformat(text.replace("Z", "+00:00"))
        except ValueError:
            try:
                dt = parsedate_to_datetime(text)
            except (TypeError, ValueError, IndexError):
                return None
    if dt is None:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=UTC)
    dt = dt.astimezone(UTC)
    if dt < _EARLIEST or dt > datetime.now(UTC) + timedelta(days=1):
        return None
    return dt


def html_published_date(html: str) -> tuple[datetime | None, str | None]:
    """Page-level publication date from structured markup only (JSON-LD, article meta tags).
    A random <time> element on the page is not trusted as the page's date."""
    soup = BeautifulSoup(html, "html.parser")
    for script in soup.find_all("script", attrs={"type": "application/ld+json"}):
        try:
            data = json.loads(script.string or "")
        except (json.JSONDecodeError, TypeError):
            continue
        for node in data if isinstance(data, list) else [data]:
            if not isinstance(node, dict):
                continue
            for key in ("datePublished", "datePosted", "dateCreated"):
                dt = parse_date(node.get(key))
                if dt:
                    return dt, f"json-ld {key}"
    for prop in ("article:published_time", "og:published_time", "datePublished"):
        tag = soup.find("meta", attrs={"property": prop}) or soup.find("meta", attrs={"name": prop}) \
            or soup.find("meta", attrs={"itemprop": prop})
        if tag:
            dt = parse_date(tag.get("content"))
            if dt:
                return dt, f"meta {prop}"
    return None, None
