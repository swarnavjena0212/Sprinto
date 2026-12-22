"""Which service carries an email: Gmail (SMTP) for companies, Resend for the reviewer's own previews."""

from __future__ import annotations

import smtplib

import pytest

from app.core.config import get_settings
from app.outreach import sender as mod

ME, COMPANY = "me@example.com", "info@company.example"


@pytest.fixture()
def settings():
    return get_settings().model_copy(update={
        "resend_api_key": "re_test", "resend_from_email": "onboarding@resend.dev", "outreach_review_email": ME,
        "smtp_host": "smtp.example", "smtp_username": ME, "smtp_password": "abcd efgh ijkl mnop", "smtp_from_email": None,
        "smtp_security": "starttls"})


@pytest.fixture()
def smtp(monkeypatch):
    class Server:
        logins, sent, fail = [], [], None

        def __init__(self, *_a, **_k): ...
        def __enter__(self): return self
        def __exit__(self, *_a): return False
        def starttls(self, **_k): ...

        def login(self, user, password):
            if Server.fail:
                raise Server.fail
            Server.logins.append((user, password))

        def send_message(self, msg):
            Server.sent.append(msg)
            return {}
    monkeypatch.setattr(smtplib, "SMTP", Server)
    return Server


def send(s, to):
    return mod.build_sender(s).send(to_email=to, to_name="Dana", subject="Hi", body="Text",
                                    reply_to="r-1@in.example", headers={"In-Reply-To": "<a@b>"})


def test_company_goes_through_gmail_and_my_preview_through_resend(settings, smtp, monkeypatch):
    resent = []
    monkeypatch.setattr(mod.ResendSender, "send", lambda self, **k: resent.append(k) or mod.SendResult(True, "1", None))
    assert send(settings, COMPANY).ok and send(settings, ME.upper()).ok
    assert [m["To"] for m in smtp.sent] == ["Dana <info@company.example>"] and [k["to_email"] for k in resent] == ["ME@EXAMPLE.COM"]
    assert smtp.sent[0]["Reply-To"] == "r-1@in.example" and smtp.sent[0]["In-Reply-To"] == "<a@b>"
    assert smtp.logins == [(ME, "abcdefghijklmnop")]
    assert mod.from_address(settings) == ME
    routed = mod.build_sender(settings)  # the records name the service that really carried each email
    company, mine = mod.carrier(routed, COMPANY), mod.carrier(routed, ME)
    assert (company.provider, company.from_email) == ("smtp", ME)
    assert (mine.provider, mine.from_email) == ("resend", "onboarding@resend.dev")


def test_without_a_password_everything_stays_on_resend(settings):
    s = settings.model_copy(update={"smtp_password": ""})
    assert isinstance(mod.build_sender(s), mod.ResendSender) and mod.from_address(s) == "onboarding@resend.dev"


def test_a_wrong_app_password_is_reported(settings, smtp):
    smtp.fail = smtplib.SMTPAuthenticationError(535, b"secret banner")
    r = send(settings, COMPANY)
    assert not r.ok and "SMTP_PASSWORD" in r.error and "secret" not in r.error
