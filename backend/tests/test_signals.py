"""Buying-signal intelligence (Part 6). All sources are FakeWeb fixtures; Gemini is FakeProvider."""

from __future__ import annotations

import json
import re
import uuid
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import func, select

from app.api.v1.signals import get_fetcher_pool_factory
from app.core.config import get_settings
from app.discovery.fetcher import WebsiteFetcher
from app.main import app
from app.models import BuyingSignal, Company, Evidence, IcpAssessment, SourceRetrieval
from app.qualification.llm import LLMUnavailableError, get_llm_provider_factory
from app.signals.scoring import freshness, score_signal, strength_band
from app.signals.sources import FetcherPool, GoogleNewsRssAdapter, TechCrunchAdapter
from tests.fakellm import FAKE_MODEL, FakeProvider, failing

NOW = datetime.now(UTC)


def iso(days_ago: int) -> str:
    return (NOW - timedelta(days=days_ago)).strftime("%Y-%m-%dT%H:%M:%SZ")


def rfc822(days_ago: int) -> str:
    return (NOW - timedelta(days=days_ago)).strftime("%a, %d %b %Y %H:%M:%S GMT")


HOME = """<html><head><title>Ledgerline | Payables automation</title></head><body>
<nav><a href="/newsroom">Newsroom</a><a href="/careers">Careers</a><a href="/security">Security</a></nav>
<main><h1>Accounts payable automation</h1><p>Ledgerline helps finance teams pay suppliers.</p></main></body></html>"""


def newsroom(*articles: str) -> str:
    return f"<html><head><title>Newsroom</title></head><body><main>{''.join(articles)}</main></body></html>"


def article(title: str, body: str, days_ago: int | None, path: str) -> str:
    when = f'<time datetime="{iso(days_ago)}">date</time>' if days_ago is not None else ""
    return f'<article><h2><a href="{path}">{title}</a></h2>{when}<p>{body}</p></article>'


CAREERS = """<html><head><title>Careers</title></head><body><main><h1>Join us</h1>
<p>See open roles on <a href="https://boards.greenhouse.io/ledgerline">our job board</a>.</p></main></body></html>"""
SECURITY = """<html><head><title>Security at Ledgerline</title></head><body><main>
<p>Our SOC 2 Type II report is available on request for customers.</p></main></body></html>"""

JOBS = {"jobs": [
    {"title": "Senior Security Engineer", "absolute_url": "https://boards.greenhouse.io/ledgerline/jobs/1",
     "first_published": iso(5), "content": "&lt;p&gt;Own our SOC 2 and ISO 27001 programmes.&lt;/p&gt;"},
    {"title": "Frontend Engineer", "absolute_url": "https://boards.greenhouse.io/ledgerline/jobs/2",
     "first_published": iso(3), "content": "&lt;p&gt;Build React interfaces for finance teams.&lt;/p&gt;"},
]}


def rss(*items: tuple[str, str, int]) -> str:
    body = "".join(f"<item><title>{t}</title><link>{link}</link><pubDate>{rfc822(d)}</pubDate>"
                   f"<description>{t}</description><source>Example News</source></item>" for t, link, d in items)
    return f'<?xml version="1.0"?><rss version="2.0"><channel><title>news</title>{body}</channel></rss>'


def build_web(web, *, news_articles=None, rss_items=(), tc_posts=(), news_robots="User-agent: *\nAllow: /\n",
              jobs=JOBS):
    web.site("ledgerline.io", HOME, pages={
        "/newsroom": newsroom(*(news_articles or [])), "/careers": CAREERS, "/security": SECURITY})
    web.add("https://boards-api.greenhouse.io/robots.txt", "User-agent: *\nAllow: /\n", content_type="text/plain")
    web.add("https://boards-api.greenhouse.io/v1/boards/ledgerline/jobs?content=true", json.dumps(jobs),
            content_type="application/json")
    web.add("https://news.google.com/robots.txt", news_robots, content_type="text/plain")
    web.add(GoogleNewsRssAdapter.feed_url("Ledgerline"), rss(*rss_items), content_type="application/rss+xml")
    web.add("https://techcrunch.com/robots.txt", "User-agent: *\nAllow: /\n", content_type="text/plain")
    web.add(TechCrunchAdapter.search_url("Ledgerline"), json.dumps([
        {"link": link, "title": {"rendered": t}, "excerpt": {"rendered": f"<p>{t}</p>"},
         "date_gmt": iso(d)[:-1]} for t, link, d in tc_posts]), content_type="application/json")


@pytest.fixture()
def company_id(db) -> str:
    c = Company(name="Ledgerline", website_url="https://ledgerline.io", domain="ledgerline.io")
    db.add(c)
    db.flush()
    db.add(IcpAssessment(company_id=c.id, qualification_status="qualified", icp_score=82, explanation="Fits.",
                         assessed_by="ai_agent", confidence="high"))
    db.commit()
    return str(c.id)


@pytest.fixture(autouse=True)
def _wire(web):
    pool = lambda: FetcherPool(lambda host, types: WebsiteFetcher(  # noqa: E731
        host, client=web.client(), resolver=web.resolve, sleep=lambda _s: None, content_types=types))
    app.dependency_overrides[get_fetcher_pool_factory] = lambda: pool
    yield
    app.dependency_overrides.pop(get_fetcher_pool_factory, None)
    app.dependency_overrides.pop(get_llm_provider_factory, None)


def candidates_in(prompt: str) -> list[dict]:
    m = re.search(r"<<<SOURCES>>>\n(.*?)\n<<<SOURCES>>>", prompt, re.S)
    return json.loads(m.group(1)) if m else []


def judge(overrides=None, default=None):
    """Fake Gemini: one judgement per candidate. `overrides(candidate) -> dict | None` customises one."""
    def responder(prompt):
        out = []
        for c in candidates_in(prompt):
            j = {"candidate_id": c["candidate_id"], "category": c["category_hint"],
                 "status": "confirmed_observation", "observation_type": "direct_observation",
                 "description": c["excerpt"][:200], "relevance_explanation": "Relevant.", "confidence": "high",
                 "evidence_ids": [c["evidence_id"]], "contradictions": []}
            j.update((default or {}))
            j.update((overrides(c) if overrides else None) or {})
            out.append(j)
        return {"signals": out, "overall_summary": "Summary.", "missing_information": [], "ignored_instructions": []}
    return responder


def use(provider):
    app.dependency_overrides[get_llm_provider_factory] = lambda: (lambda: provider)
    return provider


def analyze(client, cid, path="analyze"):
    return client.post(f"/api/v1/companies/{cid}/signals/{path}")


def signals(client, cid, **params):
    return client.get(f"/api/v1/companies/{cid}/signals", params=params).json()


def by_category(items, category):
    return [s for s in items if s["category"] == category]


# ------------------------------------------------------------------ 1–5 signal types


def test_security_job_posting(client, web, company_id):
    build_web(web)
    use(FakeProvider(judge()))
    res = analyze(client, company_id)
    assert res.status_code == 202, res.text
    items = signals(client, company_id)
    hiring = by_category(items, "security_compliance_hiring")
    assert len(hiring) == 1
    s = hiring[0]
    assert s["source_name"] == "greenhouse" and s["source_url"].endswith("/jobs/1")
    assert s["status"] == "confirmed_observation" and s["freshness"] == "fresh"
    assert s["published_date_source"] == "greenhouse first_published"
    assert s["score_components"]["components"]["relevance"] == 100  # names SOC 2 / ISO 27001
    assert s["strength"] == "strong" and s["model_name"] == FAKE_MODEL
    res = client.get(f"/api/v1/companies/{company_id}/signals/{s['id']}")
    assert res.status_code == 200, res.text
    detail = res.json()
    assert detail["evidence"][0]["source_url"] == s["source_url"]
    assert "Senior Security Engineer" in detail["evidence"][0]["excerpt"]


def test_irrelevant_job_posting_is_not_a_signal(client, web, company_id):
    build_web(web)
    use(FakeProvider(judge()))
    analyze(client, company_id)
    texts = " ".join(s["description"] for s in signals(client, company_id, include_rejected=True))
    assert "Frontend Engineer" not in texts


def test_enterprise_expansion_announcement(client, web, company_id):
    build_web(web, news_articles=[article("Ledgerline launches Enterprise plan",
                                          "Today we launched our Enterprise plan with SSO and audit logs.", 10,
                                          "/newsroom/enterprise")])
    use(FakeProvider(judge()))
    analyze(client, company_id)
    ent = by_category(signals(client, company_id), "enterprise_expansion")
    assert ent and ent[0]["source_url"] == "https://ledgerline.io/newsroom/enterprise"
    assert ent[0]["published_at"] is not None and ent[0]["freshness"] == "fresh"


def test_public_soc2_announcement_distinguishes_stage(client, web, company_id):
    build_web(web, news_articles=[article("Our SOC 2 journey",
                                          "We are pursuing SOC 2 Type II and our audit is underway.", 20,
                                          "/newsroom/soc2")])
    use(FakeProvider(judge()))
    analyze(client, company_id)
    comp = {s["source_url"]: s for s in by_category(signals(client, company_id), "compliance_initiative")}
    assert comp["https://ledgerline.io/newsroom/soc2"]["compliance_stage"] == "in_progress"
    assert comp["https://ledgerline.io/security"]["compliance_stage"] == "achieved"
    # Being pursued now is a stronger signal than a certification already held.
    assert (comp["https://ledgerline.io/newsroom/soc2"]["score_components"]["components"]["relevance"]
            > comp["https://ledgerline.io/security"]["score_components"]["components"]["relevance"])


def test_general_funding_announcement_is_context_only(client, web, company_id):
    build_web(web, rss_items=[("Ledgerline raises $30M Series B to expand", "https://news.example.com/a", 15)])
    use(FakeProvider(judge()))
    analyze(client, company_id)
    funding = by_category(signals(client, company_id), "funding_growth")
    assert funding and funding[0]["source_name"] == "google_news_rss"
    assert funding[0]["score_components"]["components"]["relevance"] == 30
    assert funding[0]["strength"] != "strong"


# ------------------------------------------------------------------ 6–9 dedupe, dates, sources


def test_duplicate_source_content_creates_one_signal(client, web, company_id):
    title = "Ledgerline raises $30M Series B"
    build_web(web, rss_items=[(title, "https://news.example.com/b", 4)],
              tc_posts=[(title, "https://techcrunch.com/2026/ledgerline-series-b", 4)])
    use(FakeProvider(judge()))
    analyze(client, company_id)
    funding = by_category(signals(client, company_id), "funding_growth")
    assert len(funding) == 1
    run = client.get(f"/api/v1/companies/{company_id}/signals/analysis").json()
    assert run["details"]["duplicate_items_dropped"] >= 1


def test_old_signal_is_stale_but_kept(client, web, company_id):
    build_web(web, news_articles=[article("Enterprise launch", "We launched an Enterprise plan for large teams.",
                                          800, "/newsroom/old")])
    use(FakeProvider(judge()))
    analyze(client, company_id)
    old = [s for s in signals(client, company_id) if s["source_url"].endswith("/newsroom/old")][0]
    assert old["freshness"] == "stale" and old["score_components"]["components"]["recency"] == 15


def test_missing_publication_date_is_unknown(client, web, company_id):
    build_web(web)
    use(FakeProvider(judge()))
    analyze(client, company_id)
    sec = [s for s in signals(client, company_id) if s["source_url"] == "https://ledgerline.io/security"][0]
    assert sec["published_at"] is None and sec["published_date_source"] is None
    assert sec["freshness"] == "unknown" and sec["confidence"] != "high"


def test_inaccessible_sources_are_recorded_and_run_continues(client, web, company_id):
    build_web(web, news_robots="User-agent: *\nDisallow: /\n")
    web.down.add("techcrunch.com")
    use(FakeProvider(judge()))
    analyze(client, company_id)
    run = client.get(f"/api/v1/companies/{company_id}/signals/analysis").json()
    statuses = {s["source_name"]: s["status"] for s in run["sources"]}
    assert statuses["google_news_rss"] == "robots_disallowed" and statuses["techcrunch"] == "failed"
    assert statuses["dealroom"] == "not_accessible" and statuses["wellfound"] == "not_accessible"
    assert run["status"] == "partially_completed" and "google_news_rss" in run["error_details"]
    assert signals(client, company_id)  # the readable sources still produced signals
    assert not [u for u in web.requests if "dealroom" in u or "wellfound" in u]  # never contacted


def test_no_candidates_does_not_mean_no_intent(client, web, company_id):
    web.site("ledgerline.io", HOME, pages={"/newsroom": newsroom(), "/careers": "<html><body>Hi</body></html>",
                                            "/security": "<html><body>Hi</body></html>"})
    provider = use(FakeProvider(judge()))
    analyze(client, company_id)
    run = client.get(f"/api/v1/companies/{company_id}/signals/analysis").json()
    assert provider.calls == []  # Gemini is not called when there is nothing to interpret
    assert "not evidence that the company has no buying intent" in run["details"]["summary"]
    assert signals(client, company_id) == []


# ------------------------------------------------------------------ 10–12 failures and validation


def test_gemini_failure_saves_no_signals(client, db, web, company_id):
    build_web(web)
    use(FakeProvider(failing(LLMUnavailableError("HTTP 503"))))
    analyze(client, company_id)
    run = client.get(f"/api/v1/companies/{company_id}/signals/analysis").json()
    assert run["status"] == "failed" and "no signals were saved" in run["error_details"]
    assert db.scalar(select(func.count()).select_from(BuyingSignal)) == 0
    assert db.scalar(select(func.count()).select_from(SourceRetrieval)) > 0  # what was read is still recorded


def test_invalid_evidence_references_are_rejected(client, db, web, company_id):
    other = Company(name="Other", website_url="https://other.io", domain="other.io")
    db.add(other)
    db.flush()
    foreign = Evidence(company_id=other.id, source_url="https://other.io", excerpt="SOC 2", category="compliance",
                       kind="observed_fact")
    db.add(foreign)
    db.commit()
    build_web(web)
    use(FakeProvider(judge(default={"evidence_ids": [str(uuid.uuid4()), str(foreign.id), "nonsense"]})))
    analyze(client, company_id)
    items = signals(client, company_id)
    assert items and all(s["status"] == "needs_review" for s in items)
    assert all(str(foreign.id) not in map(str, s["evidence_ids"]) for s in items)
    issues = client.get(f"/api/v1/companies/{company_id}/signals/analysis").json()["details"]["validation_issues"]
    assert any(i.get("evidence_id") == str(foreign.id) for i in issues)


def test_confirmed_requires_source_support(client, web, company_id):
    build_web(web)
    # The model claims the security page is a hiring signal and calls it confirmed: the text does not say so.
    use(FakeProvider(judge(lambda c: {"category": "security_compliance_hiring"}
                           if c["url"].endswith("/security") else None)))
    analyze(client, company_id)
    sec = [s for s in signals(client, company_id) if s["source_url"] == "https://ledgerline.io/security"][0]
    assert sec["status"] == "reasonable_inference" and "Downgraded" in sec["uncertainty"]


def test_conflicting_information_needs_review(client, web, company_id):
    build_web(web, news_articles=[article("Our SOC 2 journey", "We are pursuing SOC 2 Type II; audit underway.", 20,
                                          "/newsroom/soc2")])
    use(FakeProvider(judge(lambda c: {"compliance_stage": "achieved"} if "pursuing" in c["excerpt"] else (
        {"contradictions": ["The careers page and job board disagree on the role."]}
        if c["source"] == "greenhouse" else None))))
    analyze(client, company_id)
    items = signals(client, company_id)
    soc2 = [s for s in items if s["source_url"].endswith("/newsroom/soc2")][0]
    assert soc2["status"] == "needs_review" and any("compliance stage" in c for c in soc2["contradictions"])
    hiring = by_category(items, "security_compliance_hiring")[0]
    assert hiring["status"] == "needs_review" and hiring["contradictions"]


# ------------------------------------------------------------------ 13 scoring


def test_signal_scoring_is_deterministic():
    kw = dict(category="security_compliance_hiring", compliance_stage=None, source_name="greenhouse",
              observation_type="direct_observation", rejected_references=False, fresh="fresh",
              framework_mentioned=True, security_role=True, senior_compliance_role=True)
    a, da = score_signal(**kw)
    b, _ = score_signal(**kw)
    assert a == b == 98 and da["raw_score"] == 98.0  # .4·100 + .2·90 + .2·100 + .2·100
    assert strength_band(a) == "strong"
    stale, _ = score_signal(**{**kw, "fresh": "stale"})
    unknown, _ = score_signal(**{**kw, "fresh": "unknown"})
    assert stale < unknown < a  # unknown date is neither current nor old
    funding, _ = score_signal(**{**kw, "category": "funding_growth", "framework_mentioned": False,
                                 "security_role": False, "senior_compliance_role": False})
    assert funding < 70
    heavy = get_settings().model_copy(update={"signal_weight_recency": 5.0})
    assert score_signal(**{**kw, "fresh": "stale"}, settings=heavy)[0] < stale
    assert freshness(None) == "unknown"
    assert freshness(NOW - timedelta(days=10)) == "fresh" and freshness(NOW - timedelta(days=60)) == "recent"
    assert freshness(NOW - timedelta(days=120)) == "aging" and freshness(NOW - timedelta(days=400)) == "stale"


# ------------------------------------------------------------------ 14–15 review and history


def test_human_review_and_rejection(client, web, company_id):
    build_web(web)
    use(FakeProvider(judge()))
    analyze(client, company_id)
    items = signals(client, company_id)
    target, other = items[0], items[1]
    url = f"/api/v1/companies/{company_id}/decisions"
    rej = client.post(url, json={"decision_type": "reject_signal", "reviewer": "Growth Lead",
                                 "signal_id": target["id"], "comments": "Generic marketing copy."})
    assert rej.status_code == 201 and rej.json()["signal_status"] == "rejected_candidate"
    ok = client.post(url, json={"decision_type": "confirm_signal", "reviewer": "Growth Lead", "signal_id": other["id"]})
    assert ok.status_code == 201
    assert client.post(url, json={"decision_type": "reject_signal", "reviewer": "x"}).status_code == 422
    after = signals(client, company_id)
    assert target["id"] not in [s["id"] for s in after]  # hidden by default
    all_items = {s["id"]: s for s in signals(client, company_id, include_rejected=True)}
    assert all_items[target["id"]]["status"] == "confirmed_observation"  # AI classification unchanged
    assert all_items[target["id"]]["effective_status"] == "rejected_candidate"
    assert all_items[target["id"]]["review"]["comments"] == "Generic marketing copy."
    trail = client.get(url).json()
    assert [d["decision_type"] for d in trail][-2:] == ["reject_signal", "confirm_signal"]
    overview = client.get("/api/v1/signals/overview").json()
    assert overview["total_signals"] == len(items) - 1
    assert overview["companies"][0]["icp_status"] == "qualified"  # shown alongside, not combined


def test_signal_history_is_preserved(client, db, web, company_id):
    build_web(web)
    use(FakeProvider(judge()))
    analyze(client, company_id)
    first = {s["id"]: s for s in signals(client, company_id)}
    again = analyze(client, company_id)
    assert again.status_code == 409 and again.json()["error"]["code"] == "already_analysed"
    build_web(web, rss_items=[("Ledgerline opens new office in Berlin", "https://news.example.com/c", 2)])
    assert analyze(client, company_id, "refresh").status_code == 202
    second = {s["id"]: s for s in signals(client, company_id)}
    assert set(first) < set(second)  # nothing removed, one new event added
    for sid, s in first.items():
        assert second[sid]["status"] == s["status"] and second[sid]["signal_score"] == s["signal_score"]
        assert second[sid]["last_seen_at"] >= s["last_seen_at"]  # seen again, not duplicated
    keys = db.scalars(select(BuyingSignal.event_key)).all()
    assert len(keys) == len(set(keys))


def test_signal_analysis_requires_an_icp_assessment(client, db, web):
    c = Company(name="New", website_url="https://new.io", domain="new.io")
    db.add(c)
    db.commit()
    use(FakeProvider(judge()))
    res = analyze(client, str(c.id))
    assert res.status_code == 409 and res.json()["error"]["code"] == "assessment_required"
