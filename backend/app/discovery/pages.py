"""Choose a few useful internal pages to read, from links actually found on the homepage.

No URL is ever guessed: if the homepage does not link to an About page, none is fetched.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from urllib.parse import urlsplit

from app.discovery.html import Link
from app.models.enums import PageType
from app.utils.url import canonical_page_url, same_site

# Path segments / link text that identify a page type. Checked in this order.
_PATTERNS: dict[PageType, tuple[str, ...]] = {
    PageType.ABOUT: ("about", "about-us", "company", "who-we-are", "our-story", "team"),
    PageType.PRODUCT: ("product", "products", "platform", "features", "how-it-works"),
    PageType.SOLUTIONS: ("solutions", "solution", "use-cases", "services"),
    PageType.CUSTOMERS: ("customers", "customer-stories", "case-studies", "testimonials"),
    PageType.INDUSTRIES: ("industries", "industry", "sectors"),
    PageType.SECURITY: ("security",),
    PageType.TRUST: ("trust", "trust-center", "compliance"),
    PageType.CAREERS: ("careers", "jobs", "join-us", "hiring", "work-with-us"),
    PageType.NEWS: ("news", "press", "newsroom", "blog", "media"),
    PageType.PRICING: ("pricing", "plans"),
}
_SKIP_PATH = re.compile(
    r"(login|signin|sign-in|signup|sign-up|register|account|cart|checkout|logout|privacy|terms|cookie|legal|"
    r"\.(pdf|zip|png|jpe?g|gif|svg|mp4|webp|xml|json|docx?|xlsx?)$)",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class SelectedPage:
    url: str
    page_type: PageType
    link_text: str


def classify(link: Link) -> PageType | None:
    path = urlsplit(link.url).path.lower().strip("/")
    segments = [s for s in path.split("/") if s]
    text = link.text.lower()
    for page_type, words in _PATTERNS.items():
        # Shallow paths only (/about, /company/about) — deep blog posts are not "the" page.
        if segments and len(segments) <= 2 and any(seg in words for seg in segments):
            return page_type
        if text and len(text) <= 40 and any(re.fullmatch(rf"(our )?{re.escape(w.replace('-', ' '))}( us)?", text)
                                            for w in words):
            return page_type
    return None


def select_pages(
    links: list[Link], *, domain: str, homepage_url: str, wanted: list[str], limit: int
) -> list[SelectedPage]:
    """Up to `limit` same-site pages, at most one per type, in the priority order of `wanted`."""
    if limit <= 0:
        return []
    home = canonical_page_url(homepage_url)
    best: dict[PageType, SelectedPage] = {}
    seen: set[str] = {home}
    for link in links:
        parts = urlsplit(link.url)
        if parts.scheme not in ("http", "https") or not same_site(parts.hostname, domain):
            continue
        if parts.query or _SKIP_PATH.search(parts.path):
            continue
        url = canonical_page_url(link.url)
        if url in seen:
            continue
        page_type = classify(link)
        if page_type is None or page_type.value not in wanted or page_type in best:
            continue
        seen.add(url)
        best[page_type] = SelectedPage(url=url, page_type=page_type, link_text=link.text[:100])

    ordered = [best[PageType(t)] for t in wanted if t in PageType._value2member_map_ and PageType(t) in best]
    return ordered[:limit]
