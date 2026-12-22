"""Polite, bounded website retrieval.

What this module will do:
  - fetch public http(s) pages of the company's own website;
  - honour robots.txt (RFC 9309: 4xx → allowed, 5xx/unreachable → not allowed);
  - pause between requests to the same site;
  - cap redirects, timeouts and page size;
  - refuse hosts that resolve to private, loopback or link-local addresses (SSRF guard),
    re-checking on every redirect hop.

What it will never do: retry around a block, solve or evade CAPTCHAs or bot
challenges, send credentials or cookies, or follow a redirect to another site.
A blocked page is recorded as blocked — the reason is kept, nothing is bypassed.
"""

from __future__ import annotations

import hashlib
import ipaddress
import socket
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from urllib.parse import urljoin, urlsplit
from urllib.robotparser import RobotFileParser

import httpx

from app.core.config import Settings, get_settings
from app.models.enums import RetrievalStatus
from app.utils.url import same_site

Resolver = Callable[[str], list[str]]

_HTML_TYPES = ("text/html", "application/xhtml+xml")
# Markers of bot-challenge interstitials. Deliberately specific: a page that merely
# mentions reCAPTCHA in a contact form is still a normal page.
_CHALLENGE_MARKERS = (
    "cf-challenge",
    "challenge-platform",
    "px-captcha",
    "<title>just a moment",
    "<title>attention required",
    "<title>access denied",
    "<title>are you a robot",
    "verify you are human",
)


@dataclass
class FetchResult:
    url: str
    status: RetrievalStatus
    final_url: str | None = None
    http_status: int | None = None
    html: str | None = None
    failure_reason: str | None = None
    duration_ms: int = 0
    content_sha256: str | None = None
    fetched_at: datetime = field(default_factory=lambda: datetime.now(UTC))

    @property
    def ok(self) -> bool:
        return self.status == RetrievalStatus.RETRIEVED


def system_resolver(host: str) -> list[str]:
    infos = socket.getaddrinfo(host, None, proto=socket.IPPROTO_TCP)
    return sorted({info[4][0] for info in infos})


def _is_public(address: str) -> bool:
    ip = ipaddress.ip_address(address.split("%")[0])
    return ip.is_global and not ip.is_multicast


class WebsiteFetcher:
    """One fetcher per company run: it holds that site's robots rules and request pacing."""

    def __init__(
        self,
        domain: str,
        *,
        client: httpx.Client | None = None,
        resolver: Resolver = system_resolver,
        settings: Settings | None = None,
        sleep: Callable[[float], None] = time.sleep,
        content_types: tuple[str, ...] = _HTML_TYPES,
    ):
        self.domain = domain
        # Part 6 source adapters also read JSON job-board APIs and RSS feeds through the same
        # robots.txt / SSRF / pacing / size checks.
        self._content_types = content_types
        self.settings = settings or get_settings()
        self._resolver = resolver
        self._sleep = sleep
        self._owns_client = client is None
        self.client = client or httpx.Client(
            follow_redirects=False,  # every hop is checked by hand
            timeout=httpx.Timeout(
                self.settings.scraper_read_timeout_seconds, connect=self.settings.scraper_connect_timeout_seconds
            ),
            headers={
                "User-Agent": self.settings.scraper_user_agent,
                "Accept": "text/html,application/xhtml+xml;q=0.9,*/*;q=0.5",
                "Accept-Language": "en",
            },
        )
        # origin -> parser, None (robots.txt server error: disallow all) or a connection-failure reason
        self._robots: dict[str, RobotFileParser | str | None] = {}
        self._last_request: float | None = None

    # -- public -------------------------------------------------------------

    def fetch_page(self, url: str) -> FetchResult:
        started = time.perf_counter()
        result = self._fetch_page(url)
        result.duration_ms = int((time.perf_counter() - started) * 1000)
        return result

    def close(self) -> None:
        if self._owns_client:
            self.client.close()

    # -- internals ----------------------------------------------------------

    def _fetch_page(self, url: str) -> FetchResult:
        current = url
        for _hop in range(self.settings.scraper_max_redirects + 1):
            host = urlsplit(current).hostname
            if not same_site(host, self.domain):
                return FetchResult(url, RetrievalStatus.OFF_DOMAIN, final_url=current,
                                   failure_reason=f"Redirected to another website ({host}).")
            unsafe = self._unsafe_reason(host)
            if unsafe:
                return FetchResult(url, RetrievalStatus.UNSAFE_ADDRESS, final_url=current, failure_reason=unsafe)
            robots = self._robots_for(current)
            if isinstance(robots, str):
                return FetchResult(url, RetrievalStatus.FAILED, final_url=current, failure_reason=robots)
            if robots is None or not robots.can_fetch(self.settings.scraper_user_agent, current):
                reason = ("robots.txt could not be read (server error), so no pages are fetched."
                          if robots is None else "robots.txt does not allow this page for automated agents.")
                return FetchResult(url, RetrievalStatus.ROBOTS_DISALLOWED, final_url=current, failure_reason=reason)
            try:
                response = self._get(current)
            except httpx.TimeoutException:
                return FetchResult(url, RetrievalStatus.FAILED, final_url=current, failure_reason="Timed out.")
            except httpx.TransportError as exc:
                return FetchResult(url, RetrievalStatus.FAILED, final_url=current,
                                   failure_reason=f"Could not connect ({type(exc).__name__}).")

            if response.is_redirect:
                location = response.headers.get("location")
                response.close()
                if not location:
                    return FetchResult(url, RetrievalStatus.FAILED, final_url=current,
                                       http_status=response.status_code, failure_reason="Redirect without location.")
                current = urljoin(current, location)
                continue
            return self._read(url, current, response)

        return FetchResult(url, RetrievalStatus.FAILED, final_url=current, failure_reason="Too many redirects.")

    def _read(self, url: str, final_url: str, response: httpx.Response) -> FetchResult:
        code = response.status_code
        try:
            if code in (401, 407):
                return FetchResult(url, RetrievalStatus.LOGIN_REQUIRED, final_url, code, failure_reason="Login required.")
            if code in (403, 429):
                reason = "Access refused by the website (HTTP 403)." if code == 403 else "Rate limited (HTTP 429)."
                return FetchResult(url, RetrievalStatus.BLOCKED, final_url, code, failure_reason=reason)
            if code >= 400:
                return FetchResult(url, RetrievalStatus.FAILED, final_url, code, failure_reason=f"HTTP {code}.")

            content_type = response.headers.get("content-type", "").split(";")[0].strip().lower()
            if content_type and content_type not in self._content_types:
                return FetchResult(url, RetrievalStatus.NOT_HTML, final_url, code,
                                   failure_reason=f"Unexpected content type ({content_type}).")

            limit = self.settings.scraper_max_page_bytes
            declared = response.headers.get("content-length")
            if declared and declared.isdigit() and int(declared) > limit:
                return FetchResult(url, RetrievalStatus.TOO_LARGE, final_url, code, failure_reason="Page too large.")
            body = bytearray()
            for chunk in response.iter_bytes():
                body.extend(chunk)
                if len(body) > limit:
                    return FetchResult(url, RetrievalStatus.TOO_LARGE, final_url, code, failure_reason="Page too large.")
        except httpx.TimeoutException:
            return FetchResult(url, RetrievalStatus.FAILED, final_url, code, failure_reason="Timed out while reading.")
        except httpx.TransportError as exc:
            return FetchResult(url, RetrievalStatus.FAILED, final_url, code,
                               failure_reason=f"Connection dropped ({type(exc).__name__}).")
        finally:
            response.close()

        html = bytes(body).decode(response.encoding or "utf-8", errors="replace")
        lowered = html[:20_000].lower()
        if any(marker in lowered for marker in _CHALLENGE_MARKERS):
            # Short page dominated by a challenge: an anti-bot wall, not content. Not bypassed.
            return FetchResult(url, RetrievalStatus.BLOCKED, final_url, code,
                               failure_reason="Anti-bot or CAPTCHA page returned; not bypassed.")
        return FetchResult(
            url,
            RetrievalStatus.RETRIEVED,
            final_url,
            code,
            html=html,
            content_sha256=hashlib.sha256(bytes(body)).hexdigest(),
        )

    def _get(self, url: str) -> httpx.Response:
        self._pace()
        request = self.client.build_request("GET", url)
        return self.client.send(request, stream=True)

    def _pace(self) -> None:
        delay = self.settings.scraper_min_delay_seconds
        if self._last_request is not None and delay > 0:
            wait = delay - (time.monotonic() - self._last_request)
            if wait > 0:
                self._sleep(wait)
        self._last_request = time.monotonic()

    def _unsafe_reason(self, host: str | None) -> str | None:
        if not host:
            return "Missing host."
        try:
            addresses = self._resolver(host)
        except (socket.gaierror, UnicodeError, OSError):
            return None  # let the request fail naturally with a connection error
        if not addresses:
            return None
        if not all(_is_public(a) for a in addresses):
            return "Domain resolves to a private or local network address; not fetched."
        return None

    def _robots_for(self, url: str) -> RobotFileParser | str | None:
        parts = urlsplit(url)
        origin = f"{parts.scheme}://{parts.netloc}"
        if origin not in self._robots:
            self._robots[origin] = self._load_robots(origin)
        return self._robots[origin]

    def _load_robots(self, origin: str) -> RobotFileParser | str | None:
        parser = RobotFileParser()
        robots_url = f"{origin}/robots.txt"
        try:
            response = self._get(robots_url)
            try:
                # Follow at most a few same-site redirects for robots.txt itself.
                hops = 0
                while response.is_redirect and hops < 3:
                    target = urljoin(robots_url, response.headers.get("location", ""))
                    response.close()
                    if not same_site(urlsplit(target).hostname, self.domain):
                        parser.parse([])  # off-site robots: treat as no rules
                        return parser
                    response = self._get(target)
                    hops += 1
                code = response.status_code
                if 400 <= code < 500:
                    parser.parse([])  # RFC 9309: unavailable robots.txt → no restrictions
                    return parser
                if code >= 500 or response.is_redirect:
                    return None  # RFC 9309: unreachable → assume complete disallow
                text = response.read()[:500_000].decode("utf-8", errors="replace")
                parser.parse(text.splitlines())
                return parser
            finally:
                response.close()
        except httpx.TimeoutException:
            return "Timed out."
        except httpx.TransportError as exc:
            return f"Could not connect ({type(exc).__name__})."
        except httpx.HTTPError:
            return None
