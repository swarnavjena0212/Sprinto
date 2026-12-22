"""3. Company creation and 7. listing, pagination, search, filter, sort."""

import uuid

import pytest
from sqlalchemy import text


def test_create_company_normalises_and_records_source(client):
    res = client.post(
        "/api/v1/companies",
        json={"website_url": "https://www.Ledgerline.io/pricing", "name": "Ledgerline", "funding_stage": "series_b"},
    )
    assert res.status_code == 201, res.text
    body = res.json()
    assert body["domain"] == "ledgerline.io"
    assert body["website_url"] == "https://ledgerline.io"
    assert body["name"] == "Ledgerline"
    assert body["funding_stage"] == "series_b"
    assert body["workflow_status"] == "new"
    assert [s["source_type"] for s in body["discovery_sources"]] == ["api"]

    fetched = client.get(f"/api/v1/companies/{body['id']}")
    assert fetched.status_code == 200
    assert fetched.json()["domain"] == "ledgerline.io"


def test_create_company_derives_name_when_missing(client):
    body = client.post("/api/v1/companies", json={"website_url": "north-pass.io"}).json()
    assert body["name"] == "North Pass"


def test_create_company_duplicate_domain_conflicts(client):
    first = client.post("/api/v1/companies", json={"website_url": "ledgerline.io"}).json()
    res = client.post("/api/v1/companies", json={"website_url": "http://WWW.ledgerline.io/"})
    assert res.status_code == 409
    err = res.json()["error"]
    assert err["code"] == "conflict"
    assert err["details"]["company_id"] == first["id"]


@pytest.mark.parametrize(
    "payload",
    [
        {},
        {"website_url": ""},
        {"website_url": "not a url"},
        {"website_url": "ledgerline.io", "funding_stage": "series_z"},
        {"website_url": "ledgerline.io", "name": "x" * 201},
    ],
)
def test_create_company_rejects_invalid_input(client, payload):
    res = client.post("/api/v1/companies", json=payload)
    assert res.status_code == 422
    assert res.json()["error"]["code"] == "validation_error"


def test_get_company_unknown_and_malformed_ids(client):
    assert client.get(f"/api/v1/companies/{uuid.uuid4()}").status_code == 404
    assert client.get("/api/v1/companies/not-a-uuid").status_code == 422


def _seed(client, n: int):
    for i in range(n):
        client.post("/api/v1/companies", json={"website_url": f"company{i:02d}.io", "name": f"Company {i:02d}"})


def test_list_pagination(client):
    _seed(client, 25)
    page1 = client.get("/api/v1/companies", params={"page": 1, "page_size": 10}).json()
    page3 = client.get("/api/v1/companies", params={"page": 3, "page_size": 10}).json()
    assert page1["total"] == 25 and page1["pages"] == 3
    assert len(page1["items"]) == 10
    assert len(page3["items"]) == 5
    all_ids = [
        c["id"]
        for p in (1, 2, 3)
        for c in client.get("/api/v1/companies", params={"page": p, "page_size": 10}).json()["items"]
    ]
    assert len(set(all_ids)) == 25  # no overlap or gaps across pages


def test_list_empty(client):
    body = client.get("/api/v1/companies").json()
    assert body == {"items": [], "total": 0, "page": 1, "page_size": 20, "pages": 0}


def test_list_search_sort_and_status_filter(client, db):
    for site, name in [("ledgerline.io", "Ledgerline"), ("brightwire.com", "Brightwire"), ("quaystack.dev", "Quaystack")]:
        client.post("/api/v1/companies", json={"website_url": site, "name": name})
    db.execute(text("UPDATE companies SET workflow_status = 'needs_review' WHERE domain = 'quaystack.dev'"))
    db.commit()

    by_name = client.get("/api/v1/companies", params={"sort": "name"}).json()["items"]
    assert [c["name"] for c in by_name] == ["Brightwire", "Ledgerline", "Quaystack"]

    search = client.get("/api/v1/companies", params={"search": "WIRE"}).json()
    assert [c["domain"] for c in search["items"]] == ["brightwire.com"]

    # LIKE wildcards in the search term are treated literally.
    assert client.get("/api/v1/companies", params={"search": "%"}).json()["total"] == 0

    review = client.get("/api/v1/companies", params={"status": "needs_review"}).json()
    assert [c["domain"] for c in review["items"]] == ["quaystack.dev"]

    multi = client.get("/api/v1/companies", params=[("status", "needs_review"), ("status", "new")]).json()
    assert multi["total"] == 3


@pytest.mark.parametrize(
    "params",
    [{"page": 0}, {"page_size": 0}, {"page_size": 1000}, {"status": "bogus"}, {"sort": "password"}],
)
def test_list_rejects_invalid_query(client, params):
    assert client.get("/api/v1/companies", params=params).status_code == 422
