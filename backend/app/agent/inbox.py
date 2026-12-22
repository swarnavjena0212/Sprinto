"""Prospects' replies, read from Resend's receiving API (polling, so it works on localhost without a webhook).

    GET /emails/receiving        newest received emails (metadata only)
    GET /emails/receiving/{id}   one email's text, HTML and headers

Each cold email carries Reply-To r-<token>@AGENT_REPLY_DOMAIN, so the address a reply arrived at names its
conversation even if the prospect changes the subject line. Errors are reduced to a safe message.
"""

from __future__ import annotations

import base64
import html as html_lib
import re
from dataclasses import dataclass
from datetime import datetime
from functools import lru_cache
from email.utils import parseaddr
from typing import Protocol

import httpx

from app.core.config import Settings, get_settings
from app.core.errors import AppError

MAX_BODY_CHARS = 8000
_TOKEN = re.compile(r"^r-([a-z0-9]{6,32})$")


class InboxNotConfiguredError(AppError):
    status_code = 503
    code = "replies_not_configured"


class InboxError(Exception):
    def __init__(self, message: str):
        super().__init__(message)
        self.message = message


@dataclass(frozen=True)
class InboundEmail:
    id: str  # Resend's id: the dedupe key
    sender: str  # lower-case address
    to: tuple[str, ...]  # lower-case addresses it was delivered to
    subject: str
    received_at: datetime
    message_id: str | None  # the sender's Message-ID, for In-Reply-To
    body: str = ""  # new text only (quoted thread removed); filled by Inbox.fetch


class Inbox(Protocol):
    def recent(self) -> list[InboundEmail]: ...

    def fetch(self, email: InboundEmail) -> InboundEmail: ...


def reply_token(addresses: tuple[str, ...], domain: str | None) -> str | None:
    """The conversation token in r-<token>@<domain>, if the email was sent to one."""
    domain = (domain or "").strip().lower()
    for a in addresses:
        local, _, host = a.partition("@")
        m = _TOKEN.match(local)
        if m and (not domain or host == domain):
            return m.group(1)
    return None


def strip_quoted(body: str) -> str:
    """Keep only the new reply: drop the quoted earlier thread ('On … wrote:', '>' lines, Outlook headers)."""
    lines = []
    # Gmail breaks a long "On <date>, <name> <address> wrote:" over two lines; join it so it is recognised.
    body = re.sub(r"(?m)^(\s*On .+)\r?\n(.*wrote:\s*)$", r"\1 \2", body)
    for line in body.splitlines():
        if (re.match(r"^\s*On .+wrote:\s*$", line) or line.lstrip().startswith(">")
                or re.match(r"^\s*-{2,}\s*Original Message\s*-{2,}", line, re.I)
                or re.match(r"^\s*From:\s.+", line) and lines):
            break
        lines.append(line)
    return "\n".join(lines).strip() or body.strip()


def html_to_text(value: str) -> str:
    if value.startswith("data:"):  # Resend may return HTML as a data URI
        head, _, data = value.partition(",")
        value = base64.b64decode(data).decode("utf-8", "replace") if ";base64" in head else data
    text = re.sub(r"<(script|style)[^>]*>.*?</\1>", " ", value, flags=re.S | re.I)
    text = re.sub(r"<br\s*/?>|</p>|</div>", "\n", text, flags=re.I)
    text = html_lib.unescape(re.sub(r"<[^>]+>", " ", text))
    return "\n".join(re.sub(r"[ \t]+", " ", ln).strip() for ln in text.splitlines()).strip()


def _addr(value: str) -> str:
    return parseaddr(value or "")[1].strip().lower()


@lru_cache(maxsize=1)
def _shared_http() -> httpx.Client:
    """One open connection for every check: a new secure connection each time took most of a second."""
    return httpx.Client(limits=httpx.Limits(keepalive_expiry=30))


class ResendInbox:
    BASE = "https://api.resend.com/emails/receiving"

    def __init__(self, settings: Settings, transport: httpx.BaseTransport | None = None):
        self._s = settings
        self._transport = transport

    def _get(self, url: str, params: dict | None = None) -> dict:
        try:
            http = _shared_http() if self._transport is None else httpx.Client(transport=self._transport)
            res = http.get(url, params=params, timeout=self._s.resend_timeout_seconds,
                           headers={"Authorization": f"Bearer {self._s.resend_api_key}"})
        except httpx.HTTPError as exc:
            raise InboxError(f"Could not reach Resend ({type(exc).__name__}).") from exc
        if res.status_code in (401, 403):
            raise InboxError("Resend rejected the API key, or it lacks access to received emails.")
        if res.status_code >= 400:
            raise InboxError(f"Resend could not list received emails (HTTP {res.status_code}).")
        try:
            return res.json()
        except ValueError as exc:
            raise InboxError("Resend returned something that was not JSON.") from exc

    def recent(self) -> list[InboundEmail]:
        data = self._get(self.BASE, {"limit": self._s.agent_inbox_page_size})
        out = []
        for e in data.get("data") or []:
            to = tuple(_addr(a) for a in (e.get("to") or []) + (e.get("received_for") or []))
            out.append(InboundEmail(id=str(e["id"]), sender=_addr(e.get("from", "")), to=to,
                                    subject=e.get("subject") or "", message_id=e.get("message_id"),
                                    received_at=datetime.fromisoformat(e["created_at"].replace("Z", "+00:00"))))
        return out

    def fetch(self, email: InboundEmail) -> InboundEmail:
        e = self._get(f"{self.BASE}/{email.id}")
        text = e.get("text") or html_to_text(e.get("html") or "")
        to = email.to + tuple(_addr(a) for a in e.get("received_for") or [])
        return InboundEmail(id=email.id, sender=email.sender, to=to, subject=email.subject,
                            received_at=email.received_at, message_id=e.get("message_id") or email.message_id,
                            body=strip_quoted(text)[:MAX_BODY_CHARS])


def build_inbox(settings: Settings | None = None) -> Inbox:
    s = settings or get_settings()
    if not s.agent_reply_configured:
        raise InboxNotConfiguredError(
            "Replies are not set up. Set AGENT_REPLY_DOMAIN in backend/.env to your Resend receiving domain "
            "(Resend → Emails → Receiving), keep RESEND_API_KEY set, and restart the backend.",
            details={"setting": "AGENT_REPLY_DOMAIN"})
    return ResendInbox(s)


def get_inbox_factory():
    """FastAPI dependency returning a factory; tests override it with a fake inbox."""
    return build_inbox
