"""The Growth Lead's calendar (the app's own): check_calendar and the invite for book_meeting.

Free time = working hours (CALENDAR_* settings, in CALENDAR_TIMEZONE)
            − meetings already scheduled
            − times currently offered to another prospect (held, so two people are never offered the same slot).
With Google Calendar connected, whatever is on that calendar is taken out too (`external`: its busy times).
Nothing here sends anything or calls a model.
"""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.models import Meeting, OutreachThread
from app.models.enums import MeetingStatus, ThreadStage

_DAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")


@dataclass(frozen=True)
class Slot:
    start: datetime  # UTC
    minutes: int

    @property
    def end(self) -> datetime:
        return self.start + timedelta(minutes=self.minutes)


def tz(settings: Settings | None = None) -> ZoneInfo:
    return ZoneInfo((settings or get_settings()).calendar_timezone)


def label(start: datetime, minutes: int, settings: Settings | None = None) -> str:
    """'Tue 23 Dec, 11:00–11:30 IST' in the Growth Lead's time zone."""
    local = start.astimezone(tz(settings))
    end = local + timedelta(minutes=minutes)
    return f"{local:%a} {local.day} {local:%b}, {local:%H:%M}–{end:%H:%M} {local:%Z}"


def spoken(start: datetime, settings: Settings | None = None) -> str:
    """'Tuesday, 23 December at 11:00 am IST': how a person would write it in an email."""
    local = start.astimezone(tz(settings))
    clock = f"{local.hour % 12 or 12}:{local:%M} {'am' if local.hour < 12 else 'pm'}"
    return f"{local:%A}, {local.day} {local:%B} at {clock} {local:%Z}"


def _hhmm(value: str) -> time:
    h, m = value.split(":")
    return time(int(h), int(m))


def _workdays(s: Settings) -> set[str]:
    return {d.strip()[:3].lower() for d in s.calendar_workdays.split(",") if d.strip()}


def open_hours(day: date, settings: Settings | None = None) -> tuple[datetime, datetime] | None:
    """When meetings can start and must end on this day; None on a day off. Weekends can have their own hours."""
    s = settings or get_settings()
    if _DAYS[day.weekday()] not in _workdays(s):
        return None
    start, end = s.calendar_day_start, s.calendar_day_end
    if day.weekday() >= 5 and s.calendar_weekend_start and s.calendar_weekend_end:
        start, end = s.calendar_weekend_start, s.calendar_weekend_end
    return datetime.combine(day, _hhmm(start), tz(s)), datetime.combine(day, _hhmm(end), tz(s))


def _clock(value: str) -> str:
    t = _hhmm(value)
    return f"{t.hour % 12 or 12}{f':{t:%M}' if t.minute else ''} {'am' if t.hour < 12 else 'pm'}"


def hours_text(settings: Settings | None = None) -> str:
    """'weekdays from 3 pm to 5 pm and weekends from 11 am to 1 pm': the free hours, as said in an email."""
    s = settings or get_settings()
    days = _workdays(s)
    week, weekend = [d for d in _DAYS[:5] if d in days], [d for d in _DAYS[5:] if d in days]
    own = bool(s.calendar_weekend_start and s.calendar_weekend_end)
    name = {"mon": "Mondays", "tue": "Tuesdays", "wed": "Wednesdays", "thu": "Thursdays", "fri": "Fridays",
            "sat": "Saturdays", "sun": "Sundays"}
    parts = []
    if week:
        parts.append(f"{'weekdays' if len(week) == 5 else ', '.join(name[d] for d in week)} from "
                     f"{_clock(s.calendar_day_start)} to {_clock(s.calendar_day_end)}")
    if weekend:
        a, b = (s.calendar_weekend_start, s.calendar_weekend_end) if own else (s.calendar_day_start, s.calendar_day_end)
        parts.append(f"{'weekends' if len(weekend) == 2 else name[weekend[0]]} from {_clock(a)} to {_clock(b)}")
    return " and ".join(parts)


BOOKABLE_DAYS = 30  # check_calendar refuses dates further out: not bookable yet


Span = tuple[datetime, datetime]


def _busy(db: Session, *, exclude_thread_id: uuid.UUID | None,
          exclude_meeting_id: uuid.UUID | None = None) -> list[tuple[datetime, datetime]]:
    out = []
    q = select(Meeting).where(Meeting.status == MeetingStatus.SCHEDULED.value)
    if exclude_meeting_id is not None:
        q = q.where(Meeting.id != exclude_meeting_id)
    for m in db.scalars(q):
        out.append((m.current_start, m.current_start + timedelta(minutes=m.duration_minutes)))
    q = select(OutreachThread).where(OutreachThread.stage == ThreadStage.TIMES_OFFERED.value)
    if exclude_thread_id is not None:
        q = q.where(OutreachThread.id != exclude_thread_id)
    for t in db.scalars(q):  # times offered to another prospect are held for them
        for s in (t.state or {}).get("times_proposed") or []:
            start = datetime.fromisoformat(s["start"])
            out.append((start, start + timedelta(minutes=s["minutes"])))
    return out


def _overlaps(slot: Slot, busy: list[tuple[datetime, datetime]]) -> bool:
    return any(slot.start < b_end and b_start < slot.end for b_start, b_end in busy)


def is_free(db: Session, start: datetime, minutes: int, *, exclude_thread_id: uuid.UUID | None = None,
            exclude_meeting_id: uuid.UUID | None = None, external: Sequence[Span] = ()) -> bool:
    return not _overlaps(Slot(start, minutes), [*external, *_busy(db, exclude_thread_id=exclude_thread_id,
                                                                  exclude_meeting_id=exclude_meeting_id)])


def check_time(db: Session, start: datetime, *, now: datetime, exclude_thread_id: uuid.UUID | None = None,
               exclude_meeting_id: uuid.UUID | None = None, external: Sequence[Span] = (),
               settings: Settings | None = None) -> tuple[str, str]:
    """check_calendar(date): ("free" | "busy" | "not_bookable", why). Busy covers outside working hours and
    too-short notice as well as a clash; not_bookable is more than BOOKABLE_DAYS out or in the past."""
    s = settings or get_settings()
    minutes = s.calendar_meeting_minutes
    if start <= now or start > now + timedelta(days=BOOKABLE_DAYS):
        return "not_bookable", f"only times between now and {BOOKABLE_DAYS} days out can be booked"
    local = start.astimezone(tz(s))
    hours = open_hours(local.date(), s)
    if hours is None or local < hours[0] or local + timedelta(minutes=minutes) > hours[1]:
        return "busy", f"outside the free hours ({hours_text(s)})"
    if start < now + timedelta(hours=s.calendar_min_notice_hours):
        return "busy", f"less than {s.calendar_min_notice_hours} h notice"
    if not is_free(db, start, minutes, exclude_thread_id=exclude_thread_id, exclude_meeting_id=exclude_meeting_id,
                   external=external):
        return "busy", "another meeting or a time held for another prospect"
    return "free", "open in working hours"


def candidates(now: datetime, settings: Settings | None = None) -> list[Slot]:
    """Every working-hours slot from the minimum notice to the horizon, in order."""
    s = settings or get_settings()
    zone = tz(s)
    step = timedelta(minutes=s.calendar_meeting_minutes)
    earliest = now + timedelta(hours=s.calendar_min_notice_hours)
    day0: date = now.astimezone(zone).date()
    out: list[Slot] = []
    for i in range(s.calendar_horizon_days + 1):
        day = day0 + timedelta(days=i)
        hours = open_hours(day, s)
        if hours is None:
            continue
        cur, stop = hours
        while cur + step <= stop:
            start = cur.astimezone(UTC)
            if start >= earliest:
                out.append(Slot(start, s.calendar_meeting_minutes))
            cur += step
    return out


def check_calendar(db: Session, *, now: datetime | None = None, count: int | None = None,
                   near: datetime | None = None, exclude_thread_id: uuid.UUID | None = None,
                   exclude_meeting_id: uuid.UUID | None = None, avoid: set[str] | frozenset = frozenset(),
                   day: date | None = None, external: Sequence[Span] = (), settings: Settings | None = None) -> list[Slot]:
    """Free slots to offer. With `near` (a time the prospect asked for), the closest free slots, that exact time
    first when it is free. With `day` (they named only a day), slots spread over that day, or the closest ones when
    it has none. Otherwise one slot per day, rotating morning / midday / afternoon, so the prospect gets real choice
    instead of three back-to-back times."""
    s = settings or get_settings()
    now = now or datetime.now(UTC)
    count = count or s.calendar_slots_offered
    busy = [*external, *_busy(db, exclude_thread_id=exclude_thread_id, exclude_meeting_id=exclude_meeting_id)]
    free = [c for c in candidates(now, s) if not _overlaps(c, busy) and c.start.isoformat() not in avoid]
    if not free:
        return []
    if day is not None:
        same = [c for c in free if c.start.astimezone(tz(s)).date() == day]
        if same:
            last = len(same) - 1
            return [same[i] for i in sorted({round(k * last / (count - 1)) for k in range(count)})]
        near = datetime.combine(day, time(12), tz(s))
    if near is not None:
        return sorted(free, key=lambda c: (abs((c.start - near).total_seconds()), c.start))[:count]
    by_day: dict[date, list[Slot]] = {}
    for c in free:
        by_day.setdefault(c.start.astimezone(tz(s)).date(), []).append(c)
    picked: list[Slot] = []
    for i, (_day, slots) in enumerate(sorted(by_day.items())):
        if len(picked) >= count:
            break
        position = (0, 2, 1)[i % 3]  # morning, afternoon, midday
        picked.append(slots[min(len(slots) - 1, position * (len(slots) - 1) // 2)])
    if len(picked) < count:  # fewer free days than slots wanted: fill from what is left
        picked += [c for c in free if c not in picked][: count - len(picked)]
    return sorted(picked, key=lambda c: c.start)


# ----------------------------------------------------------------------------- invite


def _ics_text(value: str) -> str:
    return value.replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\n", "\\n")


def ics_invite(*, uid: str, start: datetime, minutes: int, title: str, description: str, organizer_name: str,
               organizer_email: str, attendee_name: str, attendee_email: str, sequence: int = 0) -> str:
    """A standard iCalendar invite (RFC 5545, METHOD:REQUEST) that Gmail, Outlook and Apple Calendar can add."""
    fmt = "%Y%m%dT%H%M%SZ"
    end = start + timedelta(minutes=minutes)
    lines = [
        "BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//Sprinto AI//Reply agent//EN", "CALSCALE:GREGORIAN",
        "METHOD:REQUEST", "BEGIN:VEVENT",
        f"UID:{uid}",
        f"DTSTAMP:{datetime.now(UTC):{fmt}}",
        f"DTSTART:{start.astimezone(UTC):{fmt}}",
        f"DTEND:{end.astimezone(UTC):{fmt}}",
        f"SUMMARY:{_ics_text(title)}",
        f"DESCRIPTION:{_ics_text(description)}",
        f"ORGANIZER;CN={_ics_text(organizer_name)}:mailto:{organizer_email}",
        f"ATTENDEE;CN={_ics_text(attendee_name)};ROLE=REQ-PARTICIPANT;PARTSTAT=NEEDS-ACTION;RSVP=TRUE:"
        f"mailto:{attendee_email}",
        "STATUS:CONFIRMED",
        f"SEQUENCE:{sequence}",  # a higher SEQUENCE moves the same event
        "END:VEVENT", "END:VCALENDAR",
    ]
    return "\r\n".join(lines) + "\r\n"
