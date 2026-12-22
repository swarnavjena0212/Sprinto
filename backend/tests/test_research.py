"""8. Evidence retrieval, 9. assessment retrieval, 10. human decision audit records.

Evidence and assessments are inserted directly as *test fixtures* — the API
never fabricates them; it only reads what a (future) workflow has stored.
"""

import uuid
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import func, select, text
from sqlalchemy.exc import DBAPIError

from app.models import BuyingSignal, Evidence, HumanDecision, IcpAssessment


@pytest.fixture()
def company_id(client) -> str:
    return client.post("/api/v1/companies", json={"website_url": "ledgerline.io"}).json()["id"]


# --- 8. Evidence -------------------------------------------------------------


def test_evidence_empty_until_research_runs(client, company_id):
    res = client.get(f"/api/v1/companies/{company_id}/evidence")
    assert res.status_code == 200
    assert res.json() == []


def test_evidence_returned_newest_first_with_kind(client, db, company_id):
    now = datetime.now(UTC)
    db.add_all(
        [
            Evidence(company_id=uuid.UUID(company_id), source_url="https://ledgerline.io/security",
                     page_title="Security", excerpt="SOC 2 Type II audit in progress.",
                     category="compliance", kind="observed_fact", collected_at=now - timedelta(days=1)),
            Evidence(company_id=uuid.UUID(company_id), source_url="https://ledgerline.io/security",
                     excerpt="Likely needs certification before enterprise deals close.",
                     category="compliance", kind="ai_inference", collected_at=now,
                     reliability_notes="Inference from the excerpt above."),
        ]
    )
    db.commit()
    items = client.get(f"/api/v1/companies/{company_id}/evidence").json()
    assert [e["kind"] for e in items] == ["ai_inference", "observed_fact"]
    assert items[1]["page_title"] == "Security"


def test_research_endpoints_404_for_unknown_company(client):
    missing = uuid.uuid4()
    for path in ("evidence", "assessment", "signals", "decisions"):
        res = client.get(f"/api/v1/companies/{missing}/{path}")
        assert res.status_code == 404, path
        assert res.json()["error"]["code"] == "not_found"


# --- 9. Assessments ------------------------------------------------------------


def test_assessment_null_when_not_assessed(client, company_id):
    res = client.get(f"/api/v1/companies/{company_id}/assessment")
    assert res.status_code == 200
    assert res.json() is None


def test_latest_assessment_with_evidence_refs(client, db, company_id):
    cid = uuid.UUID(company_id)
    ev = Evidence(company_id=cid, source_url="https://ledgerline.io", excerpt="B2B SaaS for finance teams.",
                  category="company_profile", kind="observed_fact")
    db.add(ev)
    db.flush()
    now = datetime.now(UTC)
    older = IcpAssessment(company_id=cid, icp_score=40, qualification_status="insufficient_evidence",
                          explanation="Not enough pages read.", missing_information=["funding stage"],
                          assessed_by="rule", assessed_at=now - timedelta(hours=2))
    newer = IcpAssessment(company_id=cid, icp_score=82, qualification_status="qualified",
                          explanation="B2B SaaS, Series B.", missing_information=[],
                          assessed_by="ai_agent", rubric_version="v1", assessed_at=now, evidence=[ev])
    db.add_all([older, newer])
    db.commit()

    body = client.get(f"/api/v1/companies/{company_id}/assessment").json()
    assert body["id"] == str(newer.id)
    assert body["icp_score"] == 82
    assert body["qualification_status"] == "qualified"
    assert body["supporting_evidence_ids"] == [str(ev.id)]


def test_assessment_score_constraint(db, company_id):
    db.add(IcpAssessment(company_id=uuid.UUID(company_id), icp_score=150, qualification_status="qualified",
                         explanation="x", assessed_by="rule"))
    with pytest.raises(DBAPIError):
        db.commit()
    db.rollback()


def test_signals_are_separate_from_assessment(client, db, company_id):
    assert client.get(f"/api/v1/companies/{company_id}/signals").json() == []
    db.add(BuyingSignal(company_id=uuid.UUID(company_id), category="security_compliance_hiring",
                        description="Hiring a Compliance Manager.", strength="strong"))
    db.commit()
    signals = client.get(f"/api/v1/companies/{company_id}/signals").json()
    assert [s["strength"] for s in signals] == ["strong"]
    # A signal does not create or change an ICP assessment.
    assert client.get(f"/api/v1/companies/{company_id}/assessment").json() is None


# --- 10. Human decisions ------------------------------------------------------


def test_decisions_append_and_track_status(client, company_id):
    url = f"/api/v1/companies/{company_id}/decisions"
    first = client.post(url, json={"decision_type": "status_change", "new_status": "needs_review",
                                   "reviewer": "growth.lead", "comments": "Check funding"})
    second = client.post(url, json={"decision_type": "approve_outreach", "reviewer": "growth.lead"})
    assert first.status_code == 201 and second.status_code == 201

    trail = client.get(url).json()
    assert [(d["previous_status"], d["new_status"]) for d in trail] == [
        ("new", "needs_review"),
        ("needs_review", "approved_for_outreach"),
    ]
    assert trail[0]["comments"] == "Check funding"
    company = client.get(f"/api/v1/companies/{company_id}").json()
    assert company["workflow_status"] == "approved_for_outreach"


def test_decision_without_status_change_keeps_status(client, company_id):
    res = client.post(f"/api/v1/companies/{company_id}/decisions",
                      json={"decision_type": "qualification_override", "reviewer": "growth.lead",
                            "comments": "Fit despite low score"})
    assert res.status_code == 201
    assert res.json()["previous_status"] is None and res.json()["new_status"] is None
    assert client.get(f"/api/v1/companies/{company_id}").json()["workflow_status"] == "new"


@pytest.mark.parametrize(
    "payload",
    [
        {"decision_type": "status_change", "reviewer": "x"},  # missing new_status
        {"decision_type": "reject_company", "new_status": "approved_for_outreach", "reviewer": "x"},
    ],
)
def test_invalid_decisions_are_rejected(client, company_id, payload):
    res = client.post(f"/api/v1/companies/{company_id}/decisions", json=payload)
    assert res.status_code == 422
    assert res.json()["error"]["code"] == "invalid_decision"


def test_decision_requires_reviewer(client, company_id):
    res = client.post(f"/api/v1/companies/{company_id}/decisions",
                      json={"decision_type": "reject_company", "reviewer": ""})
    assert res.status_code == 422


def test_audit_trail_cannot_be_modified_or_deleted(client, db, company_id):
    client.post(f"/api/v1/companies/{company_id}/decisions",
                json={"decision_type": "reject_company", "reviewer": "growth.lead"})
    with pytest.raises(DBAPIError, match="append-only"):
        db.execute(text("UPDATE human_decisions SET reviewer = 'someone else'"))
    db.rollback()
    with pytest.raises(DBAPIError, match="append-only"):
        db.execute(text("DELETE FROM human_decisions"))
    db.rollback()
    # Nor can the company be hard-deleted out from under its decisions.
    with pytest.raises(DBAPIError):
        db.execute(text("DELETE FROM companies"))
    db.rollback()
    assert db.scalar(select(func.count()).select_from(HumanDecision)) == 1
