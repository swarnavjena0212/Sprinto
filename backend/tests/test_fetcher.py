"""Website retrieval: robots.txt, safety boundaries, failures. All against FakeWeb fixtures."""

import pytest

from app.discovery.fetcher import WebsiteFetcher
from app.models.enums import RetrievalStatus
from tests.fakeweb import BARE_HOME, CHALLENGE_HOME, FakeWeb


@pytest.fixture()
def fetch(web: FakeWeb):
    def go(domain: str, url: str):
        f = WebsiteFetcher(domain, client=web.client(), resolver=web.resolve, sleep=lambda _s: None)
        return f.fetch_page(url)

    return go


def test_retrieves_public_html(web, fetch):
    web.site("acme.io", BARE_HOME)
    r = fetch("acme.io", "https://acme.io/")
    assert r.status == RetrievalStatus.RETRIEVED
    assert r.http_status == 200 and "Welcome" in r.html and len(r.content_sha256) == 64


def test_robots_disallow_is_respected(web, fetch):
    web.site("acme.io", BARE_HOME, robots="User-agent: *\nDisallow: /\n")
    r = fetch("acme.io", "https://acme.io/")
    assert r.status == RetrievalStatus.ROBOTS_DISALLOWED
    assert web.fetched("acme.io") == []  # the page itself was never requested


def test_missing_robots_means_allowed(web, fetch):
    web.site("acme.io", BARE_HOME, robots=None)  # robots.txt → 404
    assert fetch("acme.io", "https://acme.io/").status == RetrievalStatus.RETRIEVED


def test_robots_server_error_means_disallowed(web, fetch):
    web.site("acme.io", BARE_HOME, robots=None)
    web.add("https://acme.io/robots.txt", "oops", status=503)
    assert fetch("acme.io", "https://acme.io/").status == RetrievalStatus.ROBOTS_DISALLOWED


def test_unreachable_site_is_failed_with_reason(web, fetch):
    web.down.add("gone.io")
    r = fetch("gone.io", "https://gone.io/")
    assert r.status == RetrievalStatus.FAILED and "connect" in r.failure_reason.lower()


def test_timeout_is_failed_with_reason(web, fetch):
    web.slow.add("slow.io")
    r = fetch("slow.io", "https://slow.io/")
    assert r.status == RetrievalStatus.FAILED  # robots.txt timed out → treated as unreachable
    assert r.failure_reason


def test_redirect_within_site_is_followed(web, fetch):
    web.site("acme.io", BARE_HOME)
    web.redirect("https://acme.io/old", "https://www.acme.io/")
    web.add("https://www.acme.io/robots.txt", "User-agent: *\nAllow: /", content_type="text/plain")
    web.add("https://www.acme.io/", BARE_HOME)
    r = fetch("acme.io", "https://acme.io/old")
    assert r.status == RetrievalStatus.RETRIEVED and r.final_url == "https://www.acme.io/"


def test_redirect_to_another_site_is_not_followed(web, fetch):
    web.site("acme.io", BARE_HOME)
    web.redirect("https://acme.io/", "https://parking-service.example/landing")
    r = fetch("acme.io", "https://acme.io/")
    assert r.status == RetrievalStatus.OFF_DOMAIN
    assert not any("parking-service" in u for u in web.requests)


def test_private_address_is_refused(web, fetch):
    web.site("intranet.io", BARE_HOME)
    web.private.add("intranet.io")
    r = fetch("intranet.io", "https://intranet.io/")
    assert r.status == RetrievalStatus.UNSAFE_ADDRESS
    assert web.requests == []


@pytest.mark.parametrize("status,expected", [(403, RetrievalStatus.BLOCKED), (429, RetrievalStatus.BLOCKED),
                                             (401, RetrievalStatus.LOGIN_REQUIRED), (500, RetrievalStatus.FAILED)])
def test_http_refusals_are_recorded_not_bypassed(web, fetch, status, expected):
    web.site("acme.io", "")
    web.add("https://acme.io/", "no", status=status)
    r = fetch("acme.io", "https://acme.io/")
    assert r.status == expected and r.http_status == status
    assert len(web.fetched("acme.io")) == 1  # exactly one attempt, no retries around the block


def test_bot_challenge_page_is_blocked(web, fetch):
    web.site("acme.io", CHALLENGE_HOME)
    r = fetch("acme.io", "https://acme.io/")
    assert r.status == RetrievalStatus.BLOCKED and "not bypassed" in r.failure_reason


def test_non_html_is_rejected(web, fetch):
    web.site("acme.io", "")
    web.add("https://acme.io/", b"%PDF-1.7", content_type="application/pdf")
    assert fetch("acme.io", "https://acme.io/").status == RetrievalStatus.NOT_HTML


def test_oversized_page_is_rejected(web, fetch):
    web.site("acme.io", "<html>" + "x" * 2_100_000 + "</html>")
    assert fetch("acme.io", "https://acme.io/").status == RetrievalStatus.TOO_LARGE


def test_requests_to_one_site_are_paced(web):
    web.site("acme.io", BARE_HOME, pages={"/about": BARE_HOME})
    waits: list[float] = []
    f = WebsiteFetcher("acme.io", client=web.client(), resolver=web.resolve, sleep=waits.append)
    f.fetch_page("https://acme.io/")
    f.fetch_page("https://acme.io/about")
    assert waits and all(w > 0 for w in waits)
