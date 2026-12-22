"""Research source adapters for buying-signal analysis.

Every adapter returns the same `SourceResult`: source name and URL, retrieval status, and items
(title, URL, publication date if known, retrieval date, normalised text). Adapters never raise for
ordinary failures — an unreachable or refused source is recorded and the run continues.

All HTTP goes through Part 4's `WebsiteFetcher`, one per host, so robots.txt, SSRF protection,
per-site pacing, redirect limits and size caps apply to every source. Login walls, CAPTCHAs and
paywalls are reported, never bypassed. Sources that need an account or licence are listed as
`not_accessible` and are not contacted.
"""

from __future__ import annotations

import json
import re
import time
import xml.etree.ElementTree as ET
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from urllib.parse import urlencode, urljoin, urlsplit

from bs4 import BeautifulSoup

from app.discovery.fetcher import FetchResult, WebsiteFetcher
from app.discovery.html import clean, parse_html
from app.models.enums import RetrievalStatus, SourceStatus
from app.signals.dates import html_published_date, parse_date
from app.utils.url import same_site

JSON_TYPES = ("application/json", "text/json")
FEED_TYPES = ("application/rss+xml", "application/xml", "text/xml", "application/atom+xml")
HTML_TYPES = ("text/html", "application/xhtml+xml")

MAX_ITEM_CHARS = 6000
MAX_ITEMS_PER_SOURCE = 25

# host -> fetcher, created by the caller (tests pass a FakeWeb-backed factory).
FetcherFactory = Callable[[str, tuple[str, ...]], WebsiteFetcher]


@dataclass
class SourceItem:
    source_name: str
    url: str
    title: str | None
    content: str
    kind: str  # job_posting | article | page
    published_at: datetime | None = None
    published_date_source: str | None = None  # how the date was obtained; None = unknown
    retrieved_at: datetime = field(default_factory=lambda: datetime.now(UTC))


@dataclass
class SourceResult:
    source_name: str
    source_url: str | None
    status: SourceStatus
    items: list[SourceItem] = field(default_factory=list)
    http_status: int | None = None
    failure_reason: str | None = None
    duration_ms: int | None = None
    retrieved_at: datetime = field(default_factory=lambda: datetime.now(UTC))


@dataclass
class CompanyRef:
    name: str
    domain: str
    website_url: str


@dataclass
class SourceContext:
    """Shared between adapters in one run: the website adapter records job-board links it finds
    on the company's own site, and the job-board adapters use only those (never guessed)."""

    fetcher_for: FetcherFactory
    job_boards: dict[str, str] = field(default_factory=dict)  # provider -> board token


def _status(result: FetchResult) -> SourceStatus:
    return {
        RetrievalStatus.RETRIEVED: SourceStatus.RETRIEVED,
        RetrievalStatus.ROBOTS_DISALLOWED: SourceStatus.ROBOTS_DISALLOWED,
        RetrievalStatus.BLOCKED: SourceStatus.BLOCKED,
        RetrievalStatus.LOGIN_REQUIRED: SourceStatus.LOGIN_REQUIRED,
    }.get(result.status, SourceStatus.NOT_FOUND if result.http_status == 404 else SourceStatus.FAILED)


def _failed(name: str, url: str, result: FetchResult) -> SourceResult:
    return SourceResult(name, url, _status(result), http_status=result.http_status,
                        failure_reason=result.failure_reason, duration_ms=result.duration_ms)


def html_to_text(html: str) -> str:
    soup = BeautifulSoup(html, "html.parser")
    for tag in soup(["script", "style", "noscript"]):
        tag.decompose()
    text = soup.get_text("\n")
    lines = [clean(line) for line in text.splitlines()]
    return "\n".join(line for line in lines if line)[:MAX_ITEM_CHARS]


# ============================================================================ adapters


class CompanyWebsiteAdapter:
    """The company's own newsroom, blog, careers, security/trust, pricing and enterprise pages —
    only pages linked from its homepage. Also records links to hosted job boards."""

    name = "company_website"
    _WANTED = re.compile(r"\b(news|newsroom|press|blog|announcements?|careers?|jobs|join[- ]us|security|trust|"
                         r"pricing|plans|enterprise)\b", re.I)
    _BOARDS = {
        "greenhouse": re.compile(r"^(?:job-)?boards(?:\.eu)?\.greenhouse\.io$"),
        "lever": re.compile(r"^jobs\.(?:eu\.)?lever\.co$"),
        "ashby": re.compile(r"^jobs\.ashbyhq\.com$"),
    }
    max_pages = 6

    def fetch(self, company: CompanyRef, ctx: SourceContext) -> SourceResult:
        started = time.perf_counter()
        fetcher = ctx.fetcher_for(company.domain, HTML_TYPES)
        home = fetcher.fetch_page(company.website_url)
        if not home.ok:
            return _failed(self.name, company.website_url, home)
        parsed = parse_html(home.html, home.final_url or home.url)
        targets: list[str] = []
        for link in parsed.links:
            host = urlsplit(link.url).hostname or ""
            for provider, rx in self._BOARDS.items():
                token = urlsplit(link.url).path.strip("/").split("/")[0]
                if rx.match(host) and token and provider not in ctx.job_boards:
                    ctx.job_boards[provider] = token
            if same_site(host, company.domain) and (self._WANTED.search(link.text or "")
                                                    or self._WANTED.search(urlsplit(link.url).path)):
                url = link.url.split("#")[0]
                if url not in targets and url.rstrip("/") != (home.final_url or home.url).rstrip("/"):
                    targets.append(url)
        items: list[SourceItem] = [self._page_item(home)]
        for url in targets[: self.max_pages]:
            page = fetcher.fetch_page(url)
            if not page.ok:
                continue
            items.extend(self._items_from_page(page, ctx))
        return SourceResult(self.name, company.website_url, SourceStatus.RETRIEVED, items[:MAX_ITEMS_PER_SOURCE],
                            http_status=home.http_status, duration_ms=int((time.perf_counter() - started) * 1000))

    def _page_item(self, page: FetchResult) -> SourceItem:
        parsed = parse_html(page.html, page.final_url or page.url)
        when, how = html_published_date(page.html)
        return SourceItem(self.name, page.final_url or page.url, parsed.title, html_to_text(page.html), "page",
                          when, how, page.fetched_at)

    def _items_from_page(self, page: FetchResult, ctx: SourceContext) -> list[SourceItem]:
        url = page.final_url or page.url
        soup = BeautifulSoup(page.html, "html.parser")
        for a in soup.find_all("a", href=True):  # job-board links on the careers page
            host = urlsplit(urljoin(url, a["href"])).hostname or ""
            for provider, rx in self._BOARDS.items():
                token = urlsplit(urljoin(url, a["href"])).path.strip("/").split("/")[0]
                if rx.match(host) and token and provider not in ctx.job_boards:
                    ctx.job_boards[provider] = token
        articles = soup.find_all("article")
        items: list[SourceItem] = []
        # Newsroom / blog index: one item per <article> with its own <time datetime>.
        for art in articles[:10]:
            heading = art.find(["h1", "h2", "h3"])
            link = art.find("a", href=True)
            time_tag = art.find("time")
            when = parse_date(time_tag.get("datetime")) if time_tag and time_tag.get("datetime") else None
            text = html_to_text(str(art))
            if len(text) < 20:
                continue
            items.append(SourceItem(self.name, urljoin(url, link["href"]) if link else url,
                                    clean(heading.get_text(" ")) if heading else None, text, "article",
                                    when, "<time datetime> in article" if when else None, page.fetched_at))
        if not items:
            items.append(self._page_item(page))
        return items


class GreenhouseAdapter:
    """Greenhouse public Job Board API (no key needed for published jobs)."""

    name = "greenhouse"

    def fetch(self, company: CompanyRef, ctx: SourceContext) -> SourceResult:
        token = ctx.job_boards.get("greenhouse")
        if not token:
            return SourceResult(self.name, None, SourceStatus.NO_RESULTS,
                                failure_reason="No Greenhouse job board is linked from the company website.")
        url = f"https://boards-api.greenhouse.io/v1/boards/{token}/jobs?content=true"
        res = ctx.fetcher_for("boards-api.greenhouse.io", JSON_TYPES).fetch_page(url)
        if not res.ok:
            return _failed(self.name, url, res)
        try:
            jobs = json.loads(res.html).get("jobs", [])
        except (json.JSONDecodeError, AttributeError):
            return SourceResult(self.name, url, SourceStatus.FAILED, failure_reason="Unreadable job board response.")
        items = []
        for job in jobs[:MAX_ITEMS_PER_SOURCE]:
            content = html_to_text(BeautifulSoup(job.get("content") or "", "html.parser").get_text())
            date_key = "first_published" if job.get("first_published") else "updated_at"
            items.append(SourceItem(self.name, job.get("absolute_url") or url, clean(job.get("title")),
                                    f"{job.get('title', '')}\n{content}"[:MAX_ITEM_CHARS], "job_posting",
                                    parse_date(job.get(date_key)), f"greenhouse {date_key}", res.fetched_at))
        return SourceResult(self.name, url, SourceStatus.RETRIEVED if items else SourceStatus.NO_RESULTS, items,
                            http_status=res.http_status, duration_ms=res.duration_ms)


class LeverAdapter:
    """Lever public postings API."""

    name = "lever"

    def fetch(self, company: CompanyRef, ctx: SourceContext) -> SourceResult:
        token = ctx.job_boards.get("lever")
        if not token:
            return SourceResult(self.name, None, SourceStatus.NO_RESULTS,
                                failure_reason="No Lever job board is linked from the company website.")
        url = f"https://api.lever.co/v0/postings/{token}?mode=json"
        res = ctx.fetcher_for("api.lever.co", JSON_TYPES).fetch_page(url)
        if not res.ok:
            return _failed(self.name, url, res)
        try:
            jobs = json.loads(res.html)
            assert isinstance(jobs, list)
        except (json.JSONDecodeError, AssertionError):
            return SourceResult(self.name, url, SourceStatus.FAILED, failure_reason="Unreadable job board response.")
        items = [SourceItem(self.name, j.get("hostedUrl") or url, clean(j.get("text")),
                            f"{j.get('text', '')}\n{j.get('descriptionPlain', '')}"[:MAX_ITEM_CHARS], "job_posting",
                            parse_date(j.get("createdAt")), "lever createdAt", res.fetched_at)
                 for j in jobs[:MAX_ITEMS_PER_SOURCE]]
        return SourceResult(self.name, url, SourceStatus.RETRIEVED if items else SourceStatus.NO_RESULTS, items,
                            http_status=res.http_status, duration_ms=res.duration_ms)


class AshbyAdapter:
    """Ashby public job board API."""

    name = "ashby"

    def fetch(self, company: CompanyRef, ctx: SourceContext) -> SourceResult:
        token = ctx.job_boards.get("ashby")
        if not token:
            return SourceResult(self.name, None, SourceStatus.NO_RESULTS,
                                failure_reason="No Ashby job board is linked from the company website.")
        url = f"https://api.ashbyhq.com/posting-api/job-board/{token}"
        res = ctx.fetcher_for("api.ashbyhq.com", JSON_TYPES).fetch_page(url)
        if not res.ok:
            return _failed(self.name, url, res)
        try:
            jobs = json.loads(res.html).get("jobs", [])
        except (json.JSONDecodeError, AttributeError):
            return SourceResult(self.name, url, SourceStatus.FAILED, failure_reason="Unreadable job board response.")
        items = [SourceItem(self.name, j.get("jobUrl") or url, clean(j.get("title")),
                            f"{j.get('title', '')}\n{j.get('descriptionPlain', '')}"[:MAX_ITEM_CHARS], "job_posting",
                            parse_date(j.get("publishedAt")), "ashby publishedAt", res.fetched_at)
                 for j in jobs[:MAX_ITEMS_PER_SOURCE]]
        return SourceResult(self.name, url, SourceStatus.RETRIEVED if items else SourceStatus.NO_RESULTS, items,
                            http_status=res.http_status, duration_ms=res.duration_ms)


class GoogleNewsRssAdapter:
    """Google News RSS search for the exact company name. Items that do not mention the name are dropped."""

    name = "google_news_rss"

    @staticmethod
    def feed_url(company_name: str) -> str:
        return "https://news.google.com/rss/search?" + urlencode(
            {"q": f'"{company_name}"', "hl": "en-US", "gl": "US", "ceid": "US:en"})

    def fetch(self, company: CompanyRef, ctx: SourceContext) -> SourceResult:
        url = self.feed_url(company.name)
        res = ctx.fetcher_for("news.google.com", FEED_TYPES).fetch_page(url)
        if not res.ok:
            return _failed(self.name, url, res)
        try:
            root = ET.fromstring(res.html.encode())
        except ET.ParseError:
            return SourceResult(self.name, url, SourceStatus.FAILED, failure_reason="Unreadable RSS feed.")
        items = []
        name_rx = re.compile(rf"\b{re.escape(company.name)}\b", re.I)
        for node in root.iter("item"):
            title = clean(node.findtext("title"))
            desc = html_to_text(node.findtext("description") or "")
            if not title or not name_rx.search(f"{title} {desc}"):
                continue
            publisher = clean(node.findtext("source"))
            items.append(SourceItem(self.name, (node.findtext("link") or url).strip(), title,
                                    f"{title}\n{desc}" + (f"\nPublisher: {publisher}" if publisher else ""),
                                    "article", parse_date(node.findtext("pubDate")), "rss pubDate", res.fetched_at))
            if len(items) >= MAX_ITEMS_PER_SOURCE:
                break
        return SourceResult(self.name, url, SourceStatus.RETRIEVED if items else SourceStatus.NO_RESULTS, items,
                            http_status=res.http_status, duration_ms=res.duration_ms)


class TechCrunchAdapter:
    """TechCrunch articles via its public WordPress search API (titles, dates and excerpts only)."""

    name = "techcrunch"

    @staticmethod
    def search_url(company_name: str) -> str:
        return "https://techcrunch.com/wp-json/wp/v2/posts?" + urlencode(
            {"search": company_name, "per_page": 10, "_fields": "link,title,date_gmt,excerpt"})

    def fetch(self, company: CompanyRef, ctx: SourceContext) -> SourceResult:
        url = self.search_url(company.name)
        res = ctx.fetcher_for("techcrunch.com", JSON_TYPES).fetch_page(url)
        if not res.ok:
            return _failed(self.name, url, res)
        try:
            posts = json.loads(res.html)
            assert isinstance(posts, list)
        except (json.JSONDecodeError, AssertionError):
            return SourceResult(self.name, url, SourceStatus.FAILED, failure_reason="Unreadable search response.")
        name_rx = re.compile(rf"\b{re.escape(company.name)}\b", re.I)
        items = []
        for p in posts:
            title = clean(html_to_text((p.get("title") or {}).get("rendered", "")))
            excerpt = html_to_text((p.get("excerpt") or {}).get("rendered", ""))
            if not title or not name_rx.search(f"{title} {excerpt}"):
                continue
            items.append(SourceItem(self.name, p.get("link") or url, title, f"{title}\n{excerpt}", "article",
                                    parse_date((p.get("date_gmt") or "") + "Z" if p.get("date_gmt") else None),
                                    "techcrunch date_gmt", res.fetched_at))
        return SourceResult(self.name, url, SourceStatus.RETRIEVED if items else SourceStatus.NO_RESULTS, items,
                            http_status=res.http_status, duration_ms=res.duration_ms)


class UnavailableAdapter:
    """A source the platform is not permitted or configured to use. Recorded, never contacted."""

    def __init__(self, name: str, reason: str):
        self.name, self.reason = name, reason

    def fetch(self, company: CompanyRef, ctx: SourceContext) -> SourceResult:
        return SourceResult(self.name, None, SourceStatus.NOT_ACCESSIBLE, failure_reason=self.reason)


def default_adapters() -> list:
    # Order matters: the website adapter discovers job-board links used by the ATS adapters.
    return [
        CompanyWebsiteAdapter(),
        GreenhouseAdapter(),
        LeverAdapter(),
        AshbyAdapter(),
        GoogleNewsRssAdapter(),
        TechCrunchAdapter(),
        UnavailableAdapter("dealroom", "Dealroom data needs a licensed API key; none is configured, so it was not "
                                       "contacted."),
        UnavailableAdapter("wellfound", "Wellfound requires a login and blocks automated access; not contacted."),
    ]


def run_adapter(adapter, company: CompanyRef, ctx: SourceContext) -> SourceResult:
    """Run one adapter; an unexpected adapter bug is recorded as a failed source, not a failed run."""
    started = time.perf_counter()
    try:
        result = adapter.fetch(company, ctx)
    except Exception as exc:  # noqa: BLE001
        result = SourceResult(adapter.name, None, SourceStatus.FAILED,
                              failure_reason=f"Adapter error ({type(exc).__name__}).")
    if result.duration_ms is None:
        result.duration_ms = int((time.perf_counter() - started) * 1000)
    return result


class FetcherPool:
    """One WebsiteFetcher per host for a run (robots.txt read once, pacing shared); closed afterwards."""

    def __init__(self, make: Callable[[str, tuple[str, ...]], WebsiteFetcher] | None = None):
        self._make = make or (lambda host, types: WebsiteFetcher(host, content_types=types))
        self._fetchers: dict[tuple[str, tuple[str, ...]], WebsiteFetcher] = {}

    def __call__(self, host: str, content_types: tuple[str, ...]) -> WebsiteFetcher:
        key = (host, content_types)
        if key not in self._fetchers:
            self._fetchers[key] = self._make(host, content_types)
        return self._fetchers[key]

    def close(self) -> None:
        for f in self._fetchers.values():
            f.close()
        self._fetchers.clear()
