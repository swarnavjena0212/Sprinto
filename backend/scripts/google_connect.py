"""Connect Google Calendar once: sign in to Google in the browser and save the refresh token in backend/.env.

    .venv\\Scripts\\python scripts\\google_connect.py

Needs GOOGLE_CLIENT_ID (a "Desktop app" client) in backend/.env first. When GOOGLE_CLIENT_SECRET is not there yet, a
small page on this computer asks for it. You sign in on Google's own page; this script never sees your password, and it
prints no secret. Add --no-open to only print the page's address.
"""

import base64
import hashlib
import re
import secrets
import sys
import time
import webbrowser
from datetime import UTC, datetime, timedelta
from http.server import BaseHTTPRequestHandler, HTTPServer, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlencode, urlsplit

import httpx

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))

from app.agent.google_calendar import AUTH_URL, SCOPES, CalendarError, GoogleCalendar, token_request  # noqa: E402
from app.core.config import get_settings  # noqa: E402

WAIT_S = 1800
PAGE = """<!doctype html><html lang="en"><meta charset="utf-8"><title>Connect Google Calendar</title>
<style>body{font:16px/1.5 system-ui;max-width:26rem;margin:4rem auto;padding:0 1rem;color:#1a1a1a;background:#fff}
input,button{font:inherit;width:100%;box-sizing:border-box;padding:.7rem;border-radius:8px;border:1px solid #777}
button{margin-top:1rem;background:#1a56db;color:#fff;border:0;cursor:pointer}</style>
<h1>Connect Google Calendar</h1><form method="post" action="/start"><input type="hidden" name="form" value="FORM">
<p><label for="s">Paste the client secret from Google</label></p>
<input id="s" name="secret" type="password" autocomplete="off" required autofocus>
<button>Continue to Google</button></form><p>It is saved only on this computer.</p></html>"""


def save(env: Path, token: str, name: str = "GOOGLE_REFRESH_TOKEN") -> None:
    text = env.read_text(encoding="utf-8")
    line = f"{name}={token}"
    text, n = re.subn(rf"(?m)^{name}=.*$", lambda _: line, text)
    env.write_text(text if n else f"{text.rstrip()}\n{line}\n", encoding="utf-8")


def wait_for_code(server: HTTPServer, state: str, google_url: str, secret: str) -> dict:
    """Ask for the secret if there is none, send the browser to Google, and return Google's answer.

    Anything without our state (or, for the form, our form key) is ignored."""
    got: dict = {}
    given = {"secret": secret}
    form = secrets.token_urlsafe(24)
    host = f"127.0.0.1:{server.server_port}"

    class Handler(BaseHTTPRequestHandler):
        timeout = 10

        def reply(self, status: int, text: str, kind: str = "text/plain", **headers: str) -> None:
            self.send_response(status)
            for k, v in {"Content-Type": f"{kind}; charset=utf-8", "Cache-Control": "no-store",
                         "X-Frame-Options": "DENY", **headers}.items():
                self.send_header(k, v)
            self.end_headers()
            self.wfile.write(text.encode())

        def do_GET(self):  # noqa: N802
            url = urlsplit(self.path)
            q = {k: v[0] for k, v in parse_qs(url.query).items()}
            if self.headers.get("Host") != host:
                self.reply(404, "Not found")
            elif secrets.compare_digest(q.get("state", "").encode(), state.encode()):
                self.reply(200, "Google answered. You can go back to the chat.")
                got.update(q)
            elif url.path == "/" and not url.query:
                if given["secret"]:
                    self.reply(303, "", Location=google_url)
                else:
                    self.reply(200, PAGE.replace("FORM", form), "text/html")
            else:
                self.reply(404, "Not found")

        def do_POST(self):  # noqa: N802
            size = int(self.headers.get("Content-Length") or 0)
            q = {k: v[0] for k, v in parse_qs(self.rfile.read(min(size, 4096)).decode()).items()}
            pasted = q.get("secret", "").strip()
            ok = (self.headers.get("Host") == host and self.path == "/start" and pasted
                  and secrets.compare_digest(q.get("form", "").encode(), form.encode()))
            if not ok:
                self.reply(404, "Not found")
                return
            given["secret"] = pasted
            self.reply(303, "", Location=google_url)

        def log_message(self, *_):  # the address holds the one-time code: do not print it
            pass

    server.RequestHandlerClass = Handler
    server.timeout = 1
    until = time.monotonic() + WAIT_S
    while not got and time.monotonic() < until:
        server.handle_request()
    return {**got, "secret": given["secret"]}


def main() -> int:
    s = get_settings()
    client_id, secret = (s.google_client_id or "").strip(), (s.google_client_secret or "").strip()
    if not client_id:
        print("Set GOOGLE_CLIENT_ID in backend/.env first, then run this again.")
        return 1
    state, verifier = secrets.token_urlsafe(24), secrets.token_urlsafe(48)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    with ThreadingHTTPServer(("127.0.0.1", 0), BaseHTTPRequestHandler) as server:
        redirect = f"http://127.0.0.1:{server.server_port}"
        url = f"{AUTH_URL}?" + urlencode({
            "client_id": client_id, "redirect_uri": redirect, "response_type": "code", "scope": " ".join(SCOPES),
            "state": state, "code_challenge": challenge, "code_challenge_method": "S256", "access_type": "offline",
            "prompt": "consent"})
        print(f"Open this page to connect: {redirect}/", flush=True)
        if "--no-open" not in sys.argv:
            webbrowser.open(f"{redirect}/")
        answer = wait_for_code(server, state, url, secret)
    secret = answer["secret"]
    if not answer.get("code"):
        print(f"Not connected: {answer.get('error', 'no answer within 30 minutes')}. Run this again to retry.")
        return 1
    try:
        with httpx.Client(timeout=s.google_timeout_seconds) as http:
            body = token_request(http, grant_type="authorization_code", code=answer["code"], redirect_uri=redirect,
                                 client_id=client_id, client_secret=secret, code_verifier=verifier)
        if missing := set(SCOPES) - set(body.get("scope", "").split()):
            print(f"Not connected: {len(missing)} calendar box(es) were left unticked. Run this again and tick both.")
            return 1
        if not body.get("refresh_token"):
            print("Google returned no refresh token. Run this again.")
            return 1
        now = datetime.now(UTC)
        busy = GoogleCalendar(client_id=client_id, client_secret=secret, refresh_token=body["refresh_token"],
                              calendar_id=s.google_calendar_id).busy(now, now + timedelta(days=7))
    except CalendarError as exc:
        print(f"Not connected: {exc.message}")
        return 1
    save(BACKEND / ".env", secret, "GOOGLE_CLIENT_SECRET")
    save(BACKEND / ".env", body["refresh_token"])
    print(f"Connected. Your calendar has {len(busy)} busy time(s) in the next 7 days. Restart the backend.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
