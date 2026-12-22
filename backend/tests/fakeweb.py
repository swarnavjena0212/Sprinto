"""Controlled website fixtures for discovery tests.

`FakeWeb` stands in for the internet: an httpx MockTransport that serves only the
pages registered here. No test touches a real website. The companies and pages
below are fictional test fixtures.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from urllib.parse import urlsplit

import httpx

PUBLIC_IP = "203.0.113.10"  # TEST-NET-3 — but the fake resolver reports it as public, see resolve()


@dataclass
class Page:
    status: int = 200
    body: str | bytes = ""
    headers: dict[str, str] = field(default_factory=lambda: {"content-type": "text/html; charset=utf-8"})


class FakeWeb:
    def __init__(self):
        self.pages: dict[str, Page] = {}
        self.down: set[str] = set()  # hosts that refuse connections
        self.slow: set[str] = set()  # hosts that time out
        self.private: set[str] = set()  # hosts that resolve to a private address
        self.requests: list[str] = []

    # registration ----------------------------------------------------------
    def add(self, url: str, body: str | bytes = "", status: int = 200, **headers: str) -> None:
        page = Page(status=status, body=body)
        if headers:
            page.headers = {k.replace("_", "-"): v for k, v in headers.items()}
        self.pages[_key(url)] = page

    def redirect(self, url: str, location: str, status: int = 301) -> None:
        self.pages[_key(url)] = Page(status=status, headers={"location": location})

    def site(self, domain: str, home_html: str, *, robots: str | None = "User-agent: *\nAllow: /\n",
             pages: dict[str, str] | None = None) -> None:
        """Register a whole small site at https://domain/."""
        if robots is not None:
            self.add(f"https://{domain}/robots.txt", robots, content_type="text/plain")
        self.add(f"https://{domain}/", home_html)
        for path, html in (pages or {}).items():
            self.add(f"https://{domain}{path}", html)

    # plumbing ----------------------------------------------------------------
    def resolve(self, host: str) -> list[str]:
        return ["10.0.0.5"] if host in self.private else ["93.184.216.34"]

    def handler(self, request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        self.requests.append(url)
        host = request.url.host
        if host in self.down:
            raise httpx.ConnectError("connection refused", request=request)
        if host in self.slow:
            raise httpx.ReadTimeout("timed out", request=request)
        page = self.pages.get(_key(url))
        if page is None:
            return httpx.Response(404, text="Not found", headers={"content-type": "text/html"}, request=request)
        body = page.body.encode() if isinstance(page.body, str) else page.body
        return httpx.Response(page.status, content=body, headers=page.headers, request=request)

    def client(self) -> httpx.Client:
        return httpx.Client(transport=httpx.MockTransport(self.handler), follow_redirects=False)

    def fetched(self, domain: str) -> list[str]:
        return [u for u in self.requests if urlsplit(u).hostname == domain and not u.endswith("/robots.txt")]


def _key(url: str) -> str:
    parts = urlsplit(url)
    path = parts.path or "/"
    return f"{parts.scheme}://{parts.hostname}{path}" + (f"?{parts.query}" if parts.query else "")


# --------------------------------------------------------------------------- fixture pages

RICH_HOME = """<!doctype html><html><head>
<title>Ledgerline | Accounts payable automation for finance teams</title>
<meta name="description" content="Ledgerline automates invoicing, approvals and payments so finance teams close the books faster.">
<meta property="og:site_name" content="Ledgerline">
<script type="application/ld+json">{"@context":"https://schema.org","@type":"Organization","name":"Ledgerline",
 "address":{"@type":"PostalAddress","addressCountry":"United Kingdom"}}</script>
</head><body>
<nav><a href="/">Home</a><a href="/about">About</a><a href="/product">Product</a><a href="/customers">Customers</a>
<a href="/careers">Careers</a><a href="/security">Security</a><a href="/login">Log in</a>
<a href="https://twitter.com/ledgerline">Twitter</a><a href="/whitepaper.pdf">Whitepaper</a></nav>
<main>
<h1>Accounts payable automation for finance teams</h1>
<p>Built for fast-growing finance teams. Automate invoicing, expense management and payments in one platform.</p>
<p>Request a demo or start a free trial. Plans from $49 per user per month.</p>
<p>Enterprise-grade controls: SOC 2 Type II, SSO and audit trails for companies of every size.</p>
<p>Trusted by 1,200 companies across Europe.</p>
</main><footer>© Ledgerline Ltd</footer></body></html>"""

RICH_ABOUT = """<html><head><title>About us | Ledgerline</title></head><body><main>
<h1>About Ledgerline</h1>
<p>Ledgerline was founded in 2021 and is headquartered in London.</p>
<p>We are a team of 85 employees serving customers in the United Kingdom and Ireland.</p>
<p>In 2024 we raised a $20M Series A led by Example Ventures.</p>
</main></body></html>"""

RICH_PRODUCT = """<html><head><title>Product | Ledgerline</title></head><body><main>
<h1>One platform for payables</h1><p>Capture invoices, route approvals and pay suppliers in 30 currencies.</p>
</main></body></html>"""

RICH_CUSTOMERS = """<html><head><title>Customers | Ledgerline</title></head><body><main>
<h1>Customer stories</h1><p>Finance teams at 1,200 companies use Ledgerline to pay suppliers.</p>
</main></body></html>"""

BARE_HOME = """<html><head><title>Home</title></head><body><p>Welcome.</p></body></html>"""

LOGIN_HOME = """<html><head><title>Sign in</title></head><body>
<form><input type="email" name="email"><input type="password" name="password"><button>Sign in</button></form>
</body></html>"""

CHALLENGE_HOME = """<html><head><title>Just a moment...</title></head><body>
<div id="cf-challenge">Checking your browser before accessing the site.</div></body></html>"""


def simple_home(name: str, links: str = "") -> str:
    return f"""<html><head><title>{name} — Software for modern teams</title>
<meta name="description" content="{name} helps small businesses manage their bookings and customer messages online.">
</head><body>{links}<main><h1>Bookings and messages in one place</h1>
<p>{name} is built for small businesses that take appointments.</p></main></body></html>"""
