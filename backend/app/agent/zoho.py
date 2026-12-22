"""Zoho CRM: a copy of every CRM stage change the app makes.

The app's own record stays the one the agent works from. update_crm marks the conversation as changed, and `sync`
(the last step of each tick) copies it to Zoho: the prospect becomes a Lead, matched by email, and every change
adds a note. A Zoho outage therefore never blocks a booking; what failed is sent again on the next tick.

Sign-in is a Zoho "Self Client": ZOHO_CLIENT_ID, ZOHO_CLIENT_SECRET and a refresh token, which
scripts/zoho_connect.py gets once. Scopes: ZohoCRM.modules.leads.ALL, ZohoCRM.modules.notes.CREATE.
"""

from __future__ import annotations

import threading
import time
from collections.abc import Callable
from urllib.parse import urlsplit

import httpx
from sqlalchemy import or_, select, update
from sqlalchemy.orm import sessionmaker

from app.core.config import Settings, get_settings
from app.models import Company, OutreachThread
from app.models.enums import PipelineStage as P, ThreadStage

SCOPES = "ZohoCRM.modules.leads.ALL,ZohoCRM.modules.notes.CREATE"
MAX_ATTEMPTS = 5  # per stage change, when Zoho rejects the record itself
_BATCH = 50

# Zoho's standard Lead Status values. The exact app stage is always in the note.
LEAD_STATUS = {
    P.CONTACTED.value: "Attempted to Contact",
    P.INTERESTED.value: "Contacted",
    P.MEETING_BOOKED.value: "Pre-Qualified",
    P.NOT_INTERESTED.value: "Lost Lead",
    P.NO_REPLY.value: "Contact in Future",
    P.NEEDS_FOLLOW_UP.value: "Contact in Future",
}


class ZohoError(Exception):
    """`account`: the problem is Zoho or the sign-in, not this record, so the rest of the batch waits too."""

    def __init__(self, message: str, *, account: bool):
        super().__init__(message)
        self.message, self.account = message, account


def token_request(http: httpx.Client, accounts_url: str, **form: str) -> dict:
    """POST to Zoho's token endpoint. Zoho reports most failures as HTTP 200 with an `error` field."""
    try:
        r = http.post(f"{accounts_url.rstrip('/')}/oauth/v2/token", data=form)
        body = r.json()
    except httpx.HTTPError as exc:
        raise ZohoError("Zoho could not be reached.", account=True) from exc
    except ValueError as exc:
        raise ZohoError(f"Zoho sign-in failed (HTTP {r.status_code}).", account=True) from exc
    if r.status_code != 200 or not body.get("access_token"):
        raise ZohoError(f"Zoho refused the sign-in ({body.get('error') or f'HTTP {r.status_code}'}). Check "
                        "ZOHO_CLIENT_ID, ZOHO_CLIENT_SECRET, ZOHO_REFRESH_TOKEN and ZOHO_ACCOUNTS_URL.", account=True)
    return body


class ZohoClient:
    def __init__(self, *, client_id: str, client_secret: str, refresh_token: str, accounts_url: str,
                 timeout_s: float = 20.0, transport: httpx.BaseTransport | None = None):
        self._auth = {"client_id": client_id, "client_secret": client_secret, "refresh_token": refresh_token}
        self._accounts = accounts_url
        self._http = httpx.Client(timeout=timeout_s, transport=transport)
        self._token, self._api, self._expires = "", "", 0.0

    def _sign_in(self) -> None:
        body = token_request(self._http, self._accounts, grant_type="refresh_token", **self._auth)
        api = body.get("api_domain") or ""
        if urlsplit(api).scheme != "https":
            raise ZohoError("Zoho's sign-in reply had no API address.", account=True)
        self._token, self._api = body["access_token"], api.rstrip("/")
        self._expires = time.monotonic() + int(body.get("expires_in") or 3600) - 120

    def _post(self, path: str, payload: dict, *, method: str = "POST") -> str:
        """Send one record; returns its Zoho id."""
        for attempt in (1, 2):
            if time.monotonic() >= self._expires:
                self._sign_in()
            try:
                r = self._http.request(method, f"{self._api}/crm/v8/{path}", json=payload,
                                    headers={"Authorization": f"Zoho-oauthtoken {self._token}"})
            except httpx.HTTPError as exc:
                raise ZohoError("Zoho could not be reached.", account=True) from exc
            try:
                body = r.json() if r.content else {}
            except ValueError:
                body = {}
            if r.status_code == 401 and body.get("code") == "INVALID_TOKEN" and attempt == 1:
                self._expires = 0.0  # revoked early: sign in again, once
                continue
            break
        if r.status_code == 429 or r.status_code >= 500:
            raise ZohoError(f"Zoho is busy (HTTP {r.status_code}).", account=True)
        if r.status_code in (401, 403):
            raise ZohoError(f"Zoho refused access ({body.get('code') or r.status_code}). The refresh token needs the "
                            f"scopes {SCOPES}, and the user needs access to Leads.", account=True)
        row = (body.get("data") or [body])[0]
        if r.status_code >= 400 or row.get("status") != "success":  # a rejected record can come back as HTTP 202
            field = (row.get("details") or {}).get("api_name")
            raise ZohoError(f"Zoho rejected the record: {row.get('message') or r.status_code}"
                            f"{f' ({field})' if field else ''}.", account=False)
        return str(row["details"]["id"])

    def upsert_lead(self, *, name: str, email: str, company: str, website: str | None, status: str,
                    lead_id: str | None = None, shared_email: bool = False) -> str:
        """`shared_email`: one inbox stands in for several companies, so matching on the email would merge them into
        one lead. The first copy then adds a lead, and later ones update it by its id."""
        first, _, last = name.strip().rpartition(" ")
        lead = {"Last_Name": (last or email)[:80], "Email": email, "Company": company[:100], "Lead_Status": status}
        if first:
            lead["First_Name"] = first[:40]
        if website:
            lead["Website"] = website[:255]
        # trigger []: do not start the Zoho account's own automations (they could email the prospect).
        if shared_email:
            if lead_id:
                return self._post(f"Leads/{lead_id}", {"data": [lead], "trigger": []}, method="PUT")
            return self._post("Leads", {"data": [lead], "trigger": []})
        return self._post("Leads/upsert", {"data": [lead], "duplicate_check_fields": ["Email"], "trigger": []})

    def add_note(self, lead_id: str, text: str) -> None:
        self._post("Notes", {"data": [{"Parent_Id": {"module": {"api_name": "Leads"}, "id": lead_id},
                                       "Note_Title": "Sprinto reply agent", "Note_Content": text}]})


# ============================================================================ the sync step


def _pending():
    return or_(OutreachThread.zoho_synced_at.is_(None), OutreachThread.zoho_synced_at < OutreachThread.crm_changed_at)


def sync_status(t: OutreachThread) -> str | None:
    if t.crm_changed_at is None:
        return None
    if t.zoho_synced_at is not None and t.zoho_synced_at >= t.crm_changed_at:
        return "synced"
    return "failed" if t.zoho_attempts >= MAX_ATTEMPTS else "pending"


def sync(session_factory: sessionmaker, client: ZohoClient) -> tuple[int, list[str]]:
    """Copy stage changes Zoho does not have yet, oldest first. Returns how many were copied, and any errors."""
    done, errors = 0, []
    stand_in = (get_settings().company_email or "").lower()
    with session_factory() as db:
        rows = db.execute(
            select(OutreachThread.id, OutreachThread.prospect_name, OutreachThread.prospect_email,
                   OutreachThread.is_test, OutreachThread.zoho_lead_id, OutreachThread.crm_stage, OutreachThread.crm_note,
                   OutreachThread.crm_changed_at, Company.name.label("company"), Company.website_url)
            .join(Company, Company.id == OutreachThread.company_id)
            .where(OutreachThread.crm_changed_at.is_not(None), _pending(),
                   OutreachThread.zoho_attempts < MAX_ATTEMPTS,
                   OutreachThread.stage != ThreadStage.SUPERSEDED.value)
            .order_by(OutreachThread.crm_changed_at).limit(_BATCH)).all()
        db.commit()  # no transaction is held open while Zoho is called
        for t in rows:
            tid, who, changed = t.id, t.prospect_name, t.crm_changed_at
            keep = {"updated_at": OutreachThread.updated_at}  # copying is not activity in the conversation
            try:
                lead = client.upsert_lead(name=who, email=t.prospect_email, company=t.company, website=t.website_url,
                                          status=LEAD_STATUS[t.crm_stage],
                                          **({"lead_id": t.zoho_lead_id, "shared_email": True}
                                             if t.prospect_email == stand_in else {}))
                client.add_note(lead, f"{'[Test conversation] ' if t.is_test else ''}"
                                      f"{t.crm_stage.replace('_', ' ').capitalize()}: {t.crm_note or ''}".strip())
            except ZohoError as exc:
                errors.append(f"Zoho CRM: {exc.message}" if exc.account else f"Zoho CRM ({who}): {exc.message}")
                db.execute(update(OutreachThread).where(OutreachThread.id == tid).values(
                    zoho_error=exc.message, zoho_attempts=OutreachThread.zoho_attempts + (0 if exc.account else 1),
                    **keep), execution_options={"synchronize_session": False})
                db.commit()
                if exc.account:
                    break  # the others would fail the same way
                continue
            # `changed`, not now(): a stage change made while Zoho was answering is still pending afterwards.
            db.execute(update(OutreachThread).where(OutreachThread.id == tid).values(
                zoho_lead_id=lead, zoho_synced_at=changed, zoho_error=None, zoho_attempts=0, **keep),
                execution_options={"synchronize_session": False})
            db.commit()
            done += 1
    return done, errors


# ============================================================================ settings


def zoho_configured(settings: Settings | None = None) -> bool:
    s = settings or get_settings()
    return all((v or "").strip() for v in (s.zoho_client_id, s.zoho_client_secret, s.zoho_refresh_token))


_client: tuple[tuple, ZohoClient] | None = None
_lock = threading.Lock()


def build_zoho() -> ZohoClient | None:
    """None until Zoho is set up. One client is kept, because Zoho limits how often a token may be refreshed."""
    global _client
    s = get_settings()
    if not zoho_configured(s):
        return None
    key = (s.zoho_client_id.strip(), s.zoho_client_secret.strip(), s.zoho_refresh_token.strip(), s.zoho_accounts_url)
    with _lock:
        if _client is None or _client[0] != key:
            _client = key, ZohoClient(client_id=key[0], client_secret=key[1], refresh_token=key[2],
                                      accounts_url=key[3], timeout_s=s.zoho_timeout_seconds)
        return _client[1]


def get_zoho_factory() -> Callable[[], ZohoClient | None]:
    return build_zoho
