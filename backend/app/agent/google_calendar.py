"""Google Calendar for the reply agent: when you are busy, and the booking itself.

Connect it once with scripts/google_connect.py (GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET of a "Desktop app" client in
backend/.env; the script signs you in and saves GOOGLE_REFRESH_TOKEN). The agent offers times inside CALENDAR_* working
hours when nothing is on the calendar, creates the event with a Google Meet link, and Google emails the invite.
A move changes the time of the same event: nothing is cancelled.

Google does not refuse a clash, so book() looks at the calendar again right before it writes.
"""

from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from functools import lru_cache
from urllib.parse import quote

import httpx

from app.core.config import Settings, get_settings

AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
API = "https://www.googleapis.com/calendar/v3"
SCOPES = ("https://www.googleapis.com/auth/calendar.events", "https://www.googleapis.com/auth/calendar.freebusy")
_BUSY_REASONS = {"rateLimitExceeded", "userRateLimitExceeded", "quotaExceeded", "backendError"}

Span = tuple[datetime, datetime]


class CalendarError(Exception):
    def __init__(self, message: str, *, transient: bool, status: int | None = None):
        super().__init__(message)
        self.message, self.transient, self.status = message, transient, status


class SlotTaken(CalendarError):
    """Something else is on the calendar at that time."""


@dataclass(frozen=True)
class Booking:
    event_id: str
    join_url: str | None


def without(spans: list[Span], cut: Span | None) -> list[Span]:
    """The busy times minus one of them (the meeting being moved must not block its own new time)."""
    if cut is None:
        return spans
    out = []
    for start, end in spans:
        out += [(a, b) for a, b in ((start, min(end, cut[0])), (max(start, cut[1]), end)) if a < b]
    return out


def token_request(http: httpx.Client, **form: str) -> dict:
    """One call to Google's sign-in server. Its error texts never contain the secrets."""
    try:
        r = http.post(TOKEN_URL, data=form)
        body = r.json()
    except (httpx.HTTPError, ValueError) as exc:
        raise CalendarError("Google's sign-in server could not be reached.", transient=True) from exc
    if r.status_code == 200 and body.get("access_token"):
        return body
    error = str(body.get("error") or f"HTTP {r.status_code}")
    if error == "invalid_grant":
        raise CalendarError("The Google sign-in has expired or was withdrawn. Run scripts/google_connect.py again.",
                            transient=False, status=r.status_code)
    raise CalendarError(f"Google refused the sign-in ({error}).",
                        transient=r.status_code == 429 or r.status_code >= 500, status=r.status_code)


class GoogleCalendar:
    def __init__(self, *, client_id: str, client_secret: str, refresh_token: str, calendar_id: str = "primary",
                 timeout_s: float = 20.0, transport: httpx.BaseTransport | None = None):
        self._grant = {"client_id": client_id, "client_secret": client_secret, "refresh_token": refresh_token,
                       "grant_type": "refresh_token"}
        self._id = calendar_id
        self._http = httpx.Client(timeout=timeout_s, transport=transport)
        self._token, self._until = "", 0.0

    # ------------------------------------------------------------------ http

    def _call(self, method: str, path: str, *, fresh: bool = False, **kw) -> dict:
        if fresh or time.monotonic() >= self._until:
            body = token_request(self._http, **self._grant)
            self._token = body["access_token"]
            self._until = time.monotonic() + int(body.get("expires_in", 3600)) - 120
        try:
            r = self._http.request(method, API + path, headers={"Authorization": f"Bearer {self._token}"}, **kw)
        except httpx.HTTPError as exc:
            raise CalendarError("Google Calendar could not be reached.", transient=True) from exc
        if r.status_code == 401 and not fresh:
            return self._call(method, path, fresh=True, **kw)
        try:
            body = r.json() if r.content else {}
        except ValueError:
            body = {}
        if r.is_success:
            return body
        err = body.get("error") if isinstance(body.get("error"), dict) else {}
        reasons = {e.get("reason") for e in err.get("errors") or []}
        if r.status_code == 429 or r.status_code >= 500 or reasons & _BUSY_REASONS:
            raise CalendarError(f"Google Calendar is busy (HTTP {r.status_code}).", transient=True,
                                status=r.status_code)
        raise CalendarError(f"Google Calendar refused the request (HTTP {r.status_code}). {err.get('message', '')}"
                            .strip(), transient=False, status=r.status_code)

    @property
    def _events(self) -> str:
        return f"/calendars/{quote(self._id, safe='')}/events"

    # ------------------------------------------------------------------ what the agent uses

    def busy(self, start: datetime, end: datetime) -> list[Span]:
        """The times (UTC) something is on the calendar between start and end."""
        data = self._call("POST", "/freeBusy", json={"timeMin": _z(start), "timeMax": _z(end),
                                                     "items": [{"id": self._id}]})
        found = next(iter((data.get("calendars") or {}).values()), None)
        if found is None or found.get("errors"):  # never mistake "could not look" for "free"
            raise CalendarError(f"Google Calendar did not show the calendar '{self._id}'. Check GOOGLE_CALENDAR_ID.",
                                transient=False)
        return [(_parse(b["start"]), _parse(b["end"])) for b in found.get("busy", [])]

    def book(self, *, event_id: str, start: datetime, minutes: int, title: str, description: str, name: str,
             email: str, timezone: str, moving: Span | None = None) -> Booking:
        """Create the event, or move it when it exists. Safe to repeat: the same event_id is the same event."""
        end = start + timedelta(minutes=minutes)
        if any(a < end and start < b for a, b in without(self.busy(start, end), moving)):
            mine = self._find(event_id)  # a repeat after a timeout finds its own booking there
            if mine and _parse(mine["start"]["dateTime"]) == start:
                return self._booking(mine)
            raise SlotTaken("Something else is on the calendar at that time.", transient=False)
        event = {"status": "confirmed", "summary": title, "description": description,
                 "start": {"dateTime": _z(start), "timeZone": timezone},
                 "end": {"dateTime": _z(end), "timeZone": timezone},
                 "attendees": [{"email": email, "displayName": name}]}
        params = {"sendUpdates": "all", "conferenceDataVersion": 1}
        meet = {"createRequest": {"requestId": event_id, "conferenceSolutionKey": {"type": "hangoutsMeet"}}}
        if moving is None:
            try:
                return self._booking(self._call("POST", self._events, params=params,
                                                json={**event, "id": event_id, "conferenceData": meet}))
            except CalendarError as exc:
                if exc.status != 409:  # 409: this event was made before (a cancelled one keeps its id)
                    raise
        return self._booking(self._call("PATCH", f"{self._events}/{event_id}", params=params, json=event))

    def _find(self, event_id: str) -> dict | None:
        try:
            event = self._call("GET", f"{self._events}/{event_id}")
        except CalendarError as exc:
            if exc.status in (404, 410):
                return None
            raise
        return event if event.get("status") != "cancelled" else None

    def _booking(self, event: dict) -> Booking:
        if not event.get("hangoutLink"):  # Google may add the Meet link a moment later
            try:
                event = self._find(event["id"]) or event
            except CalendarError:
                pass  # the event exists; the link is also in Google's own invite
        return Booking(event["id"], event.get("hangoutLink"))


def _z(dt: datetime) -> str:
    return dt.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _parse(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00")).astimezone(UTC)


# ----------------------------------------------------------------------------- setup


def google_configured(settings: Settings | None = None) -> bool:
    s = settings or get_settings()
    return all((x or "").strip() for x in (s.google_client_id, s.google_client_secret, s.google_refresh_token))


def build_google_calendar(settings: Settings | None = None) -> GoogleCalendar | None:
    """None when Google is not connected: the agent then uses the app's own calendar and emails an .ics invite."""
    s = settings or get_settings()
    if not google_configured(s):
        return None
    return _client(s.google_client_id.strip(), s.google_client_secret.strip(), s.google_refresh_token.strip(),
                   s.google_calendar_id.strip() or "primary", s.google_timeout_seconds)


@lru_cache(maxsize=1)
def _client(client_id: str, client_secret: str, refresh_token: str, calendar_id: str,
            timeout_s: float) -> GoogleCalendar:
    """Kept, so the sign-in and the connection are reused from one reply to the next."""
    return GoogleCalendar(client_id=client_id, client_secret=client_secret, refresh_token=refresh_token,
                          calendar_id=calendar_id, timeout_s=timeout_s)


def get_calendar_factory() -> Callable[[], GoogleCalendar | None]:
    """FastAPI dependency returning a factory; tests override it with a fake."""
    return build_google_calendar
