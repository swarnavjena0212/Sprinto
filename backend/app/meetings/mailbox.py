"""Clients' replies for the Meetings page, read from the Resend receiving inbox (the same one the reply agent
reads). Nothing is sent, labelled or deleted. Message bodies are untrusted data: they are passed to Gemini as data
to read, never as instructions."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from typing import Protocol

from app.agent.inbox import Inbox, InboxError, InboxNotConfiguredError, build_inbox
from app.core.config import Settings, get_settings

MAX_BODY_CHARS = 6000
SETUP = ("Reading replies uses your Resend receiving inbox. Set AGENT_REPLY_DOMAIN in backend/.env to your Resend "
         "receiving domain (Resend → Emails → Receiving), keep RESEND_API_KEY set, and restart the backend.")

MailboxNotConfiguredError = InboxNotConfiguredError  # 503 replies_not_configured
MailboxError = InboxError


@dataclass(frozen=True)
class Message:
    id: str
    sender: str  # bare address, lower case
    subject: str | None
    received_at: datetime
    body: str


class Mailbox(Protocol):
    def messages_from(self, sender: str, *, after: datetime, limit: int) -> list[Message]: ...


class ResendMailbox:
    """One inbox listing per check, shared by every meeting; full bodies are fetched only for matching mail."""

    def __init__(self, inbox: Inbox):
        self._inbox = inbox
        self._recent = None

    def messages_from(self, sender: str, *, after: datetime, limit: int) -> list[Message]:
        if self._recent is None:
            self._recent = self._inbox.recent()
        mine = sorted((e for e in self._recent if e.sender == sender.lower() and e.received_at > after),
                      key=lambda e: e.received_at, reverse=True)[:limit]
        return [Message(id=e.id, sender=e.sender, subject=e.subject or None, received_at=e.received_at,
                        body=e.body[:MAX_BODY_CHARS]) for e in (self._inbox.fetch(m) for m in mine)]


def mailbox_configured(settings: Settings | None = None) -> bool:
    return (settings or get_settings()).agent_reply_configured


def build_mailbox(settings: Settings | None = None) -> Mailbox:
    try:
        return ResendMailbox(build_inbox(settings))
    except InboxNotConfiguredError as exc:
        raise MailboxNotConfiguredError(SETUP) from exc


def get_mailbox_factory() -> Callable[[], Mailbox]:
    """FastAPI dependency returning a factory; tests override it with a fake mailbox."""
    return build_mailbox
