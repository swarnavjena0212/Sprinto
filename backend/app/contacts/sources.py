"""People sources for decision-maker discovery.

Every adapter returns a `SourceResult` (shared with Part 6) whose items are `PersonItem`s:
source name and URL, the person's name exactly as written in the source, professional title, department,
profile URL (only one linked from the page), the supporting excerpt, and retrieval/publication dates.

Rules:
- Company pages are fetched through Part 4's `WebsiteFetcher` (robots.txt, SSRF protection, pacing, anti-bot
  detection); only pages linked from the homepage are read.
- Restricted professional networks (LinkedIn) are never fetched. A profile URL is kept only when a public
  company page links to it.
- A person is only produced when the name and title both appear in the source text. Nothing is guessed.
"""

from __future__ import annotations

import json
import re
import time
from dataclasses import dataclass, field
from datetime import UTC, datetime
from urllib.parse import urljoin, urlsplit

from bs4 import BeautifulSoup

from app.contacts import roles
from app.discovery.fetcher import FetchResult
from app.discovery.html import clean, parse_html
from app.models.enums import SourceStatus
from app.signals.dates import html_published_date, parse_date
from app.signals.sources import HTML_TYPES, CompanyRef, SourceContext, SourceResult, _failed, html_to_text
from app.utils.url import same_site

COMPANY_WEBSITE = "company_website"
HUNTER_DOMAIN_SEARCH = "hunter_domain_search"
# How reliable a source is for a person's *current* title (used in evidence quality).
SOURCE_RELIABILITY = {COMPANY_WEBSITE: 90, "company_newsroom": 80, HUNTER_DOMAIN_SEARCH: 55}

_PROFILE_HOSTS = re.compile(r"(^|\.)linkedin\.com$", re.I)


@dataclass
class PersonItem:
    source_name: str  # company_website | company_newsroom | hunter_domain_search
    source_url: str
    full_name: str
    job_title: str | None
    excerpt: str
    kind: str  # team_page | press_mention | provider_record
    department: str | None = None
    profile_url: str | None = None
    published_at: datetime | None = None  # unknown → None (never guessed)
    last_confirmed_at: datetime | None = None  # provider "last seen" date
    still_on_page: bool | None = None  # provider: is the source page still showing it?
    page_title: str | None = None
    email: str | None = None  # only from a provider, only addresses it reports as found publicly
    email_provenance: str | None = None
    email_score: int | None = None
    email_provider_status: str | None = None  # provider's earlier check, kept as a note — not a verification
    email_provider_checked_on: str | None = None
    retrieved_at: datetime = field(default_factory=lambda: datetime.now(UTC))


# ============================================================================ text extraction


def people_from_lines(lines: list[str]) -> list[tuple[str, str, str]]:
    """(name, title, excerpt) from page text lines: a name line followed by a title line, or one line
    'Name — Title' / 'Name, Title' / 'Name | Title'."""
    found: list[tuple[str, str, str]] = []
    for i, line in enumerate(lines):
        line = line.strip()
        if not line:
            continue
        name = roles.clean_name(line)
        if name and i + 1 < len(lines) and roles.is_title(lines[i + 1]):
            title = clean(lines[i + 1])
            found.append((name, title, f"{name}\n{title}"))
            continue
        m = re.match(r"^(.{3,60}?)\s*(?:—|–|\||,| - )\s*(.{2,90})$", line)
        if m and (name := roles.clean_name(m.group(1))) and roles.is_title(m.group(2)):
            found.append((name, clean(m.group(2)), line))
    return found


_NAME = r"(?:Dr\.? )?[A-Z][a-z'’\-]+(?: [A-Z]\.)?(?: [A-Z][a-zA-Z'’\-]+){1,2}"
_APPOSITIVE = re.compile(rf"\b({_NAME}),\s+(?:(?:the|our|its)\s+)?([^,.;:()\"“”]{{2,90}})")
_TITLE_FIRST = re.compile(
    rf"\b(CISO|CTO|CIO|Chief [A-Z][a-z]+(?: [A-Z][a-z]+){{0,3}} Officer|"
    rf"(?:Head|Director|VP|Vice President) of [A-Z][a-zA-Z]+(?: (?:and|&) [A-Z][a-zA-Z]+)?)\s+({_NAME})\b")
_SENTENCES = re.compile(r"(?<=[.!?])\s+|\n+")


def people_from_prose(text: str, company_name: str) -> list[tuple[str, str, str]]:
    """'Jane Doe, Chief Information Security Officer at Acme, said …' and 'CTO Jane Doe said …'."""
    found: list[tuple[str, str, str]] = []
    suffix = re.compile(rf"\s+(?:at|of|for|with)\s+{re.escape(company_name)}\b.*$", re.I)
    for sentence in _SENTENCES.split(text):
        sentence = sentence.strip()
        if len(sentence) < 15:
            continue
        for m in _APPOSITIVE.finditer(sentence):
            name, title = roles.clean_name(m.group(1)), suffix.sub("", m.group(2)).strip()
            title = re.split(r"\s+(?:said|says|added|explained|noted|who|which)\b", title)[0].strip()
            if name and roles.classify(title):
                found.append((name, title, sentence[:500]))
        for m in _TITLE_FIRST.finditer(sentence):
            name, title = roles.clean_name(m.group(2)), m.group(1)
            if name and roles.classify(title):
                found.append((name, title, sentence[:500]))
    return found


def people_from_json_ld(html: str) -> list[tuple[str, str, str, str | None]]:
    """schema.org Person entries with a name and jobTitle (and a sameAs profile)."""
    out: list[tuple[str, str, str, str | None]] = []
    soup = BeautifulSoup(html, "html.parser")
    for tag in soup.find_all("script", type="application/ld+json"):
        try:
            data = json.loads(tag.string or "")
        except (json.JSONDecodeError, TypeError):
            continue
        stack = data if isinstance(data, list) else [data]
        while stack:
            node = stack.pop()
            if isinstance(node, list):
                stack.extend(node)
                continue
            if not isinstance(node, dict):
                continue
            for v in node.values():
                if isinstance(v, (dict, list)):
                    stack.append(v)
            types = node.get("@type")
            types = types if isinstance(types, list) else [types]
            if "Person" in types and isinstance(node.get("name"), str) and isinstance(node.get("jobTitle"), str):
                name = roles.clean_name(node["name"])
                if name:
                    same = node.get("sameAs")
                    links = same if isinstance(same, list) else [same] if isinstance(same, str) else []
                    profile = next((u for u in links if isinstance(u, str) and _is_profile(u)), None)
                    out.append((name, node["jobTitle"].strip()[:200], f'{name} — {node["jobTitle"].strip()}',
                                profile))
    return out


def _is_profile(url: str) -> bool:
    host = urlsplit(url).hostname or ""
    return bool(_PROFILE_HOSTS.search(host)) and "/in/" in url


def profile_link_near(soup: BeautifulSoup, name: str, base_url: str) -> str | None:
    """A LinkedIn profile link inside the same card as the name (walks up at most four levels)."""
    node = soup.find(string=re.compile(rf"^\s*{re.escape(name)}\s*$"))
    for _ in range(4):
        if node is None:
            return None
        node = node.parent
        if node is None:
            return None
        for a in node.find_all("a", href=True) if hasattr(node, "find_all") else []:
            url = urljoin(base_url, a["href"])
            if _is_profile(url):
                return url.split("?")[0]
    return None


# ============================================================================ adapters


class CompanyPeoplePagesAdapter:
    """Leadership / team / about pages and the newsroom, only pages linked from the company homepage."""

    name = COMPANY_WEBSITE
    # A people page is chosen by its URL path, or by an exact navigation label — never by loose link text
    # (product pages full of customer testimonials must not be read as staff lists).
    _PEOPLE_PATH = re.compile(r"^/(?:[a-z]{2}(?:-[a-z]{2})?/)?(?:company/)?(about(?:-us)?|team|our-team|leadership|"
                              r"management|people|our-story|who-we-are|founders|executives?|company)/?$", re.I)
    _PEOPLE_LABEL = re.compile(r"(?:about(?: us)?|(?:our |the )?team|leadership(?: team)?|management|people|"
                               r"our story|who we are|founders|executives?|company)", re.I)
    _NEWS = re.compile(r"\b(news|newsroom|press|announcements?|blog)\b", re.I)

    def __init__(self, max_pages: int = 5):
        self.max_pages = max_pages
        self.external: list[dict] = []  # people at other organisations seen on the site (not stored)

    def fetch(self, company: CompanyRef, ctx: SourceContext) -> SourceResult:
        started = time.perf_counter()
        fetcher = ctx.fetcher_for(company.domain, HTML_TYPES)
        home = fetcher.fetch_page(company.website_url)
        if not home.ok:
            return _failed(self.name, company.website_url, home)
        parsed = parse_html(home.html, home.final_url or home.url)
        people_pages, news_pages = [], []
        home_url = (home.final_url or home.url).rstrip("/")
        for link in parsed.links:
            host = urlsplit(link.url).hostname or ""
            if not same_site(host, company.domain):
                continue
            url = link.url.split("#")[0]
            path = urlsplit(url).path
            if url.rstrip("/") == home_url:
                continue
            if self._PEOPLE_PATH.match(path) or self._PEOPLE_LABEL.fullmatch((link.text or "").strip()):
                if url not in people_pages:
                    people_pages.append(url)
            elif self._NEWS.search(link.text or "") or self._NEWS.search(path):
                if url not in news_pages:
                    news_pages.append(url)
        targets = [(u, "team_page") for u in people_pages[: self.max_pages]]
        targets += [(u, "press_mention") for u in news_pages[: max(1, self.max_pages - len(targets))]]
        items = self._people(home, company, "homepage")
        for url, kind in targets:
            page = fetcher.fetch_page(url)
            if page.ok:
                items.extend(self._people(page, company, kind))
        note = (f"{len(self.external)} person(s) from other organisations (customer or partner quotes) were "
                "ignored." if self.external else None)
        return SourceResult(self.name, company.website_url, SourceStatus.RETRIEVED if items else
                            SourceStatus.NO_RESULTS, items, http_status=home.http_status,
                            failure_reason=note if items else " ".join(filter(None, [
                                "No named people with a role were found on the company's public pages.", note])),
                            duration_ms=int((time.perf_counter() - started) * 1000))

    def _people(self, page: FetchResult, company: CompanyRef, kind: str) -> list[PersonItem]:
        url = page.final_url or page.url
        soup = BeautifulSoup(page.html, "html.parser")
        title = clean(soup.title.get_text(" ")) if soup.title else None
        published, _how = html_published_date(page.html)
        items: list[PersonItem] = []
        for name, job, excerpt, profile in people_from_json_ld(page.html):
            items.append(self._item(url, name, job, excerpt, "team_page", profile, None, title, page))
        if kind == "homepage":
            return self._own_staff(items, company)  # homepages carry testimonials: structured data only
        if kind == "team_page":
            for name, job, excerpt in people_from_lines(html_to_text(page.html).splitlines()):
                items.append(self._item(url, name, job, excerpt, kind, profile_link_near(soup, name, url), published,
                                        title, page))
        # Press releases and blog posts: one item per article, with its own date where available.
        articles = soup.find_all("article") or [soup]
        for art in articles[:15]:
            text = html_to_text(str(art))
            time_tag = art.find("time") if hasattr(art, "find") else None
            when = parse_date(time_tag.get("datetime")) if time_tag and time_tag.get("datetime") else published
            link = art.find("a", href=True) if art is not soup else None
            press = kind == "press_mention"
            for name, job, excerpt in people_from_prose(text, company.name):
                items.append(self._item(urljoin(url, link["href"]) if link else url, name, job, excerpt,
                                        "press_mention" if press else "team_page", None, when if press else published,
                                        title, page, source="company_newsroom" if press else COMPANY_WEBSITE))
        return self._own_staff(items, company)

    def _own_staff(self, items: list[PersonItem], company: CompanyRef) -> list[PersonItem]:
        """Drop people whose title names another organisation (customers / partners quoted on the site)."""
        kept = []
        for it in items:
            org = roles.external_org(it.job_title or "", company.name)
            if org is None:
                kept.append(it)
            else:
                self.external.append({"name": it.full_name, "organisation": org, "url": it.source_url})
        return kept

    @staticmethod
    def _item(url, name, job, excerpt, kind, profile, published, page_title, page: FetchResult,
              source: str = COMPANY_WEBSITE) -> PersonItem:
        role = roles.classify(job)
        return PersonItem(source, url, name, job, excerpt, kind, role.department if role else None, profile,
                          published, None, None, page_title, retrieved_at=page.fetched_at)


class HunterDomainSearchAdapter:
    """Hunter.io Domain Search: people with a professional address Hunter *found* on a public page
    (`provenance=found`; pattern-inferred addresses are not requested). Uses `enrichment` for caching
    and request logging. Not configured → recorded as not accessible; discovery continues without it."""

    name = HUNTER_DOMAIN_SEARCH

    def __init__(self, enrichment):
        self.enrichment = enrichment  # app.contacts.enrichment.Enrichment | None

    def fetch(self, company: CompanyRef, ctx: SourceContext) -> SourceResult:
        if self.enrichment is None or not self.enrichment.configured:
            return SourceResult(self.name, None, SourceStatus.NOT_ACCESSIBLE,
                                failure_reason="Hunter.io is not configured (HUNTER_API_KEY is empty); contact "
                                               "discovery continued without it.")
        outcome = self.enrichment.domain_search(company.domain)
        url = "https://hunter.io/search/" + company.domain
        if outcome.status not in ("success", "not_found"):
            return SourceResult(self.name, url, SourceStatus.FAILED, http_status=outcome.http_status,
                                failure_reason=f"Hunter.io domain search: {outcome.error or outcome.status}.")
        items: list[PersonItem] = []
        for e in (outcome.data or {}).get("emails", []):
            first, last = (e.get("first_name") or "").strip(), (e.get("last_name") or "").strip()
            name = roles.clean_name(f"{first} {last}")
            if not name:
                continue
            position = (e.get("position") or "").strip() or None
            sources = e.get("sources") or []
            last_seen = max((parse_date(s.get("last_seen_on")) for s in sources if s.get("last_seen_on")),
                            default=None, key=lambda d: d or datetime.min.replace(tzinfo=UTC))
            still = any(s.get("still_on_page") for s in sources) if sources else None
            src_url = next((s.get("uri") for s in sources if s.get("uri")), None) or url
            role = roles.classify(position)
            ver = e.get("verification") or {}
            excerpt = f"Hunter.io record: {name}" + (f", {position}" if position else "") + (
                f" ({e.get('department')})" if e.get("department") else "") + (
                f"; seen on {len(sources)} public page(s)" if sources else "")
            items.append(PersonItem(
                self.name, src_url, name, position, excerpt, "provider_record",
                role.department if role else (e.get("department") or None),
                e.get("linkedin") if e.get("linkedin") and _is_profile(e["linkedin"]) else None,
                None, last_seen, still, None,
                email=e.get("value") if e.get("provenance", "found") in ("found", "previously_found") else None,
                email_provenance=e.get("provenance") or "found", email_score=e.get("confidence"),
                email_provider_status=ver.get("status"), email_provider_checked_on=ver.get("date")))
        return SourceResult(self.name, url, SourceStatus.RETRIEVED if items else SourceStatus.NO_RESULTS, items,
                            http_status=outcome.http_status,
                            failure_reason=None if items else "Hunter.io returned no named people for this domain.")


class RestrictedSourceAdapter:
    """A source that is never fetched (restricted or needs a licence). Recorded so the gap is visible."""

    def __init__(self, name: str, reason: str):
        self.name, self.reason = name, reason

    def fetch(self, company: CompanyRef, ctx: SourceContext) -> SourceResult:
        return SourceResult(self.name, None, SourceStatus.NOT_ACCESSIBLE, failure_reason=self.reason)


def default_adapters(enrichment, max_pages: int = 5) -> list:
    return [
        CompanyPeoplePagesAdapter(max_pages),
        HunterDomainSearchAdapter(enrichment),
        RestrictedSourceAdapter("linkedin", "LinkedIn is a restricted professional network and is never scraped. "
                                            "Profile links are kept only when a public company page links to them."),
        RestrictedSourceAdapter("conference_speakers", "No permitted conference-speaker source is configured; not "
                                                       "searched."),
    ]
