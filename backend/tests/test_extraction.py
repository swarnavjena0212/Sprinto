"""Parsing, page selection and field extraction on fixture HTML (no network)."""

from app.discovery.extract import SourcePage, extract_all
from app.discovery.html import Link, parse_html
from app.discovery.pages import select_pages
from app.discovery.validate import validate_fields
from app.models.enums import EvidenceKind, FieldStatus, PageType
from tests.fakeweb import BARE_HOME, RICH_ABOUT, RICH_CUSTOMERS, RICH_HOME, RICH_PRODUCT

ALL_TYPES = ["about", "product", "solutions", "customers", "industries", "security", "trust", "careers", "news"]


def _fields(pages):
    sources = [SourcePage(pt, url, parse_html(html, url)) for pt, url, html in pages]
    return {f.field: f for f in validate_fields(extract_all(sources, domain="ledgerline.io",
                                                            website_url="https://ledgerline.io/"))}


def test_parse_html_strips_chrome_and_reads_metadata():
    page = parse_html(RICH_HOME, "https://ledgerline.io/")
    assert page.title.startswith("Ledgerline")
    assert page.og["site_name"] == "Ledgerline"
    assert page.json_ld[0]["name"] == "Ledgerline"
    assert page.h1 == ["Accounts payable automation for finance teams"]
    assert "© Ledgerline" not in page.text  # footer removed
    assert "Trusted by 1,200 companies" in page.text


def test_page_selection_uses_only_discovered_internal_links():
    page = parse_html(RICH_HOME, "https://ledgerline.io/")
    chosen = select_pages(page.links, domain="ledgerline.io", homepage_url="https://ledgerline.io/",
                          wanted=ALL_TYPES, limit=10)
    urls = [p.url for p in chosen]
    assert urls == ["https://ledgerline.io/about", "https://ledgerline.io/product", "https://ledgerline.io/customers",
                    "https://ledgerline.io/security", "https://ledgerline.io/careers"]
    assert not any("login" in u or "twitter" in u or ".pdf" in u for u in urls)


def test_page_selection_respects_limit_and_never_invents_urls():
    links = [Link("https://ledgerline.io/about", "About"), Link("https://ledgerline.io/careers", "Careers")]
    chosen = select_pages(links, domain="ledgerline.io", homepage_url="https://ledgerline.io/", wanted=ALL_TYPES,
                          limit=1)
    assert [p.page_type for p in chosen] == [PageType.ABOUT]
    assert select_pages([], domain="x.io", homepage_url="https://x.io/", wanted=ALL_TYPES, limit=4) == []


def test_rich_site_extracts_fields_with_sources():
    f = _fields([
        (PageType.HOMEPAGE, "https://ledgerline.io/", RICH_HOME),
        (PageType.ABOUT, "https://ledgerline.io/about", RICH_ABOUT),
        (PageType.PRODUCT, "https://ledgerline.io/product", RICH_PRODUCT),
        (PageType.CUSTOMERS, "https://ledgerline.io/customers", RICH_CUSTOMERS),
    ])
    assert f["name"].value == "Ledgerline" and f["name"].status == FieldStatus.OBSERVED
    assert f["description"].value.startswith("Ledgerline automates invoicing")
    assert f["product_or_service"].value == "Accounts payable automation for finance teams"
    assert f["industry"].value == "Fintech" and f["industry"].status == FieldStatus.DERIVED
    assert f["industry"].evidence_kind == EvidenceKind.RULE_INFERENCE
    assert f["business_model"].value == "B2B SaaS"
    assert "fast-growing finance teams" in f["target_customers"].value
    assert f["geographic_market"].value == "Europe"  # "Trusted by 1,200 companies across Europe" on the homepage
    assert f["geographic_market"].source_url == "https://ledgerline.io/"
    assert f["company_size"].value == "85 employees (stated)"
    assert f["funding_stage"].value == "series_a"
    assert "Series A" in f["funding_stage"].excerpt
    for field in f.values():
        if field.status != FieldStatus.NOT_AVAILABLE:
            assert field.source_url and field.excerpt, field.field


def test_incomplete_metadata_is_not_available_not_invented():
    f = _fields([(PageType.HOMEPAGE, "https://ledgerline.io/", BARE_HOME)])
    assert f["website"].status == FieldStatus.OBSERVED
    for name in ("name", "description", "industry", "business_model", "target_customers", "geographic_market",
                 "company_size", "funding_stage", "product_or_service"):
        assert f[name].status == FieldStatus.NOT_AVAILABLE, name
        assert f[name].value is None


def test_funding_needs_explicit_evidence():
    html = "<html><body><p>We help seed-stage startups with Series A readiness.</p></body></html>"
    f = _fields([(PageType.HOMEPAGE, "https://ledgerline.io/", html)])
    assert f["funding_stage"].status == FieldStatus.NOT_AVAILABLE
