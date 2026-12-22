"""The state object: every field the Outreach-to-Meeting workflow could ever need, fixed before the agent runs.

It lives in one place (outreach_threads.state). Every graph node reads it before acting and writes it back after,
so a fact the prospect gave ("push to 3:15") is a visibly filled field, not a line buried in a transcript, and a
step that failed can be resumed without redoing the ones that succeeded.

The six workflow fields:
    reply_status      no_reply | interested | not_interested | counter_proposed | needs_info | mixed | unclear
    calendar_checked  has check_calendar run since the prospect last asked for something
    times_proposed    the slots last sent to the prospect (label, start, minutes, text)
    reply_round       0 for the first proposal, +1 for every counter-proposal retry
    meeting_status    unscheduled | pending_confirmation | confirmed
    crm_logged        has the current outcome been written back to the CRM

Three memory fields the retries need:
    requested_time    the specific time the prospect asked for, if any (ISO, UTC)
    times_rejected    every slot already offered and turned down — never offered again
    pending           a tool that failed transiently and must run again next time (resume point)
    failures          {tool: count} — transient failures so far, against the retry table's caps
"""

from __future__ import annotations

from copy import deepcopy
from typing import Literal

ReplyStatus = Literal["no_reply", "interested", "not_interested", "counter_proposed", "needs_info", "mixed",
                      "unclear"]
MeetingStatus = Literal["unscheduled", "pending_confirmation", "confirmed"]

WORKFLOW_FIELDS = ("reply_status", "calendar_checked", "times_proposed", "reply_round", "meeting_status",
                   "crm_logged")


def initial() -> dict:
    return {
        "reply_status": "no_reply",
        "calendar_checked": False,
        "times_proposed": [],
        "reply_round": 0,
        "meeting_status": "unscheduled",
        "crm_logged": False,
        "answers_sent": 0,  # answers emailed so far (capped, so two bots cannot talk forever)
        "requested_time": None,
        "times_rejected": [],
        "pending": None,
        "failures": {},
        "calendar_event": None,  # the booked Google Calendar event (a move changes its time)
        "join_link": None,
        "reschedule_link": None,
    }


def load(raw: dict | None) -> dict:
    """The stored state with any field added since it was written filled with its starting value."""
    out = initial()
    out.update(deepcopy(raw or {}))
    return out


def changed(before: dict, after: dict) -> dict:
    """{field: [old, new]} for the fields a step changed — stored on every event."""
    return {k: [before.get(k), after.get(k)] for k in after if before.get(k) != after.get(k)}
