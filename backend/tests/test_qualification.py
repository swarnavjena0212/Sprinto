"""ICP qualification agent (Part 5). Gemini is replaced by FakeProvider; evidence comes from FakeWeb research."""

from __future__ import annotations

import uuid

import pytest
from sqlalchemy import select

from app.core.config import get_settings
from app.main import app
from app.models import Company, Evidence, IcpAssessment, WorkflowExecution
from app.qualification import llm as llm_module
from app.qualification.llm import (
    AINotConfiguredError,
    GeminiProvider,
    LLMRateLimitError,
    LLMUnavailableError,
    build_provider,
    get_llm_provider_factory,
)
from app.qualification.schemas import ModelAssessment
from app.qualification.scoring import score_assessment
from tests.fakellm import FAKE_MODEL, FakeProvider, failing, ids_for
from tests.fakeweb import RICH_ABOUT, RICH_CUSTOMERS, RICH_HOME, RICH_PRODUCT


def _rich_site(web):
    web.site("ledgerline.io", RICH_HOME, pages={
        "/about": RICH_ABOUT, "/product": RICH_PRODUCT, "/customers": RICH_CUSTOMERS,
        "/careers": "<html><body><main><p>We are hiring a Security Engineer to own our SOC 2 programme.</p></main></body></html>",
        "/security": "<html><body><main><p>SOC 2 Type II report available on request.</p></main></body></html>",
    })


@pytest.fixture()
def company_id(client, web) -> str:
    _rich_site(web)
    res = client.post("/api/v1/discovery/submit", json={"websites": ["ledgerline.io"]})
    assert res.status_code == 200, res.text
    return res.json()["results"][0]["company_id"]


def use(provider):
    app.dependency_overrides[get_llm_provider_factory] = lambda: (lambda: provider)
    return provider


def dim(status: str, ids: list[str], reasoning: str = "Based on the cited evidence."):
    return {"status": status, "reasoning": reasoning, "observed_facts": [], "inferences": [], "evidence_ids": ids}


def answer(prompt: str, *, business="strong", stage="strong", enterprise="strong", compliance="strong",
           recommended="qualified", confidence="high", contradictions=(), override_ids=None):
    ids = {
        "business_model_fit": ids_for(prompt, "company_profile", "product"),
        "company_stage": ids_for(prompt, "funding", "company_profile", text="series") or ids_for(prompt, "funding"),
        "enterprise_orientation": ids_for(prompt, "customers", "enterprise"),
        "compliance_relevance": ids_for(prompt, "security", "compliance"),
    }
    ids.update(override_ids or {})
    statuses = {"business_model_fit": business, "company_stage": stage, "enterprise_orientation": enterprise,
                "compliance_relevance": compliance}
    return {
        "dimensions": {d: dim(s, [] if s == "unknown" else ids[d]) for d, s in statuses.items()},
        "recommended_status": recommended,
        "confidence": confidence,
        "summary": "Test summary.",
        "supporting_reasons": ["reason"],
        "missing_information": ["Employee count"],
        "contradictions": list(contradictions),
        "recommended_action": "Review and decide.",
        "ignored_instructions": [],
    }


def qualify(client, company_id, path="qualify"):
    res = client.post(f"/api/v1/companies/{company_id}/{path}")
    return res


def latest(client, company_id):
    return client.get(f"/api/v1/companies/{company_id}/assessment").json()


# ------------------------------------------------------------------ 1–7 outcomes and evidence validation


def test_qualified(client, company_id):
    provider = use(FakeProvider(lambda p: answer(p)))
    res = qualify(client, company_id)
    assert res.status_code == 202, res.text
    run = client.get(f"/api/v1/companies/{company_id}/qualification").json()
    assert run["status"] == "completed" and run["result_id"]
    a = latest(client, company_id)
    assert a["qualification_status"] == "qualified" and a["icp_score"] == 100
    assert a["model_name"] == FAKE_MODEL and a["prompt_version"] and a["rubric_version"] == "icp-score-v1"
    assert a["evidence"] and all(e["company_id"] == company_id for e in a["evidence"])
    assert all(a["dimensions"][d]["evidence_ids"] for d in a["dimensions"])
    # Website text reached the model only inside the untrusted-data markers.
    assert provider.calls[0].count("<<<EVIDENCE>>>") == 2
    assert client.get(f"/api/v1/companies/{company_id}").json()["workflow_status"] == "assessed"


def test_not_qualified(client, company_id):
    use(FakeProvider(lambda p: answer(p, business="not_fit", recommended="not_qualified")))
    qualify(client, company_id)
    a = latest(client, company_id)
    assert a["qualification_status"] == "not_qualified"
    assert any(r.startswith("R2") for r in a["scoring_details"]["rules_applied"])


def test_insufficient_evidence(client, company_id):
    use(FakeProvider(lambda p: answer(p, business="unknown", stage="unknown", enterprise="unknown",
                                      compliance="unknown", recommended="insufficient_evidence", confidence="low")))
    qualify(client, company_id)
    a = latest(client, company_id)
    assert a["qualification_status"] == "insufficient_evidence" and a["icp_score"] is None
    assert a["confidence"] == "low"


def test_unknown_funding_is_not_a_negative(client, company_id):
    use(FakeProvider(lambda p: answer(p, stage="unknown")))
    qualify(client, company_id)
    a = latest(client, company_id)
    assert a["dimensions"]["company_stage"]["status"] == "unknown"
    assert a["qualification_status"] == "qualified" and a["icp_score"] == 100  # excluded, not scored as zero
    assert a["scoring_details"]["evidence_coverage"] == 0.85


def test_contradictory_evidence_needs_review(client, company_id):
    use(FakeProvider(lambda p: answer(p, contradictions=["Homepage says 1,200 customers; another page says 300."])))
    qualify(client, company_id)
    a = latest(client, company_id)
    assert a["qualification_status"] == "needs_review" and a["contradictions"]
    assert any(r.startswith("R4") for r in a["scoring_details"]["rules_applied"])


def test_invalid_evidence_ids_are_rejected(client, company_id):
    fake = str(uuid.uuid4())
    use(FakeProvider(lambda p: answer(p, override_ids={"business_model_fit": ["not-an-id", fake]})))
    qualify(client, company_id)
    a = latest(client, company_id)
    reasons = {i["reason"] for i in a["validation_issues"]}
    assert "not a valid evidence ID" in reasons and "does not exist" in reasons
    # The claim had no valid support, so it is not counted; business fit unknown → insufficient evidence.
    assert a["dimensions"]["business_model_fit"]["status"] == "unknown"
    assert a["dimensions"]["business_model_fit"]["model_status"] == "strong"
    assert a["qualification_status"] == "insufficient_evidence"
    assert fake not in [e["id"] for e in a["evidence"]]


def test_evidence_from_another_company_is_rejected(client, db, company_id):
    other = Company(name="Other", website_url="https://other.io", domain="other.io")
    db.add(other)
    db.flush()
    foreign = Evidence(company_id=other.id, source_url="https://other.io/security", excerpt="SOC 2 certified.",
                       category="compliance", kind="observed_fact")
    db.add(foreign)
    db.commit()
    use(FakeProvider(lambda p: answer(p, override_ids={"compliance_relevance": [str(foreign.id)]})))
    qualify(client, company_id)
    a = latest(client, company_id)
    assert {"dimension": "compliance_relevance", "evidence_id": str(foreign.id),
            "reason": "belongs to another company"} in a["validation_issues"]
    assert str(foreign.id) not in [e["id"] for e in a["evidence"]]
    assert a["dimensions"]["compliance_relevance"]["status"] == "unknown"
    assert a["confidence"] != "high"  # lowered because a reference was rejected


# ------------------------------------------------------------------ 8–10 failures


def test_gemini_failure_saves_nothing(client, db, company_id):
    use(FakeProvider(failing(LLMUnavailableError("HTTP 503"))))
    assert qualify(client, company_id).status_code == 202
    run = client.get(f"/api/v1/companies/{company_id}/qualification").json()
    assert run["status"] == "failed" and "unavailable" in run["error_details"] and run["result_id"] is None
    assert latest(client, company_id) is None


def test_gemini_provider_retries_then_reports_rate_limit():
    from google.genai import errors

    calls = []

    class Models:
        def generate_content(self, **_kw):
            calls.append(1)
            raise errors.APIError(429, {"error": {"message": "quota", "status": "RESOURCE_EXHAUSTED"}})

    provider = GeminiProvider("test-key-not-real", "gemini-test", timeout_s=5, max_attempts=3, sleep=lambda _s: None)
    provider._client = type("C", (), {"models": Models()})()
    with pytest.raises(LLMRateLimitError):
        provider.generate_json(system="s", prompt="p", schema=ModelAssessment)
    assert len(calls) == 5  # limited retries


def test_gemini_provider_uses_the_backup_model_when_over_the_limit():
    from google.genai import errors

    asked, slept = [], []

    class Models:
        def generate_content(self, *, model, **_kw):
            asked.append(model)
            if model == "main":
                raise errors.APIError(429, {"error": {"message": "quota", "status": "RESOURCE_EXHAUSTED"}})
            return type("R", (), {"text": "{}", "candidates": [], "usage_metadata": None})()

    provider = GeminiProvider("test-key-not-real", "main", timeout_s=5, max_attempts=3, sleep=slept.append,
                              fallback_model="backup")
    provider._client = type("C", (), {"models": Models()})()
    res = provider.generate_json(system="s", prompt="p", schema=ModelAssessment)
    assert (asked, slept, res.model) == (["main", "backup"], [], "backup")



@pytest.mark.parametrize("codes, tried, waits", [
    ([429, 429, 429, 429], ["main", "backup", "main", "backup", "main"], 2),  # both over the limit: wait, then again
    ([503], ["main", "backup"], 0),  # busy: the other one answers at once
    ([503, 503], ["main", "backup", "main"], 1)])
def test_the_two_models_take_turns(codes, tried, waits):
    from google.genai import errors
    asked, slept, left = [], [], list(codes)

    class Models:
        def generate_content(self, *, model, contents, config):
            asked.append(model)
            if left:
                code = left.pop(0)
                raise (errors.ClientError if code < 500 else errors.ServerError)(code, {"error": {"message": "x"}})
            return type("R", (), {"text": "{}", "candidates": [], "usage_metadata": None})()

    provider = GeminiProvider("test-key-not-real", "main", timeout_s=5, max_attempts=3, sleep=slept.append,
                              fallback_model="backup")
    provider._client = type("C", (), {"models": Models()})()
    assert provider.generate_json(system="s", prompt="p", schema=ModelAssessment).model == tried[-1]
    assert (asked, len(slept)) == (tried, waits)


def test_malformed_response(client, company_id):
    provider = use(FakeProvider(lambda p: "this is not json", lambda p: '{"dimensions": {}}'))
    qualify(client, company_id)
    run = client.get(f"/api/v1/companies/{company_id}/qualification").json()
    assert run["status"] == "failed" and "malformed" in run["error_details"]
    assert len(provider.calls) == 2 and latest(client, company_id) is None


def test_malformed_then_valid_is_recorded(client, company_id):
    use(FakeProvider(lambda p: "{broken", lambda p: answer(p)))
    qualify(client, company_id)
    a = latest(client, company_id)
    assert a["qualification_status"] == "qualified"
    assert len(a["llm_metadata"]["malformed_responses"]) == 1


def test_missing_api_key(client, db, company_id):
    no_key = get_settings().model_copy(update={"gemini_api_key": None})
    with pytest.raises(AINotConfiguredError):
        build_provider(no_key)
    app.dependency_overrides[get_llm_provider_factory] = lambda: (lambda: build_provider(no_key))
    res = qualify(client, company_id)
    assert res.status_code == 503 and res.json()["error"]["code"] == "ai_not_configured"
    assert "GEMINI_API_KEY" in res.json()["error"]["message"]
    assert db.scalar(select(WorkflowExecution).where(WorkflowExecution.workflow_name == "icp_qualification")) is None


# ------------------------------------------------------------------ 11 scoring


def test_scoring_is_deterministic_and_transparent():
    kw = dict(model_recommendation="qualified", model_confidence="high", has_contradictions=False,
              rejected_references=0)
    dims = {"business_model_fit": "strong", "company_stage": "weak", "enterprise_orientation": "moderate",
            "compliance_relevance": "strong"}
    a = score_assessment(dims, **kw)
    b = score_assessment(dict(reversed(list(dims.items()))), **kw)
    assert (a.score, a.status, a.confidence) == (b.score, b.status, b.confidence)
    # 0.35·100 + 0.15·30 + 0.25·65 + 0.25·100 = 80.75
    assert a.score == 81 and a.details["raw_score"] == 80.75 and a.status == "qualified"
    # Unknown is excluded, not zero: removing the weak stage dimension raises the score.
    c = score_assessment({**dims, "company_stage": "unknown"}, **kw)
    assert c.score == 90 and c.coverage == 0.85  # 76.25 / 0.85
    # Weights are configuration.
    heavy = get_settings().model_copy(update={"icp_weight_company_stage": 2.0})
    assert score_assessment(dims, **kw, settings=heavy).score < a.score
    # Score and confidence are separate: same score, lower confidence when the model is unsure.
    low = score_assessment(dims, **{**kw, "model_confidence": "low"})
    assert low.score == a.score and low.confidence == "low"


# ------------------------------------------------------------------ 12–13 history and human review


def test_history_is_preserved(client, db, company_id):
    use(FakeProvider(lambda p: answer(p)))
    qualify(client, company_id)
    first = latest(client, company_id)
    again = qualify(client, company_id)
    assert again.status_code == 409 and again.json()["error"]["code"] == "already_assessed"
    use(FakeProvider(lambda p: answer(p, business="not_fit", recommended="not_qualified")))
    assert qualify(client, company_id, "reassess").status_code == 202
    history = client.get(f"/api/v1/companies/{company_id}/assessments").json()
    assert [h["qualification_status"] for h in history] == ["not_qualified", "qualified"]
    old = client.get(f"/api/v1/companies/{company_id}/assessments/{first['id']}").json()
    assert old["qualification_status"] == "qualified" and old["icp_score"] == first["icp_score"]


def test_concurrent_run_and_research_required(client, db, runner, company_id):
    use(FakeProvider(lambda p: answer(p)))
    runner.paused = True
    assert qualify(client, company_id).status_code == 202
    second = qualify(client, company_id, "reassess")
    assert second.status_code == 409 and second.json()["error"]["code"] == "run_in_progress"
    runner.drain()
    assert latest(client, company_id)["qualification_status"] == "qualified"
    bare = client.post("/api/v1/companies", json={"website_url": "never-researched.io"}).json()["id"]
    res = qualify(client, bare)
    assert res.status_code == 409 and res.json()["error"]["code"] == "research_required"


def test_human_override_is_recorded_without_changing_ai_assessment(client, company_id):
    use(FakeProvider(lambda p: answer(p)))
    qualify(client, company_id)
    a = latest(client, company_id)
    url = f"/api/v1/companies/{company_id}/decisions"
    no_reason = client.post(url, json={"decision_type": "qualification_override", "reviewer": "Growth Lead",
                                       "assessment_id": a["id"], "qualification_status": "not_qualified"})
    assert no_reason.status_code == 422
    res = client.post(url, json={"decision_type": "qualification_override", "reviewer": "Growth Lead",
                                 "assessment_id": a["id"], "qualification_status": "not_qualified",
                                 "comments": "Already a customer of a competitor."})
    assert res.status_code == 201, res.text
    review = client.post(url, json={"decision_type": "mark_for_review", "reviewer": "Growth Lead",
                                    "assessment_id": a["id"]})
    assert review.status_code == 201 and review.json()["new_status"] == "needs_review"
    after = latest(client, company_id)
    assert after["qualification_status"] == "qualified" and after["icp_score"] == a["icp_score"]
    assert [r["decision_type"] for r in after["reviews"]] == ["qualification_override", "mark_for_review"]
    assert after["reviews"][0]["qualification_status"] == "not_qualified"
    wrong = client.post(url, json={"decision_type": "accept_recommendation", "reviewer": "x",
                                   "assessment_id": str(uuid.uuid4())})
    assert wrong.status_code == 422


@pytest.fixture(autouse=True)
def _clear_provider_override():
    yield
    app.dependency_overrides.pop(get_llm_provider_factory, None)


def test_qualification_overview_lists_assessment_and_review(client, company_id):
    use(FakeProvider(lambda p: answer(p)))
    qualify(client, company_id)
    a = latest(client, company_id)
    client.post(f"/api/v1/companies/{company_id}/decisions", json={
        "decision_type": "accept_recommendation", "reviewer": "Growth Lead", "assessment_id": a["id"]})
    rows = {r["company_id"]: r for r in client.get("/api/v1/qualification/overview").json()}
    row = rows[company_id]
    assert row["research_completed"] and row["latest_run_status"] == "completed"
    assert row["assessment"]["qualification_status"] == "qualified"
    assert row["reviewer_decision"] == "accept_recommendation" and row["reviewer_status"] == "qualified"
