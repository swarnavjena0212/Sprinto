"""Email delivery for human-approved drafts (Resend's HTTP API, or SMTP).

Only called from the Send endpoint, after a person approved a specific version and confirmed the send.
Errors are reduced to a safe message: no credentials, no server banners with account details.
"""

from __future__ import annotations

import base64
import smtplib
import uuid
import ssl
from dataclasses import dataclass
from email.message import EmailMessage
from email.utils import formataddr, make_msgid
from typing import Protocol

import httpx

from app.core.config import Settings, get_settings
from app.core.errors import AppError


class SendingNotConfiguredError(AppError):
    status_code = 503
    code = "sending_not_configured"


@dataclass(frozen=True)
class SendResult:
    ok: bool
    message_id: str | None
    error: str | None
    # Would trying again plausibly help? Timeouts, 5xx and rate limits: yes. A refused address or a rejected
    # request: no. The reply agent's retry table reads this.
    transient: bool = True


@dataclass(frozen=True)
class Attachment:
    filename: str
    content: bytes
    content_type: str


class EmailSender(Protocol):
    provider: str
    from_email: str

    def send(self, *, to_email: str, to_name: str, subject: str, body: str, reply_to: str | None = None,
             headers: dict[str, str] | None = None,
             attachments: list[Attachment] | None = None) -> SendResult: ...


class SmtpSender:
    provider = "smtp"

    def __init__(self, settings: Settings):
        self._s = settings
        self.from_email = settings.smtp_from_email or settings.smtp_username or ""

    def send(self, *, to_email: str, to_name: str, subject: str, body: str, reply_to: str | None = None,
             headers: dict[str, str] | None = None, attachments: list[Attachment] | None = None) -> SendResult:
        s = self._s
        msg = EmailMessage()
        domain = self.from_email.split("@")[-1] if "@" in self.from_email else None
        msg["Message-ID"] = make_msgid(domain=domain)
        msg["From"] = formataddr((s.outreach_sender_name, self.from_email))
        msg["To"] = formataddr((to_name, to_email))
        msg["Subject"] = subject
        if reply_to:
            msg["Reply-To"] = reply_to
        for k, v in (headers or {}).items():
            msg[k] = v
        msg.set_content(body)
        for a in attachments or []:
            maintype, _, subtype = a.content_type.split(";")[0].partition("/")
            msg.add_attachment(a.content, maintype=maintype, subtype=subtype, filename=a.filename)
        try:
            if s.smtp_security == "ssl":
                server = smtplib.SMTP_SSL(s.smtp_host, s.smtp_port, timeout=s.smtp_timeout_seconds,
                                          context=ssl.create_default_context())
            else:
                server = smtplib.SMTP(s.smtp_host, s.smtp_port, timeout=s.smtp_timeout_seconds)
            with server:
                if s.smtp_security == "starttls":
                    server.starttls(context=ssl.create_default_context())
                if s.smtp_username and s.smtp_password:
                    server.login(s.smtp_username, "".join(s.smtp_password.split()))  # Gmail shows it in groups
                refused = server.send_message(msg)
            if refused:
                return SendResult(False, None, "The mail server refused the recipient address.", transient=False)
            return SendResult(True, msg["Message-ID"], None)
        except smtplib.SMTPAuthenticationError:
            return SendResult(False, None, "SMTP login failed. Check SMTP_USERNAME / SMTP_PASSWORD in backend/.env.",
                              transient=False)
        except smtplib.SMTPRecipientsRefused:
            return SendResult(False, None, "The mail server refused the recipient address.", transient=False)
        except smtplib.SMTPException as exc:
            return SendResult(False, None, f"The mail server rejected the message ({type(exc).__name__}).")
        except (OSError, TimeoutError) as exc:
            return SendResult(False, None, f"Could not reach the mail server ({type(exc).__name__}).")


class ResendSender:
    """https://resend.com/docs/api-reference/emails/send-email — plain-text email, one recipient."""

    provider = "resend"
    URL = "https://api.resend.com/emails"

    def __init__(self, settings: Settings, transport: httpx.BaseTransport | None = None):
        self._s = settings
        self.from_email = settings.resend_from_email
        self._transport = transport

    def send(self, *, to_email: str, to_name: str, subject: str, body: str, reply_to: str | None = None,
             headers: dict[str, str] | None = None, attachments: list[Attachment] | None = None) -> SendResult:
        s = self._s
        payload: dict = {"from": formataddr((s.outreach_sender_name, self.from_email)), "to": [to_email],
                         "subject": subject, "text": body}
        if reply_to:
            payload["reply_to"] = reply_to
        if headers:
            payload["headers"] = headers
        if attachments:
            payload["attachments"] = [{"filename": a.filename, "content": base64.b64encode(a.content).decode(),
                                       "content_type": a.content_type} for a in attachments]
        headers = {"Authorization": f"Bearer {s.resend_api_key}", "Idempotency-Key": str(uuid.uuid4())}
        try:
            with httpx.Client(timeout=s.resend_timeout_seconds, transport=self._transport) as client:
                res = client.post(self.URL, json=payload, headers=headers)
        except httpx.HTTPError as exc:
            return SendResult(False, None, f"Could not reach Resend ({type(exc).__name__}).")
        try:
            data = res.json()
        except ValueError:
            data = {}
        if res.status_code in (200, 201, 202) and data.get("id"):
            return SendResult(True, str(data["id"]), None)
        if res.status_code in (401, 403) and "api key" in str(data.get("message", "")).lower():
            return SendResult(False, None, "Resend rejected the API key. Check RESEND_API_KEY in backend/.env.",
                              transient=False)
        message = " ".join(str(data.get("message") or f"HTTP {res.status_code}").split())[:300]
        transient = res.status_code == 429 or res.status_code >= 500
        return SendResult(False, None, f"Resend did not send the email: {message}", transient=transient)


class RoutedSender:
    """Company emails through SMTP (your Gmail), your own draft previews through Resend.

    Resend's shared test sender only delivers to the account owner, so without a verified domain a company never gets
    the email. Previews stay on Resend: a reply to an email you sent to yourself may not go to its Reply-To address,
    and your changes would be lost."""

    provider = "smtp"

    def __init__(self, own: EmailSender, companies: EmailSender, own_address: str | None):
        self._own, self._companies = own, companies
        self._own_address = (own_address or "").strip().lower()
        self.from_email = companies.from_email

    def route(self, to_email: str) -> EmailSender:
        mine = bool(self._own_address) and to_email.strip().lower() == self._own_address
        return self._own if mine else self._companies

    def send(self, *, to_email: str, **kw) -> SendResult:
        return self.route(to_email).send(to_email=to_email, **kw)


def carrier(sender: EmailSender, to_email: str) -> EmailSender:
    """The sender that really carries an email to this address: its provider and from_email go in the records."""
    route = getattr(sender, "route", None)
    return route(to_email) if route else sender


def _smtp_ready(s: Settings) -> bool:
    return bool(s.smtp_host and s.smtp_username and (s.smtp_password or "").strip())


def sending_status(settings: Settings | None = None) -> tuple[bool, str | None]:
    s = settings or get_settings()
    if (s.resend_api_key or "").strip():
        return True, None
    if not s.smtp_host:
        return False, "Set RESEND_API_KEY in backend/.env to enable sending."
    if not (s.smtp_from_email or s.smtp_username):
        return False, "Set SMTP_FROM_EMAIL in backend/.env to enable sending."
    return True, None


def from_address(settings: Settings | None = None) -> str | None:
    s = settings or get_settings()
    if (s.resend_api_key or "").strip() and not _smtp_ready(s):
        return s.resend_from_email
    return s.smtp_from_email or s.smtp_username


def build_sender(settings: Settings | None = None) -> EmailSender:
    s = settings or get_settings()
    ok, reason = sending_status(s)
    if not ok:
        raise SendingNotConfiguredError(reason, details={"setting": "RESEND_API_KEY"})
    if (s.resend_api_key or "").strip():
        if _smtp_ready(s):
            return RoutedSender(ResendSender(s), SmtpSender(s), s.review_email)
        return ResendSender(s)
    return SmtpSender(s)


def get_sender_factory():
    """FastAPI dependency returning a factory, so configuration errors surface after the request's own
    checks. Tests override it with a recording fake."""
    return build_sender
