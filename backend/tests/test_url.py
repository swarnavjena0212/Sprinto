"""4. URL validation and 5. domain normalisation (pure unit tests, no database)."""

import pytest

from app.utils.url import InvalidWebsiteError, name_from_domain, normalise_website


@pytest.mark.parametrize(
    ("raw", "domain"),
    [
        ("ledgerline.io", "ledgerline.io"),
        ("https://ledgerline.io", "ledgerline.io"),
        ("http://www.Ledgerline.IO/", "ledgerline.io"),
        ("  https://www.ledgerline.io/pricing?ref=x#top  ", "ledgerline.io"),
        ("https://ledgerline.io:8443/about", "ledgerline.io"),
        ("app.ledgerline.co.uk", "app.ledgerline.co.uk"),
        ("ledgerline.io.", "ledgerline.io"),
    ],
)
def test_normalises_to_bare_lowercase_domain(raw, domain):
    site = normalise_website(raw)
    assert site.domain == domain
    assert site.url == f"https://{domain}"


@pytest.mark.parametrize(
    "raw",
    [
        "",
        "   ",
        "not a url",
        "ledgerline",  # no TLD
        "ftp://ledgerline.io",
        "javascript:alert(1)",
        "https://192.168.1.10",
        "http://localhost:3000",
        "https://user:pass@ledgerline.io",
        "https://-bad-.io",
        "https://" + "a" * 64 + ".io",  # label > 63 chars
        "https://ledgerline.io/" + "x" * 2100,
    ],
)
def test_rejects_invalid_websites(raw):
    with pytest.raises(InvalidWebsiteError):
        normalise_website(raw)


def test_name_from_domain():
    assert name_from_domain("ledger-line.io") == "Ledger Line"
    assert name_from_domain("quaystack.com") == "Quaystack"
