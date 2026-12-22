"""CSV upload: file checks, required column, blank/invalid/duplicate rows reported with line numbers."""

import pytest

from app.discovery.csv_input import CsvError, parse_csv
from tests.fakeweb import simple_home


def _parse(text: str, name="list.csv", ctype="text/csv"):
    return parse_csv(name, ctype, text.encode("utf-8-sig"), max_bytes=1_000_000, max_rows=200)


def test_parses_rows_with_line_numbers_and_blank_rows():
    rows = _parse("Company,Website\nAcme,acme.io\nBlank,\nBeta,https://beta.io\n\n")
    assert [(r.row_number, r.value) for r in rows] == [(2, "acme.io"), (3, ""), (4, "https://beta.io")]


@pytest.mark.parametrize("header", ["url", "Domain", "company website", "WEBSITE"])
def test_accepts_known_column_names(header):
    assert _parse(f"{header}\nacme.io\n")[0].value == "acme.io"


def test_missing_column_is_rejected_with_found_columns():
    with pytest.raises(CsvError) as exc:
        _parse("name,city\nAcme,London\n")
    assert exc.value.details["found_columns"] == ["name", "city"]


@pytest.mark.parametrize("name,ctype,body,msg", [
    ("list.xlsx", "text/csv", "website\nacme.io", ".csv"),
    ("list.csv", "image/png", "website\nacme.io", "Unsupported"),
    ("list.csv", "text/csv", "", "empty"),
    ("list.csv", "text/csv", "website\n", "no rows"),
])
def test_file_level_errors(name, ctype, body, msg):
    with pytest.raises(CsvError) as exc:
        _parse(body, name, ctype)
    assert msg in exc.value.message


def test_non_utf8_is_rejected():
    with pytest.raises(CsvError):
        parse_csv("l.csv", "text/csv", "website\ncafé.io".encode("latin-1"), max_bytes=1000, max_rows=10)


def test_upload_endpoint_reports_every_row(client, web, db):
    web.site("acme.io", simple_home("Acme"))
    web.site("beta.io", simple_home("Beta"))
    csv = "company,website\nAcme,acme.io\nBlank,\nBad,ftp://files.example\nAcme again,https://www.acme.io/pricing\nBeta,beta.io\n"
    res = client.post("/api/v1/discovery/upload", files={"file": ("leads.csv", csv.encode(), "text/csv")})
    assert res.status_code == 200, res.text
    body = res.json()
    assert [(r["row_number"], r["outcome"]) for r in body["results"]] == [
        (2, "created"), (3, "blank"), (4, "invalid"), (5, "duplicate_in_batch"), (6, "created"),
    ]
    assert body["summary"]["blank"] == 1 and body["summary"]["invalid"] == 1
    status = client.get(f"/api/v1/discovery/{body['batch_id']}").json()
    assert status["source_type"] == "csv_upload" and status["file_name"] == "leads.csv"


def test_upload_endpoint_rejects_missing_column(client):
    res = client.post("/api/v1/discovery/upload", files={"file": ("x.csv", b"name\nAcme\n", "text/csv")})
    assert res.status_code == 422
    assert res.json()["error"]["code"] == "invalid_csv"
