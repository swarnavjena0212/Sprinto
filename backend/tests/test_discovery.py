"""Discovery end to end: submit → validate → normalise → de-duplicate → retrieve → extract → persist.

Research runs inline (InlineRunner) against FakeWeb fixtures — never real websites.
"""

from sqlalchemy import func, select

from app.models import (
    Company,
    CompanyFieldExtraction,
    DiscoverySource,
    Evidence,
    PageRetrieval,
    WorkflowExecution,
)
from app.repositories.companies import insert_company_if_absent
from tests.fakeweb import (
    BARE_HOME,
    LOGIN_HOME,
    RICH_ABOUT,
    RICH_CUSTOMERS,
    RICH_HOME,
    RICH_PRODUCT,
    simple_home,
)


def _rich_site(web):
    web.site("ledgerline.io", RICH_HOME, pages={
        "/about": RICH_ABOUT, "/product": RICH_PRODUCT, "/customers": RICH_CUSTOMERS,
        "/careers": "<html><body><main><p>We are hiring engineers.</p></main></body></html>",
        "/security": "<html><body><main><p>SOC 2 Type II report available on request.</p></main></body></html>",
    })


def _submit(client, websites, **kw):
    res = client.post("/api/v1/discovery/submit", json={"websites": websites, **kw})
    assert res.status_code == 200, res.text
    return res.json()


def test_submit_classifies_every_entry(client, db, web):
    web.site("ledgerline.io", simple_home("Ledgerline"))
    web.site("brightwire.com", simple_home("Brightwire"))
    client.post("/api/v1/companies", json={"website_url": "existing.io"})
    web.site("existing.io", simple_home("Existing"))
    body = _submit(client, [
        "ledgerline.io",
        "https://www.LEDGERLINE.io/about#team",  # same domain as above
        "existing.io",  # already in the database, never researched → queued again
        "not a url",
        "   ",
        "brightwire.com",
    ])
    assert [r["outcome"] for r in body["results"]] == [
        "created", "duplicate_in_batch", "requeued", "invalid", "blank", "created",
    ]
    assert body["summary"] == {"received": 6, "created": 2, "requeued": 1, "already_exists": 0,
                               "duplicate_in_batch": 1, "invalid": 1, "blank": 1}
    assert body["results"][3]["message"]  # the reason for an invalid entry is reported

    assert set(db.scalars(select(Company.domain))) == {"existing.io", "ledgerline.io", "brightwire.com"}
    sources = db.scalars(select(DiscoverySource).where(DiscoverySource.batch_id == body["batch_id"])).all()
    assert sorted(s.submitted_url for s in sources) == ["brightwire.com", "existing.io", "ledgerline.io"]


def test_five_companies_end_to_end_with_partial_failures(client, db, web):
    _rich_site(web)
    web.site("bookly.io", simple_home("Bookly"))
    web.site("quietco.io", BARE_HOME)  # reachable, but almost no usable information
    web.down.add("offline.io")  # unreachable
    web.site("members.io", LOGIN_HOME)  # login wall

    body = _submit(client, ["ledgerline.io", "bookly.io", "quietco.io", "offline.io", "members.io"])
    batch_id = body["batch_id"]
    status = client.get(f"/api/v1/discovery/{batch_id}").json()

    by_domain = {c["domain"]: c for c in status["companies"]}
    assert by_domain["ledgerline.io"]["status"] == "partially_completed" or by_domain["ledgerline.io"]["status"] == "completed"
    assert by_domain["bookly.io"]["status"] in ("completed", "partially_completed")
    assert by_domain["quietco.io"]["status"] == "partially_completed"
    assert by_domain["offline.io"]["status"] == "failed"
    assert "connect" in by_domain["offline.io"]["error_details"].lower()
    assert by_domain["members.io"]["status"] == "failed"
    assert "login" in by_domain["members.io"]["error_details"].lower()
    assert status["status"] == "partially_completed"  # one failure did not stop the batch
    assert status["counts"]["total"] == 5 and status["counts"]["failed"] == 2

    companies = {c.domain: c for c in db.scalars(select(Company))}
    assert companies["ledgerline.io"].name == "Ledgerline"
    assert companies["ledgerline.io"].industry == "Fintech"
    assert companies["ledgerline.io"].funding_stage == "series_a"
    assert companies["ledgerline.io"].workflow_status == "researched"
    assert companies["offline.io"].research_status == "incomplete"
    assert companies["offline.io"].workflow_status == "new"  # unreachable ≠ unsuitable
    assert companies["quietco.io"].research_status == "incomplete"

    results = client.get(f"/api/v1/discovery/{batch_id}/results").json()
    quiet = next(i for i in results["items"] if i["domain"] == "quietco.io")
    assert "description" in quiet["unavailable_fields"] and "industry" in quiet["unavailable_fields"]


def test_evidence_and_field_sources_are_persisted(client, db, web):
    _rich_site(web)
    body = _submit(client, ["ledgerline.io"])
    company_id = body["results"][0]["company_id"]

    research = client.get(f"/api/v1/companies/{company_id}/research").json()
    assert research["execution"]["status"] == "completed"
    page_types = [p["page_type"] for p in research["pages"]]
    assert page_types[0] == "homepage" and "about" in page_types and "customers" in page_types
    assert all(p["status"] == "retrieved" for p in research["pages"])
    fields = {f["field"]: f for f in research["fields"]}
    assert fields["industry"]["status"] == "derived" and fields["industry"]["method"] == "keyword_rule"
    assert fields["company_size"]["source_url"] == "https://ledgerline.io/about"

    evidence = client.get(f"/api/v1/companies/{company_id}/evidence").json()
    assert evidence, "evidence rows should be stored"
    for e in evidence:
        assert e["source_url"].startswith("https://ledgerline.io")
        assert e["excerpt"] and e["collected_at"] and e["execution_id"]
        assert e["kind"] in ("observed_fact", "rule_inference")
    kinds = {e["kind"] for e in evidence}
    assert kinds == {"observed_fact", "rule_inference"}

    # Every non-missing field links to an evidence row; missing fields have none.
    for row in db.scalars(select(CompanyFieldExtraction)):
        assert (row.evidence_id is None) == (row.status == "not_available")
    # No buying signals or assessments are created in this phase.
    assert client.get(f"/api/v1/companies/{company_id}/signals").json() == []
    assert client.get(f"/api/v1/companies/{company_id}/assessment").json() is None


def test_duplicate_submission_does_not_duplicate_or_rerun(client, db, web):
    _rich_site(web)
    first = _submit(client, ["ledgerline.io"])
    second = _submit(client, ["https://www.ledgerline.io/"])
    assert first["results"][0]["outcome"] == "created"
    assert second["results"][0]["outcome"] == "already_exists"
    assert second["results"][0]["company_id"] == first["results"][0]["company_id"]
    assert second["status"] == "completed"
    assert db.scalar(select(func.count()).select_from(Company)) == 1
    assert db.scalar(select(func.count()).select_from(WorkflowExecution)) == 1


def test_retry_failed_retrieval_reuses_company(client, db, web):
    web.down.add("flaky.io")
    body = _submit(client, ["flaky.io", "bookly.io"])
    web.site("bookly.io", simple_home("Bookly"))  # bookly was also down (not registered) on first run
    batch_id = body["batch_id"]
    assert client.get(f"/api/v1/discovery/{batch_id}").json()["status"] == "failed"

    web.down.discard("flaky.io")
    web.site("flaky.io", simple_home("Flaky"))
    res = client.post(f"/api/v1/discovery/{batch_id}/retry")
    assert res.status_code == 200, res.text
    status = res.json()
    assert {c["status"] for c in status["companies"]} <= {"completed", "partially_completed"}
    assert db.scalar(select(func.count()).select_from(Company)) == 2  # no duplicate companies
    assert db.scalar(select(func.count()).select_from(WorkflowExecution)) == 4  # two runs each
    flaky = db.scalar(select(Company).where(Company.domain == "flaky.io"))
    assert flaky.name == "Flaky" and flaky.workflow_status == "researched"

    # Research view shows the latest run only.
    research = client.get(f"/api/v1/companies/{flaky.id}/research").json()
    assert research["pages"][0]["status"] == "retrieved"


def test_retry_with_nothing_to_retry_is_409(client, web):
    web.site("bookly.io", simple_home("Bookly"))
    body = _submit(client, ["bookly.io"])
    status = client.get(f"/api/v1/discovery/{body['batch_id']}").json()
    if status["status"] == "completed":
        res = client.post(f"/api/v1/discovery/{body['batch_id']}/retry")
        assert res.status_code == 409 and res.json()["error"]["code"] == "nothing_to_retry"


def test_status_reflects_queue_before_research_runs(client, runner, web):
    """Frontend polls this endpoint: before work starts every company shows 'queued'."""
    web.site("bookly.io", simple_home("Bookly"))
    runner.paused = True
    body = _submit(client, ["bookly.io"])
    before = client.get(f"/api/v1/discovery/{body['batch_id']}").json()
    assert before["status"] == "queued" and before["companies"][0]["status"] == "queued"
    assert before["counts"]["queued"] == 1
    runner.drain()
    after = client.get(f"/api/v1/discovery/{body['batch_id']}").json()
    assert after["status"] in ("completed", "partially_completed")
    assert after["completed_at"] is not None


def test_resubmitting_queued_company_is_not_requeued(client, runner, db, web):
    runner.paused = True
    _submit(client, ["bookly.io"])
    second = _submit(client, ["bookly.io"])
    assert second["results"][0]["outcome"] == "already_exists"
    assert "in progress" in second["results"][0]["message"]
    assert db.scalar(select(func.count()).select_from(WorkflowExecution)) == 1


def test_one_company_crash_does_not_stop_others(client, db, web, monkeypatch):
    import app.discovery.research as research

    web.site("good.io", simple_home("Good"))
    web.site("boom.io", simple_home("Boom"))
    original = research.extract_all

    def flaky_extract(pages, *, domain, website_url):
        if domain == "boom.io":
            raise RuntimeError("parser exploded")
        return original(pages, domain=domain, website_url=website_url)

    monkeypatch.setattr(research, "extract_all", flaky_extract)
    body = _submit(client, ["boom.io", "good.io"])
    status = client.get(f"/api/v1/discovery/{body['batch_id']}").json()
    by_domain = {c["domain"]: c for c in status["companies"]}
    assert by_domain["boom.io"]["status"] == "failed"
    assert "parser exploded" not in by_domain["boom.io"]["error_details"]  # internals not leaked
    assert by_domain["good.io"]["status"] in ("completed", "partially_completed")
    assert db.scalar(select(func.count()).select_from(PageRetrieval)) >= 1
    assert db.scalar(select(func.count()).select_from(Evidence).join(Company).where(Company.domain == "good.io")) > 0


def test_unique_constraint_wins_a_race(db):
    """Even if two writers both passed the 'does it exist?' check, only one row is inserted."""
    values = {"name": "Race", "website_url": "https://race.io", "domain": "race.io", "workflow_status": "new"}
    assert insert_company_if_absent(db, values) is not None
    assert insert_company_if_absent(db, values) is None
    db.commit()
    assert db.scalar(select(func.count()).where(Company.domain == "race.io")) == 1


def test_submit_validates_request(client):
    assert client.post("/api/v1/discovery/submit", json={"websites": []}).status_code == 422
    assert client.post("/api/v1/discovery/submit", json={}).status_code == 422
    assert client.post("/api/v1/discovery/submit", json={"websites": ["a.io"], "source_type": "x"}).status_code == 422


def test_submit_rejects_oversized_batch(client):
    res = client.post("/api/v1/discovery/submit", json={"websites": [f"c{i}.io" for i in range(201)]})
    assert res.status_code == 413
    assert res.json()["error"]["code"] == "batch_too_large"


def test_unknown_batch_is_404(client):
    res = client.get("/api/v1/discovery/00000000-0000-0000-0000-000000000000")
    assert res.status_code == 404
