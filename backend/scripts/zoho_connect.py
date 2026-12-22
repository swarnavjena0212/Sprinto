"""Connect Zoho CRM once: trade the Self Client's short-lived code for a refresh token and save it in backend/.env.

    .venv\\Scripts\\python scripts\\zoho_connect.py

Needs ZOHO_CLIENT_ID and ZOHO_CLIENT_SECRET in backend/.env first. The code is typed hidden, and no secret is printed.
"""

import re
import sys
from getpass import getpass
from pathlib import Path

import httpx

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))

from app.agent.zoho import SCOPES, ZohoError, token_request  # noqa: E402
from app.core.config import get_settings  # noqa: E402


def save(env: Path, token: str) -> None:
    text = env.read_text(encoding="utf-8")
    line = f"ZOHO_REFRESH_TOKEN={token}"
    text, n = re.subn(r"(?m)^ZOHO_REFRESH_TOKEN=.*$", lambda _: line, text)
    env.write_text(text if n else f"{text.rstrip()}\n{line}\n", encoding="utf-8")


def main() -> int:
    s = get_settings()
    if not (s.zoho_client_id or "").strip() or not (s.zoho_client_secret or "").strip():
        print("Set ZOHO_CLIENT_ID and ZOHO_CLIENT_SECRET in backend/.env first, then run this again.")
        return 1
    print(f"Zoho sign-in server: {s.zoho_accounts_url}\nScope for Generate Code: {SCOPES}")
    code = getpass("Paste the generated code (it stays hidden) and press Enter: ").strip()
    try:
        with httpx.Client(timeout=s.zoho_timeout_seconds) as http:
            body = token_request(http, s.zoho_accounts_url, grant_type="authorization_code", code=code,
                                 client_id=s.zoho_client_id.strip(), client_secret=s.zoho_client_secret.strip())
    except ZohoError as exc:
        print(f"{exc.message}\nA code works once and expires quickly: generate a new one and try again.")
        return 1
    if not body.get("refresh_token"):
        print("Zoho returned no refresh token. Generate a new code and try again.")
        return 1
    save(BACKEND / ".env", body["refresh_token"])
    print("Connected. ZOHO_REFRESH_TOKEN is saved in backend/.env. Restart the backend.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
