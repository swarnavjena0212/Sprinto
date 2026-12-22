"""Hunter.io API v2 client (Domain Search, Email Finder, Email Verifier).

- The key is sent in the `X-API-KEY` header, never in a URL, and is never logged or stored.
- Status codes per Hunter's documentation: 403 = rate limit (retried with backoff), 429 = usage limit for the
  plan (not retried), 451 = the person asked Hunter to stop processing their data (we stop too),
  202 = verification still running (polled a few times, then reported as pending), 222 = SMTP failure.
- Responses are reduced to the professional fields the platform uses: no phone numbers or social handles.
"""

from __future__ import annotations

import logging
import random
import time
from dataclasses import dataclass, field

import httpx

from app.core.config import Settings, get_settings
from app.models.enums import ProviderStatus

logger = logging.getLogger("app.contacts.hunter")

PROVIDER = "hunter"


@dataclass
class HunterOutcome:
    status: str  # ProviderStatus value
    http_status: int | None = None
    data: dict = field(default_factory=dict)
    error: str | None = None
    duration_ms: int = 0
    attempts: int = 0


def _source(s: dict) -> dict:
    return {k: s.get(k) for k in ("uri", "extracted_on", "last_seen_on", "still_on_page")}


def _sanitise_person(e: dict) -> dict:
    return {
        "value": e.get("value"), "type": e.get("type"), "provenance": e.get("provenance"),
        "confidence": e.get("confidence"), "first_name": e.get("first_name"), "last_name": e.get("last_name"),
        "position": e.get("position"), "department": e.get("department"), "seniority": e.get("seniority"),
        "linkedin": e.get("linkedin"), "verification": e.get("verification") or {},
        "sources": [_source(s) for s in (e.get("sources") or [])[:5]],
    }


def sanitise(operation: str, data: dict | list) -> dict:
    if operation == "discover":
        return {"companies": [{"domain": c.get("domain"), "name": c.get("organization"),
                               "people": (c.get("emails_count") or {}).get("personal") or 0}
                              for c in data or [] if c.get("domain")]}
    if operation == "domain_search":
        return {"organization": data.get("organization"), "accept_all": data.get("accept_all"),
                "emails": [_sanitise_person(e) for e in data.get("emails") or []]}
    if operation == "email_finder":
        return {"email": data.get("email"), "score": data.get("score"), "provenance": data.get("provenance"),
                "position": data.get("position"), "accept_all": data.get("accept_all"),
                "linkedin_url": data.get("linkedin_url"), "verification": data.get("verification") or {},
                "sources": [_source(s) for s in (data.get("sources") or [])[:5]]}
    if operation == "email_verifier":
        return {k: data.get(k) for k in ("email", "status", "score", "accept_all", "block", "smtp_check", "regexp",
                                         "webmail", "disposable", "gibberish", "verification")}
    return {}


class HunterClient:
    name = PROVIDER

    def __init__(self, api_key: str, *, base_url: str = "https://api.hunter.io/v2", timeout_s: float = 25.0,
                 max_attempts: int = 3, transport: httpx.BaseTransport | None = None, sleep=time.sleep,
                 pending_polls: int = 2):
        if not api_key:
            raise ValueError("HunterClient needs an API key")
        self._client = httpx.Client(base_url=base_url, timeout=timeout_s, transport=transport,
                                    headers={"X-API-KEY": api_key, "Accept": "application/json"})
        self._max_attempts = max_attempts
        self._sleep = sleep
        self._pending_polls = pending_polls

    def close(self) -> None:
        self._client.close()

    # ---------------------------------------------------------------- operations
    def domain_search(self, domain: str, *, limit: int = 10) -> HunterOutcome:
        return self._call("domain_search", "/domain-search", {
            "domain": domain, "type": "personal", "provenance": "found", "limit": limit,
            "department": "executive,it,management,legal,operations"})

    def discover(self, filters: dict) -> HunterOutcome:
        """Companies matching filters (industry, headcount, location, keywords). Hunter does not charge for this."""
        return self._call("discover", "/discover", filters, method="POST")

    def email_finder(self, domain: str, first_name: str, last_name: str) -> HunterOutcome:
        out = self._call("email_finder", "/email-finder",
                         {"domain": domain, "first_name": first_name, "last_name": last_name})
        if out.status == ProviderStatus.SUCCESS and not out.data.get("email"):
            out.status = ProviderStatus.NOT_FOUND.value
        return out

    def email_verifier(self, email: str) -> HunterOutcome:
        return self._call("email_verifier", "/email-verifier", {"email": email})

    # ---------------------------------------------------------------- transport
    def _call(self, operation: str, path: str, params: dict, *, method: str = "GET") -> HunterOutcome:
        started = time.perf_counter()
        attempts = polls = 0
        while True:
            attempts += 1
            try:
                r = (self._client.post(path, json=params) if method == "POST" else
                     self._client.get(path, params=params))
            except httpx.TimeoutException:
                outcome = HunterOutcome(ProviderStatus.FAILED.value, error="Hunter.io did not respond in time.")
            except httpx.HTTPError as exc:
                outcome = HunterOutcome(ProviderStatus.FAILED.value,
                                        error=f"Could not reach Hunter.io ({type(exc).__name__}).")
            else:
                outcome = self._interpret(operation, r)
                if outcome.status == ProviderStatus.PENDING and polls < self._pending_polls:
                    polls += 1
                    attempts -= 1  # Hunter counts a polled verification once
                    self._sleep(3.0)
                    continue
            retryable = outcome.status == ProviderStatus.RATE_LIMITED or (
                outcome.status == ProviderStatus.FAILED and (outcome.http_status is None or outcome.http_status >= 500))
            if retryable and attempts < self._max_attempts:
                base = 2.0 if outcome.status == ProviderStatus.RATE_LIMITED else 1.0
                self._sleep(base * 2 ** (attempts - 1) + random.uniform(0, 0.5))
                continue
            outcome.attempts = attempts
            outcome.duration_ms = int((time.perf_counter() - started) * 1000)
            logger.info("Hunter %s -> %s (http %s, %d attempt(s), %d ms)", operation, outcome.status,
                        outcome.http_status, attempts, outcome.duration_ms)
            return outcome

    @staticmethod
    def _interpret(operation: str, r: httpx.Response) -> HunterOutcome:
        code = r.status_code
        try:
            body = r.json()
        except ValueError:
            body = {}
        errors = body.get("errors") if isinstance(body, dict) else None
        detail = None
        if isinstance(errors, list) and errors and isinstance(errors[0], dict):
            detail = errors[0].get("details") or errors[0].get("id")
        if code == 200:
            return HunterOutcome(ProviderStatus.SUCCESS.value, code, sanitise(operation, body.get("data") or {}))
        if code == 202:
            return HunterOutcome(ProviderStatus.PENDING.value, code,
                                 error="Hunter.io is still verifying this address; try again shortly.")
        if code == 222:
            return HunterOutcome(ProviderStatus.FAILED.value, code,
                                 error="The mail server gave an unexpected response; Hunter.io suggests retrying later.")
        if code == 403:
            return HunterOutcome(ProviderStatus.RATE_LIMITED.value, code, error="Hunter.io rate limit reached.")
        if code == 429:
            return HunterOutcome(ProviderStatus.QUOTA_EXCEEDED.value, code,
                                 error="Hunter.io usage limit for this plan has been reached.")
        if code == 451:
            return HunterOutcome(ProviderStatus.REFUSED.value, code,
                                 error="This person asked not to have their data processed; nothing was stored.")
        if code == 401:
            return HunterOutcome(ProviderStatus.FAILED.value, code, error="Hunter.io rejected the API key.")
        if code == 404:
            return HunterOutcome(ProviderStatus.NOT_FOUND.value, code, error=detail)
        if code == 400:
            return HunterOutcome(ProviderStatus.FAILED.value, code, error=f"Hunter.io rejected the request ({detail}).")
        return HunterOutcome(ProviderStatus.FAILED.value, code, error=f"Hunter.io error (HTTP {code}).")


def build_hunter_client(settings: Settings | None = None) -> HunterClient | None:
    """None when no key is configured — contact discovery then runs without email enrichment."""
    settings = settings or get_settings()
    if not settings.hunter_api_key:
        return None
    return HunterClient(settings.hunter_api_key, base_url=settings.hunter_base_url,
                        timeout_s=settings.hunter_timeout_seconds, max_attempts=settings.hunter_max_attempts)


def get_hunter_client_factory():
    """FastAPI dependency; tests override it with a client on a mocked transport."""
    return build_hunter_client
