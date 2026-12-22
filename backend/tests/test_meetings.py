"""Meetings: booking, reading replies (fake mailbox, fake Gemini), and accepting / ignoring a new time."""

from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import text

from app.main import app
from app.agent.inbox import InboundEmail
from app.meetings.mailbox import Message, ResendMailbox, get_mailbox_factory
from app.models import Company, Contact
from app.qualification.llm import LLMUnavailableError, get_llm_provider_factory
from tests.fakellm import FakeProvider, failing

START = datetime(2030, 1, 15, 10, 0, tzinfo=UTC)


class FakeInbox:
    def __init__(self, *messages: Message):
        self.messages = list(messages)
        self.queries: list[str] = []

    def messages_from(self, sender, *, after, limit):
        self.queries.append(sender)
        return [m for m in self.messages if m.sender == sender and m.received_at > after][:limit]


def mail(id_, body, sender="dana@ledgerline.example", minutes_ago=5):
    return Message(id=id_, sender=sender, subject="Re: Intro call", body=body,
                        received_at=datetime.now(UTC) - timedelta(minutes=minutes_ago))


@pytest.fixture(autouse=True)
def _wire():
    yield
    for dep in (get_mailbox_factory, get_llm_provider_factory):
        app.dependency_overrides.pop(dep, None)


def use(inbox, provider):
    app.dependency_overrides[get_mailbox_factory] = lambda: (lambda: inbox)
    app.dependency_overrides[get_llm_provider_factory] = lambda: (lambda: provider)


def book(client, **kw):
    body = {"start": START.isoformat(), "person_name": "Dana Reyes", "person_email": "Dana@Ledgerline.example",
            "title": "Intro call", **kw}
    r = client.post("/api/v1/meetings", json=body)
    assert r.status_code == 201, r.text
    return r.json()


def backdate(db, meeting_id, minutes=60):
    """Bookings happen 'now'; move created_at back so the fake emails arrive after the booking."""
    db.execute(text("UPDATE meetings SET created_at = now() - make_interval(mins => :m) WHERE id = :id"),
               {"m": minutes, "id": meeting_id})
    db.commit()


def test_book_with_person_or_contact(client, db):
    m = book(client)
    assert m["person_email"] == "dana@ledgerline.example" and m["original_start"] == m["current_start"]
    assert m["rescheduled"] is False and m["requests"] == []
    c = Company(name="Ledgerline", website_url="https://ledgerline.example", domain="ledgerline.example")
    db.add(c)
    db.flush()
    no_email = Contact(company_id=c.id, person_key="sam", full_name="Sam Lee", job_title="CTO")
    with_email = Contact(company_id=c.id, person_key="ana", full_name="Ana Diaz", job_title="CISO",
                         email="ana@ledgerline.example")
    db.add_all([no_email, with_email])
    db.commit()
    r = client.post("/api/v1/meetings", json={"start": START.isoformat(), "contact_id": str(no_email.id)})
    assert r.status_code == 409 and r.json()["error"]["code"] == "contact_has_no_email"
    m2 = client.post("/api/v1/meetings", json={"start": START.isoformat(), "contact_id": str(with_email.id)}).json()
    assert m2["person_name"] == "Ana Diaz" and m2["company_name"] == "Ledgerline" and m2["person_title"] == "CISO"
    r = client.post("/api/v1/meetings", json={"start": START.isoformat()})
    assert r.status_code == 422


def test_delay_request_is_pending_until_accepted_and_original_time_is_kept(client, db):
    m = book(client)
    backdate(db, m["id"])
    inbox = FakeInbox(mail("m1", "Hi, could we push the call by 15 minutes? Something came up.\n\nThanks, Dana"),
                      mail("m2", "Looking forward to it!", minutes_ago=3))
    provider = FakeProvider(
        lambda p: {"asks_to_move": True, "delay_minutes": 15, "quote": "could we push the call by 15 minutes?",
                   "explanation": "Asks to start 15 minutes later."},
        lambda p: {"asks_to_move": False, "delay_minutes": None, "quote": "", "explanation": "No change asked."})
    use(inbox, provider)
    out = client.post("/api/v1/meetings/check-replies").json()
    assert out["emails_read"] == 2 and out["new_requests"] == 1 and out["errors"] == []
    meeting = out["meetings"]["items"][0]
    pending = [r for r in meeting["requests"] if r["status"] == "pending"]
    assert len(pending) == 1 and pending[0]["requested_delay_minutes"] == 15
    assert datetime.fromisoformat(pending[0]["proposed_start"]) == START + timedelta(minutes=15)
    assert pending[0]["email_excerpt"] == "could we push the call by 15 minutes?"
    # Nothing changes until accepted.
    assert meeting["current_start"] == meeting["original_start"]
    # Already-read emails are not sent to Gemini again.
    client.post("/api/v1/meetings/check-replies")
    assert len(provider.calls) == 2
    accepted = client.post(f"/api/v1/meetings/requests/{pending[0]['id']}/accept").json()
    new = datetime.fromisoformat(accepted["current_start"].replace("Z", "+00:00"))
    assert new == START + timedelta(minutes=15) and accepted["rescheduled"] is True
    assert datetime.fromisoformat(accepted["original_start"].replace("Z", "+00:00")) == START
    r = client.post(f"/api/v1/meetings/requests/{pending[0]['id']}/ignore")
    assert r.status_code == 409 and r.json()["error"]["code"] == "already_decided"
    # The time first booked cannot be rewritten, even directly in the database.
    with pytest.raises(Exception):
        db.execute(text("UPDATE meetings SET original_start = now()"))
        db.flush()
    db.rollback()


def test_ignored_request_keeps_time_and_invented_quotes_are_dropped(client, db):
    m = book(client)
    backdate(db, m["id"])
    use(FakeInbox(mail("m1", "Can we start half an hour later?")),
        FakeProvider(lambda p: {"asks_to_move": True, "delay_minutes": 30, "quote": "Please delay by 30 min.",
                                "explanation": "Asks to start 30 minutes later."}))
    meeting = client.post("/api/v1/meetings/check-replies").json()["meetings"]["items"][0]
    req = meeting["requests"][0]
    assert req["requested_delay_minutes"] == 30 and req["email_excerpt"] is None  # quote not in the email
    out = client.post(f"/api/v1/meetings/requests/{req['id']}/ignore").json()
    assert out["current_start"] == out["original_start"] and out["requests"][0]["status"] == "ignored"


def test_other_senders_unclear_amounts_and_failures(client, db):
    m = book(client)
    backdate(db, m["id"])
    inbox = FakeInbox(mail("x", "Push it by 10 min", sender="someone@else.example"),
                      mail("m1", "Could we move it a bit later?"))
    use(inbox, FakeProvider(failing(LLMUnavailableError("t"))))
    out = client.post("/api/v1/meetings/check-replies").json()
    assert out["emails_read"] == 0 and len(out["errors"]) == 1  # not stored: read again next time
    use(inbox, FakeProvider(lambda p: {"asks_to_move": True, "delay_minutes": None, "quote": "", "explanation": ""}))
    out = client.post("/api/v1/meetings/check-replies").json()
    req = out["meetings"]["items"][0]["requests"][0]
    assert out["emails_read"] == 1 and req["status"] == "no_request" and req["proposed_start"] is None
    assert "not clear" in req["explanation"]


def test_check_needs_the_resend_inbox(client, db):
    book(client)
    r = client.post("/api/v1/meetings/check-replies")
    assert r.status_code == 503 and r.json()["error"]["code"] == "replies_not_configured"
    body = client.get("/api/v1/meetings").json()
    assert body["replies_configured"] is False and "AGENT_REPLY_DOMAIN" in body["replies_setup"]


def test_resend_mailbox_reads_one_listing_and_only_that_persons_mail():
    now = datetime.now(UTC)

    class Inbox:
        listings = 0

        def recent(self):
            Inbox.listings += 1
            return [InboundEmail("a", "dana@ledgerline.example", ("x@in",), "Re", now, None, ""),
                    InboundEmail("b", "other@else.example", ("x@in",), "Hi", now, None, ""),
                    InboundEmail("c", "dana@ledgerline.example", ("x@in",), "Old", now - timedelta(days=9), None, "")]

        def fetch(self, e):
            return InboundEmail(e.id, e.sender, e.to, e.subject, e.received_at, None, "Can we push by 20 minutes?")

    box = ResendMailbox(Inbox())
    [msg] = box.messages_from("Dana@Ledgerline.example", after=now - timedelta(days=1), limit=5)
    assert (msg.id, msg.body) == ("a", "Can we push by 20 minutes?")
    assert box.messages_from("other@else.example", after=now - timedelta(days=1), limit=5)[0].id == "b"
    assert Inbox.listings == 1
