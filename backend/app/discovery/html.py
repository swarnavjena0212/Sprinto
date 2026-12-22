"""Turn raw HTML into structured, readable parts. Pure functions, no network."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from urllib.parse import urljoin

from bs4 import BeautifulSoup

MAX_TEXT_CHARS = 30_000
_WS = re.compile(r"[ \t\r\f\v]+")
_NOISE_TAGS = ("script", "style", "noscript", "svg", "template", "iframe", "canvas", "form")
_CHROME_TAGS = ("nav", "footer", "header", "aside")


@dataclass
class Link:
    url: str
    text: str


@dataclass
class ParsedPage:
    url: str
    title: str | None = None
    meta_description: str | None = None
    og: dict[str, str] = field(default_factory=dict)
    json_ld: list[dict] = field(default_factory=list)
    h1: list[str] = field(default_factory=list)
    links: list[Link] = field(default_factory=list)
    text: str = ""  # readable main text, paragraphs separated by newlines
    has_password_field: bool = False


def clean(value: str | None) -> str | None:
    if value is None:
        return None
    value = _WS.sub(" ", value.replace("\u00a0", " ")).strip()
    return value or None


def parse_html(html: str, url: str) -> ParsedPage:
    soup = BeautifulSoup(html, "html.parser")
    page = ParsedPage(url=url)

    if soup.title and soup.title.string:
        page.title = clean(soup.title.string)

    for meta in soup.find_all("meta"):
        name = (meta.get("name") or "").lower()
        prop = (meta.get("property") or "").lower()
        content = clean(meta.get("content"))
        if not content:
            continue
        if name == "description" and not page.meta_description:
            page.meta_description = content
        if prop.startswith("og:") and prop not in page.og:
            page.og[prop[3:]] = content

    for script in soup.find_all("script", type="application/ld+json"):
        page.json_ld.extend(_parse_json_ld(script.string or script.get_text() or ""))

    page.has_password_field = soup.find("input", attrs={"type": "password"}) is not None

    for a in soup.find_all("a", href=True):
        href = a["href"].strip()
        if not href or href.startswith(("#", "mailto:", "tel:", "javascript:")):
            continue
        page.links.append(Link(url=urljoin(url, href), text=clean(a.get_text(" ")) or ""))

    for tag in soup(_NOISE_TAGS):
        tag.decompose()
    page.h1 = [t for t in (clean(h.get_text(" ")) for h in soup.find_all("h1")) if t][:3]

    for tag in soup(_CHROME_TAGS):
        tag.decompose()
    root = soup.find("main") or soup.body or soup
    blocks: list[str] = []
    for el in root.find_all(["h1", "h2", "h3", "p", "li", "blockquote", "td"]):
        if el.find(["p", "li"]):  # skip containers; their children are visited
            continue
        text = clean(el.get_text(" "))
        if text and (len(text) > 2):
            blocks.append(text)
    if not blocks:
        fallback = clean(root.get_text(" "))
        if fallback:
            blocks.append(fallback)
    page.text = "\n".join(_dedupe(blocks))[:MAX_TEXT_CHARS]
    return page


def _dedupe(items: list[str]) -> list[str]:
    seen: set[str] = set()
    out = []
    for item in items:
        if item not in seen:
            seen.add(item)
            out.append(item)
    return out


def _parse_json_ld(raw: str) -> list[dict]:
    try:
        data = json.loads(raw)
    except (ValueError, TypeError):
        return []
    items = data if isinstance(data, list) else [data]
    out: list[dict] = []
    for item in items:
        if isinstance(item, dict):
            graph = item.get("@graph")
            if isinstance(graph, list):
                out.extend(g for g in graph if isinstance(g, dict))
            else:
                out.append(item)
    return out


def organization_ld(page: ParsedPage) -> dict | None:
    """The first JSON-LD node describing an organisation, if any."""
    for node in page.json_ld:
        types = node.get("@type")
        types = types if isinstance(types, list) else [types]
        if any(isinstance(t, str) and t in {"Organization", "Corporation", "LocalBusiness", "OnlineBusiness"}
               for t in types):
            return node
    return None
