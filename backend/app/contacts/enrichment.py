"""Email enrichment: Hunter.io calls with request logging, caching, and the rules for applying results.

Email *discovery* (finding an address) and email *verification* (checking deliverability) are separate
operations with separate requests, timestamps and statuses.

Rules:
- Only an address the provider reports as found on a public page is stored. A pattern-inferred address
  (`provenance: inferred`) is never stored — the platform does not keep guessed addresses.
- Only addresses on the company's own domain are kept (no webmail / personal addresses).
- An address is `not_checked` until a verification runs. The provider's verification status is stored as
  returned (`email_provider_status`) and mapped: valid → verified, invalid → invalid, accept_all → accept_all,
  webmail / disposable / unknown → unknown.
- A successful answer is reused for `hunter_cache_days` instead of calling the provider again.
"""

from __future__ import annotations

import hashlib
import json
import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import sessionmaker

from app.contacts.hunter import PROVIDER, HunterClient, HunterOutcome
from app.models import Contact, EnrichmentRequest
from app.models.enums import EmailVerificationStatus, ProviderStatus

VERIFICATION_MAP = {
    "valid": EmailVerificationStatus.VERIFIED,
    "invalid": EmailVerificationStatus.INVALID,
    "accept_all": EmailVerificationStatus.ACCEPT_ALL,
    "webmail": EmailVerificationStatus.UNKNOWN,
    "disposable": EmailVerificationStatus.UNKNOWN,
    "unknown": EmailVerificationStatus.UNKNOWN,
}
_CACHEABLE = (ProviderStatus.SUCCESS.value, ProviderStatus.NOT_FOUND.value)


def now() -> datetime:
    return datetime.now(UTC)


def request_key(operation: str, params: dict) -> str:
    """Identifies a request by operation and parameters (never the API key)."""
    raw = operation + "|" + json.dumps({k: str(v).strip().lower() for k, v in params.items()}, sort_keys=True)
    return hashlib.sha256(raw.encode()).hexdigest()


class Enrichment:
    def __init__(self, session_factory: sessionmaker, client: HunterClient | None, *, company_id: uuid.UUID,
                 execution_id: uuid.UUID | None = None, cache_days: int = 30):
        self.session_factory, self.client = session_factory, client
        self.company_id, self.execution_id, self.cache_days = company_id, execution_id, cache_days
        self.calls: list[dict] = []  # what happened in this run (for the run summary)

    @property
    def configured(self) -> bool:
        return self.client is not None

    def domain_search(self, domain: str) -> HunterOutcome:
        return self._run("domain_search", {"domain": domain}, None, lambda: self.client.domain_search(domain))

    def email_finder(self, contact_id: uuid.UUID, domain: str, first: str, last: str) -> HunterOutcome:
        return self._run("email_finder", {"domain": domain, "first_name": first, "last_name": last}, contact_id,
                         lambda: self.client.email_finder(domain, first, last))

    def email_verifier(self, contact_id: uuid.UUID, email: str, *, force: bool = False) -> HunterOutcome:
        return self._run("email_verifier", {"email": email}, contact_id, lambda: self.client.email_verifier(email),
                         use_cache=not force)

    def _run(self, operation: str, params: dict, contact_id, call, *, use_cache: bool = True) -> HunterOutcome:
        key = request_key(operation, params)
        with self.session_factory() as db:
            if use_cache and self.cache_days > 0:
                prior = db.scalar(select(EnrichmentRequest).where(
                    EnrichmentRequest.provider == PROVIDER, EnrichmentRequest.operation == operation,
                    EnrichmentRequest.request_key == key, EnrichmentRequest.status.in_(_CACHEABLE),
                    EnrichmentRequest.requested_at >= now() - timedelta(days=self.cache_days))
                    .order_by(EnrichmentRequest.requested_at.desc()).limit(1))
                if prior is not None:
                    self.calls.append({"operation": operation, "status": prior.status, "cached": True,
                                       "requested_at": prior.requested_at.isoformat()})
                    return HunterOutcome(prior.status, prior.http_status, dict(prior.result), prior.error)
        requested_at = now()
        outcome = call()
        with self.session_factory() as db:
            db.add(EnrichmentRequest(
                company_id=self.company_id, contact_id=contact_id, execution_id=self.execution_id, provider=PROVIDER,
                operation=operation, request_key=key, status=outcome.status, http_status=outcome.http_status,
                requested_at=requested_at, duration_ms=outcome.duration_ms,
                # A refused (451) answer is about a person who opted out: keep no data at all.
                result={} if outcome.status == ProviderStatus.REFUSED else outcome.data, error=outcome.error))
            db.commit()
        self.calls.append({"operation": operation, "status": outcome.status, "cached": False,
                           "http_status": outcome.http_status, "requested_at": requested_at.isoformat(),
                           "error": outcome.error})
        return outcome


# ============================================================================ applying results to a contact


def on_company_domain(email: str, domain: str) -> bool:
    host = email.rsplit("@", 1)[-1].lower().strip()
    domain = domain.lower().removeprefix("www.")
    return host == domain or host.endswith("." + domain)


def accept_found_email(contact: Contact, *, email: str | None, provenance: str | None, score: int | None,
                       source: str, domain: str, provider_status: str | None = None,
                       provider_checked_on: str | None = None) -> str | None:
    """Store a provider-found address on the contact. Returns why it was not stored, or None."""
    if not email:
        return "No address was returned."
    if (provenance or "found") not in ("found", "previously_found"):
        return ("The provider worked out an address from the company's email pattern (it was not seen on a public "
                "page). Guessed addresses are not stored.")
    if not on_company_domain(email, domain):
        return "The address is not on the company's own domain, so it was not stored."
    if contact.email and contact.email.lower() == email.lower():
        return None
    contact.email = email.strip()
    contact.email_source, contact.email_provenance, contact.email_provider_score = source, provenance or "found", score
    contact.email_discovered_at = now()
    contact.email_verification_status = EmailVerificationStatus.NOT_CHECKED.value
    contact.email_verification_provider = contact.email_provider_status = None
    contact.email_verification_score = contact.email_verified_at = None
    note = f"Found by {source.replace('_', ' ')}"
    if provenance == "previously_found":
        note += " (seen on a public page earlier, not in the last 90 days)"
    if provider_status:
        note += (f". The provider reported '{provider_status}'"
                 + (f" on {provider_checked_on}" if provider_checked_on else "")
                 + " when it indexed the address — run verification for a current result")
    contact.email_discovery_note = note + "."
    return None


def apply_finder(contact: Contact, outcome: HunterOutcome, domain: str) -> str:
    """Email discovery result → contact. Returns a short human-readable outcome."""
    if outcome.status == ProviderStatus.SUCCESS:
        reason = accept_found_email(contact, email=outcome.data.get("email"),
                                    provenance=outcome.data.get("provenance"), score=outcome.data.get("score"),
                                    source="hunter_email_finder", domain=domain,
                                    provider_status=(outcome.data.get("verification") or {}).get("status"),
                                    provider_checked_on=(outcome.data.get("verification") or {}).get("date"))
        if reason is None:
            return "found"
        if not contact.email:
            contact.email_verification_status = EmailVerificationStatus.UNAVAILABLE.value
        contact.email_discovery_note = reason
        return "not_stored"
    if outcome.status in (ProviderStatus.NOT_FOUND.value, ProviderStatus.REFUSED.value):
        if not contact.email:
            contact.email_verification_status = EmailVerificationStatus.UNAVAILABLE.value
        contact.email_discovery_note = (outcome.error if outcome.status == ProviderStatus.REFUSED
                                        else "Hunter.io found no professional address for this person.")
        return outcome.status
    contact.email_discovery_note = f"Email discovery did not complete: {outcome.error or outcome.status}."
    return "error"


def apply_verification(contact: Contact, outcome: HunterOutcome) -> str:
    """Verification result → contact. The provider's own status is preserved; nothing is assumed."""
    if outcome.status == ProviderStatus.REFUSED:
        # The person asked the provider to stop processing their data: stop processing it here too.
        contact.email = contact.email_source = contact.email_provenance = None
        contact.email_provider_score = contact.email_discovered_at = None
        contact.email_verification_status = EmailVerificationStatus.UNAVAILABLE.value
        contact.email_provider_status = contact.email_verification_provider = None
        contact.email_verification_score = contact.email_verified_at = None
        contact.email_discovery_note = outcome.error
        return outcome.status
    if outcome.status != ProviderStatus.SUCCESS:
        return outcome.status  # contact keeps its previous verification status
    raw = (outcome.data.get("status") or "").lower() or None
    contact.email_provider_status = raw
    contact.email_verification_status = VERIFICATION_MAP.get(raw, EmailVerificationStatus.UNKNOWN).value
    contact.email_verification_provider = PROVIDER
    contact.email_verification_score = outcome.data.get("score")
    contact.email_verified_at = now()
    return contact.email_verification_status
