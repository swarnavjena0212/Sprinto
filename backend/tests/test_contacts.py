"""Decision-maker discovery and contact intelligence (Part 7).

Company websites are FakeWeb fixtures, Hunter.io is an httpx MockTransport (the real client code runs against
scripted responses), and Gemini is FakeProvider. No test touches a live service. All people and companies
below are fictional.
"""

from __future__ import annotations

import json
import re
import uuid
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from sqlalchemy import func, select

from app.api.v1.signals import get_fetcher_pool_factory
from app.contacts.hunter import HunterClient, get_hunter_client_factory
from app.discovery.fetcher import WebsiteFetcher
from app.main import app
from app.models import Company, Contact, ContactObservation, EnrichmentRequest, Evidence, IcpAssessment
from app.qualification.llm import AINotConfiguredError, LLMUnavailableError, get_llm_provider_factory
from app.signals.sources import FetcherPool
from tests.fakellm import FAKE_MODEL, FakeProvider, failing

NOW = datetime.now(UTC)
DOMAIN = "ledgerline.io"


def iso(days_ago: int) -> str:
    return (NOW - timedelta(days=days_ago)).strftime("%Y-%m-%dT%H:%M:%SZ")


HOME = """<html><head><title>Ledgerline</title></head><body><nav><a href="/about">About</a>
<a href="/team">Our team</a><a href="/newsroom">Newsroom</a></nav><main><h1>Payables automation</h1></main></body></html>"""


def person(name: str, title: str, linkedin: str | None = None) -> str:
    link = f'<a href="{linkedin}">LinkedIn</a>' if linkedin else ""
    return f'<div class="card"><h3>{name}</h3><p>{title}</p>{link}</div>'


def team(*cards: str) -> str:
    return f"<html><head><title>Our team | Ledgerline</title></head><body><main><h1>Leadership</h1>{''.join(cards)}" \
           "</main></body></html>"


def article(title: str, body: str, days_ago: int | None, path: str) -> str:
    when = f'<time datetime="{iso(days_ago)}">date</time>' if days_ago is not None else ""
    return f'<article><h2><a href="{path}">{title}</a></h2>{when}<p>{body}</p></article>'


def newsroom(*articles: str) -> str:
    return f"<html><head><title>Newsroom</title></head><body><main>{''.join(articles)}</main></body></html>"


def build_web(web, cards=(), articles=()):
    web.site(DOMAIN, HOME, pages={
        "/about": "<html><head><title>About</title></head><body><p>We build payables software.</p></body></html>",
        "/team": team(*cards), "/newsroom": newsroom(*articles)})


# ------------------------------------------------------------------ Hunter.io mock


class FakeHunter:
    """Scripted Hunter.io API. `routes[operation]` is a list of (status, body) used in order (last repeats)."""

    def __init__(self, **routes):
        self.routes = routes
        self.calls: list[tuple[str, dict, dict]] = []

    def handler(self, request: httpx.Request) -> httpx.Response:
        op = request.url.path.rsplit("/", 1)[-1].replace("-", "_")
        params = dict(request.url.params)
        self.calls.append((op, params, dict(request.headers)))
        seq = self.routes.get(op) or [(404, {"errors": [{"id": "not_found"}]})]
        n = sum(1 for c in self.calls if c[0] == op)
        status, body = seq[min(n, len(seq)) - 1]
        return httpx.Response(status, json=body)

    def factory(self):
        return lambda: HunterClient("test-key-not-real", transport=httpx.MockTransport(self.handler),
                                    sleep=lambda _s: None)

    def ops(self) -> list[str]:
        return [c[0] for c in self.calls]


def hunter_person(first, last, position, email, *, provenance="found", verification=None, still=True, seen_days=30):
    return {"value": email, "type": "personal", "provenance": provenance, "confidence": 91, "first_name": first,
            "last_name": last, "position": position, "department": "it", "seniority": "executive",
            "linkedin": None, "twitter": "should_not_be_kept", "phone_number": "+1 555 0100",
            "verification": verification or {"date": "2025-01-10", "status": "valid"},
            "sources": [{"domain": "example.org", "uri": "https://example.org/speakers", "extracted_on": "2024-01-01",
                         "last_seen_on": iso(seen_days)[:10], "still_on_page": still}]}


def domain_search(*people):
    return [(200, {"data": {"organization": "Ledgerline", "accept_all": False, "emails": list(people)},
                   "meta": {"results": len(people)}})]


def verifier(status: str, score: int = 90):
    return [(200, {"data": {"status": status, "score": score, "email": "x", "accept_all": status == "accept_all",
                            "block": False, "smtp_check": status == "valid", "regexp": True}})]


# ------------------------------------------------------------------ fixtures


@pytest.fixture()
def company_id(db) -> str:
    return make_company(db, "Ledgerline", DOMAIN, "400 employees (stated)")


def make_company(db, name, domain, size=None, status="qualified") -> str:
    c = Company(name=name, website_url=f"https://{domain}", domain=domain, company_size=size)
    db.add(c)
    db.flush()
    db.add(IcpAssessment(company_id=c.id, qualification_status=status, icp_score=82, explanation="Fits.",
                         assessed_by="ai_agent", confidence="high"))
    db.commit()
    return str(c.id)


@pytest.fixture(autouse=True)
def _wire(web):
    pool = lambda: FetcherPool(lambda host, types: WebsiteFetcher(  # noqa: E731
        host, client=web.client(), resolver=web.resolve, sleep=lambda _s: None, content_types=types))
    app.dependency_overrides[get_fetcher_pool_factory] = lambda: pool

    def no_ai():
        raise AINotConfiguredError("Gemini is not configured.")
    # Defaults: no Gemini, no Hunter.io — independent of whatever keys backend/.env holds.
    app.dependency_overrides[get_llm_provider_factory] = lambda: no_ai
    app.dependency_overrides[get_hunter_client_factory] = lambda: (lambda: None)
    yield
    for dep in (get_fetcher_pool_factory, get_llm_provider_factory, get_hunter_client_factory):
        app.dependency_overrides.pop(dep, None)


def use_ai(provider):
    app.dependency_overrides[get_llm_provider_factory] = lambda: (lambda: provider)
    return provider


def use_hunter(fake: FakeHunter) -> FakeHunter:
    app.dependency_overrides[get_hunter_client_factory] = lambda: fake.factory()
    return fake


def discover(client, cid):
    res = client.post(f"/api/v1/companies/{cid}/contacts/discover")
    assert res.status_code == 202, res.text
    return client.get(f"/api/v1/companies/{cid}/contacts/discovery").json()


def contacts(client, cid):
    return {c["full_name"]: c for c in client.get(f"/api/v1/companies/{cid}/contacts").json()}


def recommended(client, cid):
    return client.get(f"/api/v1/companies/{cid}/contacts/recommended").json()


def candidates_in(prompt: str) -> list[dict]:
    m = re.search(r"<<<CANDIDATES>>>\n(.*?)\n<<<CANDIDATES>>>", prompt, re.S)
    return json.loads(m.group(1)) if m else []


def interpret(overrides=None):
    """Fake Gemini: a modest judgement per candidate citing its own evidence; `overrides(candidate)` customises."""
    def responder(prompt):
        out = []
        for c in candidates_in(prompt):
            j = {"candidate_id": c["candidate_id"], "responsibilities": [], "responsibility_alignment": "moderate",
                 "reasoning": "Title suggests involvement.", "uncertainties": [],
                 "evidence_ids": [e["evidence_id"] for e in c["evidence"]][:1]}
            j.update((overrides(c) if overrides else None) or {})
            out.append(j)
        return {"candidates": out, "suggested_contact_id": out[0]["candidate_id"] if out else None,
                "suggestion_reason": "First listed.", "missing_information": [], "ignored_instructions": []}
    return responder


# ------------------------------------------------------------------ 1–3 who is relevant at this company


def test_company_with_dedicated_ciso(client, web, company_id):
    build_web(web, cards=[person("Jane Doe", "Chief Information Security Officer",
                                 "https://www.linkedin.com/in/jane-doe-example"),
                          person("John Smith", "Chief Technology Officer"),
                          person("Lucy Gray", "Head of Marketing")])
    run = discover(client, company_id)
    assert run["status"] == "completed", run
    people = contacts(client, company_id)
    assert "Lucy Gray" not in people  # not a relevant role: counted, not stored
    assert run["details"]["people_not_in_relevant_roles"] == 1
    jane, john = people["Jane Doe"], people["John Smith"]
    assert jane["recommendation"] == "recommended" and jane["rank"] == 1
    assert jane["role_relevance"] == "high" and jane["responsibility_basis"] == "title"
    assert jane["profile_url"] == "https://www.linkedin.com/in/jane-doe-example"
    assert jane["source_url"] == f"https://{DOMAIN}/team" and jane["evidence_ids"]
    # With a dedicated security leader, the CTO is a weaker stakeholder here.
    assert john["recommendation"] == "alternative" and john["responsibility_alignment"] == "weak"
    assert "not a confirmed budget owner" in jane["selection_reason"]
    assert "economic buyer" not in jane["selection_reason"].lower()
    # Without Gemini, the deterministic result stands and says so.
    assert jane["interpretation_status"] == "not_configured" and jane["model_name"] is None
    sources = {s["source_name"]: s["status"] for s in run["sources"]}
    assert sources["linkedin"] == "not_accessible" and sources["hunter_domain_search"] == "not_accessible"
    detail = client.get(f"/api/v1/companies/{company_id}/contacts/{jane['id']}").json()
    assert detail["evidence"][0]["category"] == "people" and "Jane Doe" in detail["evidence"][0]["excerpt"]
    assert detail["observations"][0]["job_title"] == "Chief Information Security Officer"


def test_company_with_head_of_compliance(client, web, company_id):
    build_web(web, cards=[person("Priya Patel", "Head of Compliance"), person("Tom Lee", "VP of Engineering")])
    discover(client, company_id)
    rec = recommended(client, company_id)
    assert rec["recommended_contact"]["full_name"] == "Priya Patel"
    assert rec["recommended_contact"]["department"] == "Compliance"
    assert rec["recommended_by"] == "ranking"
    assert [c["full_name"] for c in rec["other_candidates"]] == ["Tom Lee"]


def test_small_saas_cto_is_likely_stakeholder(client, web, db):
    cid = make_company(db, "Ledgerline", DOMAIN, "40 employees (stated)")
    build_web(web, cards=[person("Anna Berg", "CEO & Co-founder"), person("Mark Chen", "CTO & Co-founder"),
                          person("Lucy Gray", "Head of Marketing")])
    run = discover(client, cid)
    assert run["details"]["company_context"]["size_band"] == "small"
    assert run["details"]["company_context"]["has_security_function"] is False
    assert any(d["department"] == "Engineering leadership" for d in run["details"]["departments"])
    people = contacts(client, cid)
    mark = people["Mark Chen"]
    assert mark["recommendation"] == "recommended"
    assert mark["responsibility_basis"] == "context" and mark["responsibility_alignment"] == "moderate"
    assert "inference from company context" in mark["selection_reason"]
    assert people["Anna Berg"]["recommendation"] == "not_relevant"


# ------------------------------------------------------------------ 4–7 several people, nobody, conflicts, staleness


def test_multiple_candidates_ranked_with_explanation(client, web, company_id):
    build_web(web, cards=[person("Jane Doe", "Chief Information Security Officer"),
                          person("Raj Iyer", "Compliance Manager"), person("Ola Nwosu", "Security Engineer"),
                          person("John Smith", "CTO")],
              articles=[article("SOC 2 update", "Jane Doe, Chief Information Security Officer at Ledgerline, leads our "
                                "SOC 2 programme and owns vendor risk.", 20, "/newsroom/soc2")])
    def jane_owns_it(c):
        if c["name"] == "Jane Doe":
            own = [e["evidence_id"] for e in c["evidence"] if "SOC 2" in e["excerpt"]]
            return {"responsibility_alignment": "strong", "evidence_ids": own,
                    "responsibilities": [{"statement": "Leads the SOC 2 programme.", "evidence_ids": own}]}
    fake = use_ai(FakeProvider(interpret(jane_owns_it)))
    run = discover(client, company_id)
    assert run["status"] == "completed", run["error_details"]
    assert len(fake.calls) == 1  # several plausible people → context needed → one Gemini call
    people = contacts(client, company_id)
    order = sorted(people.values(), key=lambda c: c["rank"])
    assert [c["full_name"] for c in order][:2] == ["Jane Doe", "Raj Iyer"]
    jane = people["Jane Doe"]
    # A sourced sentence says she leads the SOC 2 programme: stated responsibility, strong alignment.
    assert jane["responsibility_alignment"] == "strong" and jane["responsibility_basis"] == "stated"
    assert any("leads our SOC 2" in r["statement"] for r in jane["responsibilities"])
    assert jane["contact_confidence"] == "high" and jane["model_name"] == FAKE_MODEL
    assert "Preferred over Raj Iyer" in jane["selection_reason"]
    assert people["Ola Nwosu"]["recommendation"] == "alternative"
    assert run["details"]["interpretation"]["status"] == "completed"
    assert run["details"]["interpretation"]["suggested_contact_id"] in {c["id"] for c in people.values()}
    # Deterministic: identical inputs give identical scores.
    again = discover(client, company_id)
    assert again["status"] == "completed"
    assert contacts(client, company_id)["Jane Doe"]["overall_score"] == jane["overall_score"]


def test_no_publicly_identifiable_decision_maker(client, web, company_id):
    build_web(web, cards=[person("Lucy Gray", "Head of Marketing"), person("Sam Fox", "Sales Director")])
    fake = use_ai(FakeProvider(interpret()))
    run = discover(client, company_id)
    assert run["status"] == "completed" and fake.calls == []  # nothing to interpret, no model call
    rec = recommended(client, company_id)
    assert rec["recommended_contact"] is None and rec["other_candidates"] == []
    assert rec["contact_discovery_status"] == "no_contacts_found"
    assert rec["missing_information"] and "not mean" in run["details"]["summary"]
    assert client.get(f"/api/v1/companies/{company_id}/contacts").json() == []


def test_conflicting_job_titles(client, web, company_id):
    build_web(web, cards=[person("Mark Chen", "CTO")],
              articles=[article("New VP", "Mark Chen, VP of Engineering at Ledgerline, joins the board.", 30,
                                "/newsroom/vp")])
    run = discover(client, company_id)
    mark = contacts(client, company_id)["Mark Chen"]
    assert mark["job_title"] == "CTO"  # the company's own team page is the more reliable source
    assert mark["conflicts"] and "VP of Engineering" in mark["conflicts"][0]
    assert mark["contact_confidence"] != "high"
    assert run["details"]["interpretation"]["status"] == "not_configured"  # conflict → AI would have been asked
    detail = client.get(f"/api/v1/companies/{company_id}/contacts/{mark['id']}").json()
    assert {o["job_title"] for o in detail["observations"]} == {"CTO", "VP of Engineering"}


def test_outdated_profile_is_not_recommended(client, web, company_id):
    build_web(web, cards=[person("John Smith", "CTO")],
              articles=[article("Security update", "Sam Roe, Head of Security at Ledgerline, said audits are done.",
                                3 * 365, "/newsroom/old")])
    discover(client, company_id)
    people = contacts(client, company_id)
    sam = people["Sam Roe"]
    assert sam["is_outdated"] is True and sam["recommendation"] == "alternative"
    assert sam["contact_confidence"] == "low"
    assert any("may have changed role" in u for u in sam["uncertainties"])
    assert people["John Smith"]["recommendation"] == "recommended"


# ------------------------------------------------------------------ 8–13 email discovery and verification


def test_contact_without_email_address(client, web, company_id):
    build_web(web, cards=[person("Jane Doe", "Chief Information Security Officer")])
    fake = use_hunter(FakeHunter(
        domain_search=domain_search(),
        email_finder=[(200, {"data": {"email": None, "score": None, "sources": []}})]))
    run = discover(client, company_id)
    jane = contacts(client, company_id)["Jane Doe"]
    assert jane["email"] is None and jane["email_verification_status"] == "unavailable"
    assert "no professional address" in jane["email_discovery_note"]
    assert "email_verifier" not in fake.ops()  # nothing to verify
    assert run["status"] == "completed"
    res = client.post(f"/api/v1/contacts/{jane['id']}/verify-email")
    assert res.status_code == 409 and res.json()["error"]["code"] == "no_email"


def test_pattern_inferred_email_is_never_stored(client, web, company_id):
    build_web(web, cards=[person("Jane Doe", "Chief Information Security Officer")])
    use_hunter(FakeHunter(domain_search=domain_search(), email_finder=[(200, {"data": {
        "email": "jane@ledgerline.io", "score": 60, "provenance": "inferred", "sources": []}})]))
    discover(client, company_id)
    jane = contacts(client, company_id)["Jane Doe"]
    assert jane["email"] is None and jane["email_verification_status"] == "unavailable"
    assert "Guessed addresses are not stored" in jane["email_discovery_note"]


def test_verified_email(client, web, company_id, db):
    build_web(web, cards=[person("Jane Doe", "Chief Information Security Officer")])
    fake = use_hunter(FakeHunter(domain_search=domain_search(hunter_person(
        "Jane", "Doe", "CISO", "jane.doe@ledgerline.io")), email_verifier=verifier("valid", 97)))
    run = discover(client, company_id)
    jane = contacts(client, company_id)["Jane Doe"]
    assert jane["email"] == "jane.doe@ledgerline.io" and jane["email_source"] == "hunter_domain_search"
    assert jane["email_provenance"] == "found"
    # Verified only because the verifier said "valid" — the indexed status alone is kept as a note.
    assert jane["email_verification_status"] == "verified" and jane["email_provider_status"] == "valid"
    assert jane["email_verification_provider"] == "hunter" and jane["email_verified_at"]
    assert "run verification for a current result" in jane["email_discovery_note"]
    assert fake.ops() == ["domain_search", "email_verifier"]
    assert all(c[2].get("x-api-key") == "test-key-not-real" and "api_key" not in c[1] for c in fake.calls)
    rows = db.scalars(select(EnrichmentRequest).order_by(EnrichmentRequest.requested_at)).all()
    assert [r.operation for r in rows] == ["domain_search", "email_verifier"]
    stored = json.dumps([r.result for r in rows])
    assert "test-key-not-real" not in stored and "555 0100" not in stored and "should_not_be_kept" not in stored
    # A second verification within the cache window does not call the provider again.
    res = client.post(f"/api/v1/contacts/{jane['id']}/verify-email")
    assert res.status_code == 200 and fake.ops().count("email_verifier") == 1
    res = client.post(f"/api/v1/contacts/{jane['id']}/verify-email", json={"force": True})
    assert res.status_code == 200 and fake.ops().count("email_verifier") == 2
    assert run["details"]["hunter_requests"][0]["operation"] == "domain_search"


def test_email_found_is_not_checked_until_verified(client, web, company_id):
    build_web(web, cards=[person("Raj Iyer", "Compliance Manager"), person("Jane Doe", "CISO")])
    use_hunter(FakeHunter(domain_search=domain_search(hunter_person("Raj", "Iyer", "Compliance Manager",
                                                                    "raj@ledgerline.io"))))
    discover(client, company_id)
    raj = contacts(client, company_id)["Raj Iyer"]  # an alternative: found, but only the recommended one is verified
    assert raj["email"] == "raj@ledgerline.io" and raj["email_verification_status"] == "not_checked"


def test_invalid_email(client, web, company_id):
    build_web(web, cards=[person("Jane Doe", "Chief Information Security Officer")])
    use_hunter(FakeHunter(domain_search=domain_search(hunter_person("Jane", "Doe", "CISO", "jane@ledgerline.io")),
                          email_verifier=verifier("invalid", 5)))
    discover(client, company_id)
    jane = contacts(client, company_id)["Jane Doe"]
    assert jane["email_verification_status"] == "invalid" and jane["email_provider_status"] == "invalid"


def test_accept_all_email(client, web, company_id):
    build_web(web, cards=[person("Jane Doe", "Chief Information Security Officer")])
    use_hunter(FakeHunter(domain_search=domain_search(hunter_person("Jane", "Doe", "CISO", "jane@ledgerline.io")),
                          email_verifier=verifier("accept_all", 70)))
    discover(client, company_id)
    jane = contacts(client, company_id)["Jane Doe"]
    assert jane["email_verification_status"] == "accept_all" and jane["email_verification_score"] == 70


def test_hunter_api_failure(client, web, company_id):
    build_web(web, cards=[person("Jane Doe", "Chief Information Security Officer")])
    fake = use_hunter(FakeHunter(domain_search=[(500, {"errors": [{"id": "server_error"}]})],
                                 email_finder=[(403, {}), (200, {"data": {"email": "jane@ledgerline.io",
                                                                          "provenance": "found", "score": 95}})],
                                 email_verifier=[(503, {})]))
    run = discover(client, company_id)
    # Website discovery is unaffected; the failure is recorded, not hidden.
    assert run["status"] == "partially_completed"
    assert "Hunter.io" in run["error_details"]
    sources = {s["source_name"]: s for s in run["sources"]}
    assert sources["hunter_domain_search"]["status"] == "failed"
    assert fake.ops().count("domain_search") == 3  # 5xx retried up to the attempt limit
    jane = contacts(client, company_id)["Jane Doe"]
    assert jane["recommendation"] == "recommended"
    # Email finder: the 403 rate limit was retried and succeeded.
    assert jane["email"] == "jane@ledgerline.io"
    # Verifier kept failing: status unchanged, nothing invented.
    assert jane["email_verification_status"] == "not_checked"
    res = client.post(f"/api/v1/contacts/{jane['id']}/verify-email", json={"force": True})
    assert res.status_code == 502 and res.json()["error"]["code"] == "email_provider_error"


def test_hunter_quota_and_opt_out(client, web, company_id):
    build_web(web, cards=[person("Jane Doe", "Chief Information Security Officer")])
    use_hunter(FakeHunter(domain_search=domain_search(hunter_person("Jane", "Doe", "CISO", "jane@ledgerline.io")),
                          email_verifier=[(429, {})]))
    discover(client, company_id)
    jane = contacts(client, company_id)["Jane Doe"]
    assert jane["email_verification_status"] == "not_checked"
    use_hunter(FakeHunter(email_verifier=[(451, {"errors": [{"id": "claimed_email"}]})]))
    res = client.post(f"/api/v1/contacts/{jane['id']}/verify-email", json={"force": True})
    assert res.status_code == 200
    # The person asked the provider to stop processing their data: the address is removed here too.
    assert res.json()["email"] is None and res.json()["email_verification_status"] == "unavailable"


def test_missing_hunter_api_key(client, web, company_id):
    build_web(web, cards=[person("Jane Doe", "Chief Information Security Officer")])
    run = discover(client, company_id)  # Hunter factory returns None (no key)
    assert run["status"] == "completed"
    jane = contacts(client, company_id)["Jane Doe"]
    assert jane["recommendation"] == "recommended" and jane["email_verification_status"] == "not_checked"
    assert run["details"]["email"]["configured"] is False
    res = client.post(f"/api/v1/contacts/{jane['id']}/verify-email")
    assert res.status_code == 503 and res.json()["error"]["code"] == "email_verification_not_configured"
    res = client.post(f"/api/v1/contacts/{jane['id']}/find-email")
    assert res.status_code == 503


# ------------------------------------------------------------------ 14 evidence validation, Gemini failure


def test_invalid_evidence_references(client, web, db):
    cid = make_company(db, "Ledgerline", DOMAIN, "40 employees (stated)")
    other = make_company(db, "Otherco", "otherco.example")
    foreign = Evidence(company_id=uuid.UUID(other), source_url="https://otherco.example/team",
                       excerpt="Mark Chen leads security at Otherco.", category="people", kind="observed_fact")
    db.add(foreign)
    db.commit()
    fake_id = str(uuid.uuid4())
    build_web(web, cards=[person("Mark Chen", "CTO"), person("Anna Berg", "CEO")])

    def strong_claim(c):
        if c["name"] == "Mark Chen":
            return {"responsibility_alignment": "strong", "evidence_ids": [fake_id, str(foreign.id)],
                    "responsibilities": [{"statement": "Owns SOC 2.", "evidence_ids": [fake_id]}]}
    use_ai(FakeProvider(interpret(strong_claim)))
    run = discover(client, cid)
    mark = contacts(client, cid)["Mark Chen"]
    issues = run["details"]["validation_issues"]
    assert {i.get("evidence_id") for i in issues} >= {fake_id, str(foreign.id)}
    assert any("dropped" in i["reason"] for i in issues)
    # Unsupported "strong" is capped: stays at the evidence-based level.
    assert mark["responsibility_alignment"] == "moderate"
    assert mark["responsibilities"] == []
    assert str(foreign.id) not in mark["evidence_ids"]


def test_gemini_failure_keeps_deterministic_result_labelled(client, web, company_id):
    build_web(web, cards=[person("Jane Doe", "CISO"), person("John Smith", "CTO")])
    use_ai(FakeProvider(failing(LLMUnavailableError("down"))))
    run = discover(client, company_id)
    assert run["status"] == "partially_completed"
    assert run["details"]["interpretation"]["status"] == "failed"
    jane = contacts(client, company_id)["Jane Doe"]
    assert jane["interpretation_status"] == "failed" and jane["model_name"] is None
    assert jane["recommendation"] == "recommended"


# ------------------------------------------------------------------ 15 human review, history, gating


def test_human_selects_alternative_candidate(client, web, company_id, db):
    build_web(web, cards=[person("Jane Doe", "CISO"), person("Raj Iyer", "Compliance Manager")])
    discover(client, company_id)
    people = contacts(client, company_id)
    jane, raj = people["Jane Doe"], people["Raj Iyer"]
    url = f"/api/v1/companies/{company_id}/decisions"
    bad = client.post(url, json={"decision_type": "approve_contact", "contact_id": raj["id"], "reviewer": "growth.lead"})
    assert bad.status_code == 422  # approve is for the recommended person; choosing someone else is select
    res = client.post(url, json={"decision_type": "select_contact", "contact_id": raj["id"], "reviewer": "growth.lead",
                                 "comments": "Raj runs the SOC 2 audit day to day."})
    assert res.status_code == 201, res.text
    assert res.json()["contact_status"] == "selected"
    rec = recommended(client, company_id)
    assert rec["recommended_contact"]["full_name"] == "Raj Iyer" and rec["recommended_by"] == "reviewer"
    assert rec["ai_recommended_contact"]["full_name"] == "Jane Doe"  # the ranking's own pick is still shown
    assert db.get(Contact, uuid.UUID(jane["id"])).recommendation == "recommended"  # AI result unchanged
    client.post(url, json={"decision_type": "reject_contact", "contact_id": jane["id"], "reviewer": "growth.lead",
                           "comments": "Left the company per their site."})
    assert contacts(client, company_id)["Jane Doe"]["review_status"] == "rejected"
    no_comment = client.post(url, json={"decision_type": "mark_contacts_incomplete", "reviewer": "growth.lead"})
    assert no_comment.status_code == 422
    client.post(url, json={"decision_type": "mark_contacts_incomplete", "reviewer": "growth.lead",
                           "comments": "No owner for privacy found."})
    assert recommended(client, company_id)["contact_discovery_status"] == "marked_incomplete"
    trail = client.get(url).json()
    assert [d["decision_type"] for d in trail][-3:] == ["select_contact", "reject_contact", "mark_contacts_incomplete"]
    overview = client.get("/api/v1/contacts/overview").json()
    assert overview["companies"][0]["recommended_contact"] == "Raj Iyer"


def test_contact_history_is_preserved(client, web, company_id, db):
    build_web(web, cards=[person("Mark Chen", "VP of Engineering"), person("Jane Doe", "CISO")])
    discover(client, company_id)
    build_web(web, cards=[person("Mark Chen", "CTO")])  # promoted; Jane no longer listed
    discover(client, company_id)
    people = contacts(client, company_id)
    mark, jane = people["Mark Chen"], people["Jane Doe"]
    assert mark["job_title"] == "CTO"
    assert any("was 'VP of Engineering'" in u for u in mark["uncertainties"])
    titles = db.scalars(select(ContactObservation.job_title).where(
        ContactObservation.contact_id == uuid.UUID(mark["id"])).order_by(ContactObservation.observed_at)).all()
    assert titles == ["VP of Engineering", "CTO"]
    assert jane["still_listed"] is False and jane["recommendation"] is None  # kept, not deleted
    assert db.scalar(select(func.count()).select_from(Contact)) == 2  # no duplicate people


def test_discovery_requires_icp_qualified_company(client, web, db):
    cid = make_company(db, "Ledgerline", DOMAIN, status="not_qualified")
    res = client.post(f"/api/v1/companies/{cid}/contacts/discover")
    assert res.status_code == 409 and res.json()["error"]["code"] == "qualification_required"
    assert client.get(f"/api/v1/companies/{cid}/contacts/recommended").json()["contact_discovery_status"] == \
        "not_started"


def test_customer_testimonials_are_not_staff(client, web, company_id):
    """People quoted on the site who work elsewhere must never be attached to this company."""
    build_web(web, cards=[person("Jane Doe", "CISO"), person("Sam Sipe", "Head of Engineering, Scale"),
                          person("Lee Park", "Chief Information Security Officer at Otherco")])
    web.add(f"https://{DOMAIN}/", HOME.replace("</main>", person("Nik Roe", "CISO") + "</main>"))
    run = discover(client, company_id)
    assert set(contacts(client, company_id)) == {"Jane Doe"}
    site = next(s for s in run["sources"] if s["source_name"] == "company_website")
    assert "other organisations" in site["failure_reason"]
