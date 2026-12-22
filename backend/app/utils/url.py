"""Website validation and domain normalisation.

Mirrors frontend/src/lib/url-validation.ts so both sides agree on what counts
as the same company. The backend is the authority; the frontend check is only
for instant feedback.
"""

import ipaddress
import re
from dataclasses import dataclass
from urllib.parse import urlsplit

MAX_URL_LENGTH = 2048

_LABEL = r"(?!-)[a-z0-9-]{1,63}(?<!-)"
_HOSTNAME_RE = re.compile(rf"^(?=.{{1,253}}$){_LABEL}(\.{_LABEL})*\.[a-z]{{2,63}}$")
_SCHEME_RE = re.compile(r"^[a-z][a-z0-9+.-]*://", re.IGNORECASE)


class InvalidWebsiteError(ValueError):
    """Raised with a user-safe message when a website cannot be accepted."""


@dataclass(frozen=True)
class NormalisedWebsite:
    domain: str
    """e.g. "ledgerline.io" — lowercase, no scheme, no "www.", no port or path."""
    url: str
    """Canonical homepage URL, e.g. "https://ledgerline.io"."""


def normalise_website(raw: str) -> NormalisedWebsite:
    value = (raw or "").strip()
    if not value:
        raise InvalidWebsiteError("Empty entry")
    if len(value) > MAX_URL_LENGTH:
        raise InvalidWebsiteError("URL is too long")
    if re.search(r"\s", value):
        raise InvalidWebsiteError("Contains spaces")

    candidate = value if _SCHEME_RE.match(value) else f"https://{value}"
    try:
        parts = urlsplit(candidate)
        host = parts.hostname  # lowercases and strips port/credentials
    except ValueError as exc:
        raise InvalidWebsiteError("Not a valid URL") from exc

    if parts.scheme.lower() not in {"http", "https"}:
        raise InvalidWebsiteError("Only http(s) websites are supported")
    if not host:
        raise InvalidWebsiteError("Not a valid URL")
    if parts.username or parts.password:
        raise InvalidWebsiteError("URLs with credentials are not accepted")

    host = host.rstrip(".")
    try:
        ipaddress.ip_address(host)
        raise InvalidWebsiteError("IP addresses are not accepted; use the company domain")
    except ValueError:
        pass  # not an IP — good

    if host.startswith("www."):
        host = host[4:]
    if not _HOSTNAME_RE.match(host):
        raise InvalidWebsiteError("Not a public domain name")

    return NormalisedWebsite(domain=host, url=f"https://{host}")


def name_from_domain(domain: str) -> str:
    """Placeholder display name until research finds the real one: 'ledger-line.io' -> 'Ledger Line'."""
    first = domain.split(".")[0]
    return " ".join(part.capitalize() for part in re.split(r"[-_]", first) if part) or domain


def same_site(host: str | None, domain: str) -> bool:
    """True if `host` is the company's domain or one of its subdomains (www., app., …)."""
    if not host:
        return False
    host = host.lower().rstrip(".")
    return host == domain or host.endswith("." + domain)


def canonical_page_url(url: str) -> str:
    """Drop fragment and default ports so the same page is not fetched twice."""
    parts = urlsplit(url)
    netloc = (parts.hostname or "").lower()
    if parts.port and parts.port not in (80, 443):
        netloc += f":{parts.port}"
    path = parts.path or "/"
    if len(path) > 1:
        path = path.rstrip("/")
    return f"{parts.scheme.lower()}://{netloc}{path}" + (f"?{parts.query}" if parts.query else "")
