"""Check the Gmail (SMTP) sign-in from backend/.env. Sends nothing and prints no secrets."""

import smtplib
import ssl

from app.core.config import get_settings

s = get_settings()
if not (s.smtp_password or "").strip():
    raise SystemExit("SMTP_PASSWORD is empty in backend/.env.")
try:
    with smtplib.SMTP(s.smtp_host, s.smtp_port, timeout=s.smtp_timeout_seconds) as server:
        server.starttls(context=ssl.create_default_context())
        server.login(s.smtp_username, "".join(s.smtp_password.split()))
    print("Gmail sign-in works.")
except smtplib.SMTPAuthenticationError:
    raise SystemExit("Gmail refused the sign-in. Create a new app password and paste it again.") from None
