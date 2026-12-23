"""The automatic run and the review loop, from opening the website to a moved meeting.

Hunter.io, the websites, Gemini, Resend and Google Calendar are fakes; everything between them is the real code on a real
database. All companies and people are fictional.
"""

from __future__ import annotations

import json
import re
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import sessionmaker

from app.agent import calendar, engine as agent, google_calendar
from app.agent.inbox import InboundEmail, strip_quoted
from app.agent.zoho import ZohoClient, sync
from app.api.v1.signals import get_fetcher_pool_factory
from app.contacts.hunter import HunterClient, get_hunter_client_factory
from app.discovery.fetcher import WebsiteFetcher
from app.main import app
from app.models import (
    Company, DraftFeedback, DraftPreview, HumanDecision, Meeting, OutreachDraft, OutreachLearning, OutreachThread, PipelineRun)
from app.outreach.generate import lay_out
from app.outreach.sender import SendResult
from app.qualification.llm import LLMRateLimitError, LLMResult, LLMUnavailableError
from app.services import pipeline
from app.signals.sources import FetcherPool
from tests.fakeweb import RICH_ABOUT, RICH_CUSTOMERS, RICH_HOME, RICH_PRODUCT
from tests.test_agent import DOMAIN, FakeGoogle, FakeInbox, _agent_settings, a_working_slot, ask, local, model  # noqa: F401
from tests.test_outreach import FakeSender, _wire, use_ai, use_sender  # noqa: F401
from tests.test_qualification import answer

ME, STAND_IN = "lead@sprinto.example", "judge@bot.example"
SITES = ["alpha.io", "bravo.io", "charlie.io", "delta.io", "echo.io"]  # best fit first; echo's site is down
STAGE = {"alpha": "strong", "bravo": "strong", "charlie": "moderate", "delta": "moderate"}


class Hunter:
    def __init__(self):
        self.calls, self.no_people, self.discover_status = [], set(), 200

    def handler(self, req: httpx.Request):
        op = req.url.path.rsplit("/", 1)[-1]
        self.calls.append(op)
        if op == "discover":
            assert req.method == "POST" and json.loads(req.content)["headcount"] == ["51-200", "201-500"]
            return httpx.Response(self.discover_status, json={"data": [
                {"domain": d, "organization": d, "emails_count": {"personal": n, "generic": 0, "total": n}}
                for d, n in [("sprinto.com", 99), ("tiny.io", 1), *((d, 30) for d in SITES)]]})
        domain = req.url.params.get("domain", "")
        if op == "domain-search" and domain not in self.no_people:
            return httpx.Response(200, json={"data": {"organization": domain, "accept_all": False, "emails": [{
                "value": f"dana@{domain}", "type": "personal", "provenance": "found", "confidence": 91,
                "first_name": "Dana", "last_name": "Reyes", "position": "Chief Technology Officer", "department": "it",
                "seniority": "executive", "verification": {"date": "2026-12-01", "status": "valid"},
                "sources": [{"uri": "https://x.example", "extracted_on": "2026-11-01", "last_seen_on": "2026-12-01",
                             "still_on_page": True}]}]}})
        if op == "email-verifier":
            return httpx.Response(200, json={"data": {"status": "valid", "score": 95}})
        return httpx.Response(404, json={"errors": [{"id": "not_found"}]})

    def factory(self):
        return HunterClient("test-key", transport=httpx.MockTransport(self.handler), sleep=lambda _s: None)


class Gemini:
    """Answers each kind of question the way Gemini would, by the schema it is asked for."""

    name, model = "fake", "test-fake-model"

    def __init__(self):
        self.revisions, self.asked = [], []
        self.studied, self.contexts, self.style, self.style_busy = [], [], ["Keep the email under 60 words."], False
        self.busy, self.recommended, self.contradictions = 0, "qualified", ()

    def generate_json(self, *, system, prompt, schema):
        kind = schema.__name__
        self.asked.append(kind)
        if kind == "DraftOutput":
            ctx = json.loads(prompt.split("CONTEXT (JSON):\n")[1].split("\n\nWrite the email now")[0])
            self.contexts.append(ctx)
            name = ctx["company"]["domain"].split(".")[0].title()
            out = {"subject": f"SOC 2 at {name}", "cited_evidence": [next(iter(ctx["evidence"]))],
                   "claims": [{"phrase": "serves finance teams", "evidence": next(iter(ctx["evidence"]))},
                              {"phrase": "names SOC 2 controls on its site.", "evidence": "e2"},
                              {"phrase": "raised $90 million", "evidence": "E1"},  # not in the email
                              {"phrase": "larger customers", "evidence": "E99"}],  # no such source
                   "personalization_basis": "x", "uncertainties": [],
                   "body": f"Hi Dana,\n\nI read that {name} serves finance teams and names SOC 2 controls on its site. "
                           "Sprinto automates SOC 2, ISO 27001 and GDPR work, collecting audit evidence from the tools "
                           "you already use, so security reviews from larger customers are quicker to answer.\n\n"
                           "Would a short call next week be useful?\n\nBest,\nGrowth Lead"}
        elif kind == "StyleOutput":
            self.studied.append(json.loads(prompt.split("DATA (JSON):\n")[1].split("\n\nWrite the rules")[0]))
            if self.style_busy:
                raise LLMRateLimitError("HTTP 429")
            out = {"rules": self.style}
        elif kind == "Revision":
            out = self.revisions.pop(0)
        elif kind == "ContactInterpretation":
            raise LLMUnavailableError("not needed: ranking works without it")
        else:
            m = re.search(r'"domain": \{\s*"value": "(\w+)\.io"', prompt)
            if self.busy:
                self.busy -= 1
                raise LLMRateLimitError("HTTP 429")
            out = answer(prompt, stage=STAGE[m.group(1)], recommended=self.recommended,
                         contradictions=self.contradictions)
        return LLMResult(text=json.dumps(out), provider=self.name, model=self.model, latency_ms=1, attempts=1)


def page(name, html):
    return html.replace("Ledgerline", name)


@pytest.fixture()
def site(client, db, engine, web, _agent_settings, fetcher_factory, monkeypatch):  # noqa: F811
    s = _agent_settings
    saved = s.outreach_send_mode, s.outreach_test_recipients, s.run_company_count, s.run_auto_start, s.outreach_email_drafts
    s.run_auto_start = s.outreach_email_drafts = True
    s.outreach_send_mode, s.outreach_test_recipients, s.run_company_count = "test_only", ME, 5
    s.outreach_company_email = STAND_IN
    for d in SITES[:-1]:
        n = d.split(".")[0].title()
        web.site(d, page(n, RICH_HOME), pages={"/about": page(n, RICH_ABOUT), "/product": page(n, RICH_PRODUCT),
                                               "/customers": page(n, RICH_CUSTOMERS)})
    web.down.add("echo.io")

    class W:
        hunter, ai, inbox = Hunter(), Gemini(), FakeInbox()
        sender = use_sender(FakeSender(SendResult(True, "<m@sprinto.example>", None)))
        cal = None
    w = W()
    w.db, w.client, w.settings, w.web = db, client, s, web
    use_ai(w.ai)
    app.dependency_overrides[get_hunter_client_factory] = lambda: w.hunter.factory
    app.dependency_overrides[get_fetcher_pool_factory] = lambda: lambda: FetcherPool(
        lambda host, types: WebsiteFetcher(host, client=web.client(), resolver=web.resolve, sleep=lambda _s: None,
                                           content_types=types))
    app.dependency_overrides[pipeline.get_launcher] = lambda: lambda job: job()
    monkeypatch.setattr(pipeline, "AI_PAUSE_S", 0)
    w.factory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)

    def tick(*steps):
        return agent.tick(w.factory, inbox=w.inbox, provider_factory=lambda: model(*steps) if steps else w.ai,
                          sender_factory=lambda: w.sender, calendar_factory=lambda: w.cal)

    def mail(to, sender, body, subject="Re: hello"):
        w.inbox.emails.append(InboundEmail(id=f"mail-{len(w.inbox.emails)}", sender=sender, to=(to,), subject=subject,
                                           received_at=datetime.now(UTC), message_id=None, body=body))

    def review(company, body, sender=ME):
        """Reply to the newest preview of that company's draft."""
        p = db.scalar(select(DraftPreview).join(OutreachDraft, OutreachDraft.id == DraftPreview.draft_id)
                      .join(Company).where(Company.domain == company).order_by(DraftPreview.created_at.desc()))
        mail(f"r-{p.reply_token}@{DOMAIN}", sender, body)
        r = tick()
        db.expire_all()
        return r

    def thread(company):
        return db.scalar(select(OutreachThread).join(Company, Company.id == OutreachThread.company_id)
                         .where(Company.domain == company).execution_options(populate_existing=True))

    def judge(company, body, *steps):
        mail(f"r-{thread(company).reply_token}@{DOMAIN}", STAND_IN, body)
        r = tick(*steps)
        db.expire_all()
        return r
    w.tick, w.mail, w.review, w.thread, w.judge = tick, mail, review, thread, judge
    w.open = lambda: client.post("/api/v1/runs/open").json()
    yield w
    s.outreach_send_mode, s.outreach_test_recipients, s.run_company_count, s.run_auto_start, s.outreach_email_drafts = saved
    for dep in (pipeline.get_launcher, get_fetcher_pool_factory):
        app.dependency_overrides.pop(dep, None)


# ============================================================================ the run


def test_opening_the_site_finds_companies_keeps_the_top_three_and_emails_the_drafts(site):
    run = site.open()
    assert (run["status"], run["step"], run["error"]) == ("ready", "review", None), run
    assert (run["found"], run["read"], run["checked"]) == (5, 4, 4)  # echo's website was down, and there was no other
    assert {c["domain"] for c in run["companies"]} == set(SITES)  # never Sprinto itself, nor a company with no people
    assert [t["domain"] for t in run["top"]] == ["alpha.io", "bravo.io", "charlie.io"]
    assert all(t["email"] == f"dana@{t['domain']}" and t["draft_status"] == "awaiting_review" for t in run["top"])
    # The drafts went to me, and to nobody else.
    assert [m["to"] for m in site.sender.sent] == [ME] * 3
    first = site.sender.sent[0]
    assert first["subject"].startswith("[Review]") and "Reply APPROVE" in first["body"]
    assert run["top"][0]["body"] in first["body"] and first["reply_to"].endswith(f"@{DOMAIN}")
    assert len({m["reply_to"] for m in site.sender.sent}) == 3


def test_opening_the_site_again_starts_nothing(site):
    first = site.open()
    calls = len(site.hunter.calls), len(site.ai.asked), len(site.sender.sent)
    assert site.open()["id"] == first["id"]
    assert (len(site.hunter.calls), len(site.ai.asked), len(site.sender.sent)) == calls
    assert site.db.scalar(select(func.count()).select_from(PipelineRun)) == 1


def test_with_auto_start_off_only_the_button_starts_a_run(site):
    site.settings.run_auto_start = False
    assert site.open() is None and not site.hunter.calls
    assert site.client.post("/api/v1/runs/start").status_code == 202
    assert site.client.get("/api/v1/runs/latest").json()["status"] == "ready"


def test_a_company_with_nobody_to_write_to_is_replaced_by_the_next(site):
    site.hunter.no_people = {"alpha.io"}
    assert [t["domain"] for t in site.open()["top"]] == ["bravo.io", "charlie.io", "delta.io"]


def test_a_failed_run_says_why_and_continues_from_there(site):
    site.hunter.discover_status = 429
    run = site.open()
    assert run["status"] == "failed" and "usage limit" in run["error"]
    assert site.open()["status"] == "failed"  # reopening does not retry by itself
    site.hunter.discover_status = 200
    assert site.client.post("/api/v1/runs/retry").status_code == 202
    assert site.client.get("/api/v1/runs/latest").json()["status"] == "ready"


def test_an_interrupted_run_continues_without_repeating_work(site, monkeypatch):
    class PowerCut(BaseException):
        pass

    def cut(*_a):
        raise PowerCut

    def launch(job):
        try:
            job()
        except PowerCut:
            pass
    monkeypatch.setattr(pipeline, "_drafts", cut)
    app.dependency_overrides[pipeline.get_launcher] = lambda: launch
    site.client.post("/api/v1/runs/open")
    monkeypatch.undo()
    site.db.expire_all()
    run = site.db.scalar(select(PipelineRun))
    assert (run.status, run.step) == ("running", "drafts")
    asked = len(site.ai.asked)
    run = site.open()
    assert run["status"] == "ready"
    assert site.ai.asked[asked:] == ["DraftOutput"] * 3


def test_a_website_that_cannot_be_read_is_replaced(site):
    site.settings.run_company_count = 3
    for d in ("alpha.io", "bravo.io"):
        site.web.down.add(d)
    run = site.open()
    assert (run["found"], run["read"]) == (3, 2)  # charlie and delta replaced them; echo, the last one, is down too
    assert [t["domain"] for t in run["top"]] == ["charlie.io", "delta.io"]


def test_spare_websites_are_read_at_the_same_time_and_the_extra_ones_left_out(site):
    site.settings.run_company_count = 3
    site.web.down.add("alpha.io")
    run = site.open()
    assert (run["status"], run["found"], run["read"], run["checked"]) == ("ready", 3, 3, 3)
    assert {t["domain"] for t in run["top"]} == {"bravo.io", "charlie.io", "delta.io"}
    assert site.hunter.calls.count("discover") <= 2  # one search, so no second round


def test_a_new_search_keeps_the_earlier_top_companies(site):
    site.settings.run_company_count, site.settings.run_spare_companies = 1, 0
    first = site.open()
    assert first["earlier"] == []
    site.client.post("/api/v1/runs/start")
    run = site.client.get("/api/v1/runs/latest").json()
    assert run["id"] != first["id"] and run["top"][0]["domain"] != first["top"][0]["domain"]
    kept = run["earlier"][0]
    assert [kept[k] for k in ("domain", "draft_id", "subject", "body")] == [
        first["top"][0][k] for k in ("domain", "draft_id", "subject", "body")]


def test_an_earlier_company_can_be_edited_and_emailed_while_a_search_runs(site):
    first = site.open()
    app.dependency_overrides[pipeline.get_launcher] = lambda: lambda job: None  # the new search never finishes
    site.client.post("/api/v1/runs/start")
    run = site.client.get("/api/v1/runs/latest").json()
    assert (run["status"], run["top"]) == ("running", [])
    assert [t["domain"] for t in run["earlier"]] == [t["domain"] for t in first["top"]]
    t, url = run["earlier"][0], f"/api/v1/outreach/drafts/{run['earlier'][0]['draft_id']}"
    assert t["proof"]
    r = site.client.post(f"{url}/edit", json={"subject": t["subject"], "body": t["body"].replace("Hi", "Hello", 1),
                                              "base_version": t["version"]})
    assert r.status_code == 200, r.text
    before = len(site.sender.sent)
    r = site.client.post(f"{url}/send-final", json={"confirm": True})
    assert r.status_code == 200, r.text
    assert len(site.sender.sent) == before + 1
    assert site.client.get("/api/v1/runs/latest").json()["earlier"][0]["draft_status"] == "sent"


def test_companies_gemini_was_too_busy_for_are_tried_again(site):
    site.ai.busy = 6
    run = site.open()
    assert (run["status"], run["checked"]) == ("ready", 4)


def test_a_high_score_with_a_cautious_ai_goes_on_and_is_recorded(site):
    site.ai.recommended = "needs_review"
    run = site.open()
    assert [t["domain"] for t in run["top"]] == ["alpha.io", "bravo.io", "charlie.io"]
    d = site.db.scalars(select(HumanDecision).where(HumanDecision.qualification_status == "qualified")).all()
    assert d and {x.reviewer for x in d} == {"Automatic run"}


def test_contradictory_evidence_still_needs_me(site):
    site.ai.contradictions = ("The site gives two different founding years.",)
    run = site.open()
    assert run["status"] == "failed" and "clear fit" in run["error"]


def test_only_one_run_at_a_time(site):
    site.db.add(PipelineRun(status="running", step="find"))
    site.db.commit()
    r = site.client.post("/api/v1/runs/start")
    assert r.status_code == 409 and r.json()["error"]["code"] == "run_in_progress"


# ============================================================================ the review loop


def test_reply_with_changes_then_approve_sends_the_final_email(site):
    top = site.open()["top"][0]
    new = top["body"].replace("Would a short call next week be useful?", "Open to 15 minutes on Tuesday?")
    site.ai.revisions = [{"action": "change", "subject": top["subject"], "body": new, "summary": "Asked for 15 minutes."}]
    assert site.review("alpha.io", "Ask for 15 minutes on Tuesday instead.").reviews == 1
    again = site.sender.sent[-1]
    assert again["to"] == ME and again["subject"].startswith("[Review 2]") and "15 minutes on Tuesday" in again["body"]
    assert "Asked for 15 minutes." in again["body"]

    assert site.review("alpha.io", "Approve").reviews == 1
    final = site.sender.sent[-1]
    assert (final["to"], final["subject"], final["body"]) == (STAND_IN, top["subject"], new)
    lesson = site.db.scalar(select(OutreachLearning))  # what I changed is what the next draft learns from
    assert lesson.decision == "edited" and [c["part"] for c in lesson.changes] == ["cta"]
    row = site.client.get("/api/v1/runs/latest").json()["top"][0]
    assert (row["draft_status"], row["version"], row["last_feedback"]["result"]) == ("sent", 1, "Approved and sent.")
    n = len(site.sender.sent)
    site.tick()  # the same replies are still in the inbox
    site.review("alpha.io", "approve")
    assert len(site.sender.sent) == n  # never sent twice


def test_drafting_still_works_after_the_first_lesson_and_uses_it(site):
    site.open()
    site.review("alpha.io", "approve")
    bravo = site.db.scalar(select(OutreachDraft).join(Company).where(Company.domain == "bravo.io"))
    assert site.client.post(f"/api/v1/companies/{bravo.company_id}/outreach/drafts/generate", json={}).status_code == 202
    run = site.client.get(f"/api/v1/companies/{bravo.company_id}/outreach/drafting").json()
    assert run["status"] == "completed", run
    used = site.client.get(f"/api/v1/outreach/drafts/{run['result_id']}").json()["generation_details"]
    assert len(used["past_decisions_used"]) == 1


def test_only_my_own_reply_counts(site):
    site.open()
    n = len(site.sender.sent)
    site.review("alpha.io", "approve", sender="someone@else.example")
    assert len(site.sender.sent) == n and site.db.scalar(select(DraftFeedback.id)) is None


def test_changes_and_sending_from_the_website(site):
    top = site.open()["top"][0]
    site.ai.revisions = [{"action": "change", "subject": "SOC 2, quickly", "body": top["body"], "summary": "New subject."}]
    r = site.client.post(f"/api/v1/outreach/drafts/{top['draft_id']}/feedback", json={"message": "Shorter subject"})
    assert r.status_code == 200 and r.json()["action"] == "change"
    assert len(site.sender.sent) == 3  # only the three drafts: a change made here is not emailed to me
    r = site.client.post(f"/api/v1/outreach/drafts/{top['draft_id']}/send-final", json={"confirm": True})
    assert r.status_code == 200 and site.sender.sent[-1]["subject"] == "SOC 2, quickly"
    r = site.client.post(f"/api/v1/outreach/drafts/{top['draft_id']}/send-final", json={"confirm": True})
    assert r.status_code == 409 and r.json()["error"]["code"] == "already_sent"


def _on_the_page(site):
    site.settings.outreach_email_drafts = False
    return site.open()["top"]


def _row(site, i=0):
    return site.client.get("/api/v1/runs/latest").json()["top"][i]


def test_my_words_and_my_edits_change_the_draft_and_nothing_is_emailed_to_me(site):
    top = _on_the_page(site)[0]
    url = f"/api/v1/outreach/drafts/{top['draft_id']}"
    assert (top["disagreement"], top["times_changed"], top["can_restyle"]) == (None, 0, False)

    small = top["body"].replace("next week", "on Tuesday")
    site.ai.revisions = [{"action": "change", "subject": top["subject"], "body": small, "summary": "Asked for Tuesday."},
                         {"action": "approve", "subject": "", "body": "", "summary": ""}]
    r = site.client.post(f"{url}/feedback", json={"message": "Ask for Tuesday"})
    assert r.status_code == 200 and r.json()["result"] == "Asked for Tuesday."
    first = _row(site)
    assert first["body"] == small and first["times_changed"] == 1 and 1 <= first["disagreement"] <= 3
    # Saying "send it" is not the button: nothing goes out.
    assert site.client.post(f"{url}/feedback", json={"message": "I am happy with this one now"}).json()["action"] == "unclear"
    assert site.client.post(f"{url}/feedback", json={"message": "send it"}).json()["action"] == "unclear"

    big = {"subject": "Quick question", "body": "Hi Dana,\n\nCan we talk about SOC 2?\n\nBest,\nGrowth Lead", "base_version": 0}
    assert site.client.post(f"{url}/edit", json=big).status_code == 409  # started from an old version
    second = site.client.post(f"{url}/edit", json={**big, "base_version": 1}).json()
    assert second["times_changed"] == 2 and first["disagreement"] < 7 <= second["disagreement"] <= 10
    now = _row(site)
    assert (now["disagreement"], now["body"]) == (second["disagreement"], big["body"])
    kinds = [h["kind"] for h in now["history"]]
    assert kinds[0] == "edited" and sorted(kinds) == ["asked", "asked", "asked", "edited", "rewritten"]
    assert site.sender.sent == []

    assert site.client.post(f"{url}/send-final", json={"confirm": True}).status_code == 200
    assert [(m["to"], m["body"]) for m in site.sender.sent] == [(STAND_IN, big["body"])]


def _edit_and_send(site, top, body="Hi Dana,\n\nCan we talk about SOC 2?\n\nCheers,\nGrowth Lead"):
    url = f"/api/v1/outreach/drafts/{top['draft_id']}"
    assert site.client.post(f"{url}/edit", json={"subject": top["subject"], "body": body,
                                                 "base_version": top["version"]}).status_code == 200
    assert site.client.post(f"{url}/send-final", json={"confirm": True}).status_code == 200


def learn(site):
    r = site.client.post("/api/v1/outreach/style/learn")
    assert r.status_code == 200, r.text
    return r.json()


def test_it_learns_my_style_and_writes_the_next_draft_with_it(site):
    alpha, bravo, _ = _on_the_page(site)
    assert learn(site) is None and site.ai.studied == []  # nothing decided yet
    site.ai.revisions = [{"action": "change", "subject": alpha["subject"], "body": alpha["body"].replace("Best", "Cheers"), "summary": "x"}]
    site.client.post(f"/api/v1/outreach/drafts/{alpha['draft_id']}/feedback", json={"message": "Say cheers"})
    _edit_and_send(site, _row(site))
    site.ai.style = ["Keep the email under 60 words.", "  Keep the email under 60 words. ", "See https://x.example", "y" * 200]
    assert learn(site)["rules"] == ["Keep the email under 60 words."]  # repeats, links and essays are dropped
    seen = site.ai.studied[-1]["emails"][0]
    assert seen["they_asked"] == ["Say cheers"] and "Cheers" in seen["they_sent"]["body"] and seen["ai_wrote"]["body"] == alpha["body"]
    learn(site)
    assert len(site.ai.studied) == 1  # nothing new was decided, so Gemini is not asked again

    waiting = _row(site, 1)
    assert waiting["can_restyle"] and not waiting["in_my_style"]
    r = site.client.post(f"/api/v1/outreach/drafts/{bravo['draft_id']}/restyle")
    assert r.status_code == 200, r.text
    new = r.json()["top"][1]
    assert new["draft_id"] != bravo["draft_id"] and new["in_my_style"] and not new["can_restyle"]
    assert (new["disagreement"], new["history"], new["draft_status"]) == (None, [], "awaiting_review")
    assert site.ai.contexts[-1]["style_guide"] == ["Keep the email under 60 words."]
    assert site.db.scalar(select(func.count()).select_from(OutreachLearning)) == 1  # replacing it is not a rejection
    assert site.client.post(f"/api/v1/outreach/drafts/{bravo['draft_id']}/restyle").status_code == 404

    _edit_and_send(site, new)  # the second email builds on what the first one taught
    site.ai.style = ["Open with a question."]
    assert learn(site) == {**learn(site), "rules": ["Open with a question."], "learned_from": 2}
    assert site.ai.studied[-1]["earlier_rules"] == ["Keep the email under 60 words."] and len(site.ai.studied[-1]["emails"]) == 2


def test_an_edited_draft_is_never_written_over(site):
    alpha, bravo, _ = _on_the_page(site)
    _edit_and_send(site, alpha)
    learn(site)
    site.client.post(f"/api/v1/outreach/drafts/{bravo['draft_id']}/edit", json={
        "subject": "Mine", "body": "Hi Dana,\n\nMy own words.\n\nBest,\nGrowth Lead", "base_version": 0})
    assert site.client.post(f"/api/v1/outreach/drafts/{bravo['draft_id']}/restyle").status_code == 409
    assert _row(site, 1)["subject"] == "Mine"


def test_when_gemini_is_busy_the_style_is_learned_next_time(site):
    alpha, *_ = _on_the_page(site)
    _edit_and_send(site, alpha)
    site.ai.style_busy = True
    assert learn(site) is None
    site.ai.style_busy = False
    assert learn(site)["rules"]


def test_emails_sent_as_written_teach_no_rules(site):
    alpha, *_ = _on_the_page(site)
    site.client.post(f"/api/v1/outreach/drafts/{alpha['draft_id']}/send-final", json={"confirm": True})
    assert learn(site) is None and site.ai.studied == []


def test_each_fact_is_shown_with_the_websites_own_words(site):
    top = _on_the_page(site)[0]
    seen = next(c for c in site.ai.contexts if c["company"]["domain"] == top["domain"])["evidence"]
    facts = [p for p in top["proof"] if p["about"] == "email"]
    assert [p["phrase"] for p in facts] == ["serves finance teams", "names SOC 2 controls on its site"]
    assert all(p["quote"] in [e["excerpt"] for e in seen.values()] and p["url"].startswith("http") for p in top["proof"])

    body = top["body"].replace("serves finance teams", "raised a big round")
    site.client.post(f"/api/v1/outreach/drafts/{top['draft_id']}/edit",
                     json={"subject": top["subject"], "body": body, "base_version": 0})
    # The fact I took out has no proof any more, and the one I made up never gets any.
    assert [p["phrase"] for p in _row(site)["proof"] if p["about"] == "email"] == ["names SOC 2 controls on its site"]


def test_without_the_company_address_an_approval_waits(site):
    site.settings.outreach_company_email = ""
    site.open()
    site.review("alpha.io", "Approved!")
    fb = site.db.scalar(select(DraftFeedback))
    assert fb.action == "approve" and "OUTREACH_COMPANY_EMAIL" in fb.result
    assert {m["to"] for m in site.sender.sent} == {ME}
    run = site.client.get("/api/v1/runs/latest").json()
    assert run["top"][0]["draft_status"] == "ready_to_send" and run["company_email_set"] is False


def test_an_invented_link_in_a_rewrite_is_refused(site):
    top = site.open()["top"][0]
    bad = {"action": "change", "subject": "x", "body": top["body"] + "\nhttps://made-up.example", "summary": "x"}
    site.ai.revisions = [bad, bad]
    r = site.client.post(f"/api/v1/outreach/drafts/{top['draft_id']}/feedback", json={"message": "Add a link"})
    assert r.status_code == 502 and r.json()["error"]["code"] == "rewrite_failed"


# ============================================================================ three companies, one inbox


@pytest.fixture()
def sent(site):
    site.open()
    for d in ("alpha.io", "bravo.io", "charlie.io"):
        site.review(d, "approve")
    assert [m["to"] for m in site.sender.sent[-3:]] == [STAND_IN] * 3
    return site


def test_replies_from_the_shared_inbox_reach_the_right_company(sent):
    sent.judge("bravo.io", "Not for us.", ask("not_interested", "update_crm"), ask("not_interested", "done"))
    assert [sent.thread(d).stage for d in ("alpha.io", "bravo.io", "charlie.io")] == [
        "awaiting_reply", "not_interested", "awaiting_reply"]
    # A bot that answers the From address instead: matched by subject, never guessed.
    sent.mail("sales@sprinto.example", STAND_IN, "No thanks.", subject="RE: Re: SOC 2 at Charlie")
    sent.tick(ask("not_interested", "update_crm"), ask("not_interested", "done"))
    sent.mail("sales@sprinto.example", STAND_IN, "Hello?", subject="Something else")
    # only alpha is left, so there is nothing to guess
    r = sent.tick(ask("needs_info", "answer", answer="Sprinto automates SOC 2 work. Shall we talk?"),
                  ask("needs_info", "done"))
    sent.db.expire_all()
    assert sent.thread("charlie.io").stage == "not_interested" and r.replies_processed == 1


def test_an_ambiguous_reply_is_left_alone(sent):
    sent.mail("sales@sprinto.example", STAND_IN, "Yes please", subject="Something else")
    assert sent.tick(ask("interested", "done")).unmatched == 1


def test_zoho_keeps_the_three_companies_apart(sent):
    seen = []

    def handler(req):
        if req.url.path.endswith("/token"):
            return httpx.Response(200, json={"access_token": "t", "api_domain": "https://z.example", "expires_in": 3600})
        if "Notes" not in req.url.path:
            seen.append((req.method, req.url.path, json.loads(req.content)["data"][0]["Company"]))
        return httpx.Response(200, json={"data": [{"status": "success", "details": {"id": f"L{min(len(seen), 3)}" if req.method == "POST"
                                                                             else req.url.path.rsplit("/", 1)[-1]}}]})
    z = ZohoClient(client_id="a", client_secret="b", refresh_token="c", accounts_url="https://accounts.example",
                   transport=httpx.MockTransport(handler))
    assert sync(sent.factory, z) == (3, [])
    assert [(m, p) for m, p, _c in seen] == [("POST", "/crm/v8/Leads")] * 3 and len({c for *_x, c in seen}) == 3
    sent.judge("alpha.io", "No.", ask("not_interested", "update_crm"), ask("not_interested", "done"))
    assert sync(sent.factory, z) == (1, []) and seen[-1][:2] == ("PUT", f"/crm/v8/Leads/{sent.thread('alpha.io').zoho_lead_id}")


# ============================================================================ mixed replies and questions


def test_a_question_is_answered_and_the_conversation_stays_open(sent):
    sent.judge("alpha.io", "What does it do exactly?",
               ask("needs_info", "answer", answer="Sprinto automates SOC 2 work. Would a short call help?"),
               ask("needs_info", "done"))
    t = sent.thread("alpha.io")
    assert (t.stage, t.state["reply_status"], t.state["answers_sent"]) == ("awaiting_reply", "needs_info", 1)
    assert "Sprinto automates SOC 2 work" in sent.sender.sent[-1]["body"] and t.waiting_until > datetime.now(UTC)


def test_a_mixed_reply_answered_then_interested_gets_times(sent):
    sent.judge("alpha.io", "Interesting, but we are busy until January.",
               ask("mixed", "answer", answer="Understood. A short call now makes January easier. Would that help?"),
               ask("mixed", "done"))
    sent.judge("alpha.io", "Fine, when?", ask("interested", "check_calendar"), ask("interested", "propose_time"),
               ask("interested", "done"))
    assert sent.thread("alpha.io").stage == "times_offered"


@pytest.mark.parametrize("text", ["It costs $500 a month.", "See https://x.example", "We cut audit time by 80%.",
                                  "A lot of teams we work with moved over from Vanta."])
def test_an_answer_never_states_prices_links_or_figures(sent, text):
    n = len(sent.sender.sent)
    sent.judge("alpha.io", "How much?", ask("needs_info", "answer", answer=text), ask("needs_info", "hand_off"))
    assert len(sent.sender.sent) == n and sent.thread("alpha.io").stage == "handed_off"


def test_two_bots_cannot_talk_forever(sent):
    for _ in range(4):
        sent.judge("alpha.io", "Tell me more.", ask("needs_info", "answer", answer="Happy to explain on a call. OK?"),
                   ask("needs_info", "done"))
    t = sent.thread("alpha.io")
    assert t.state["answers_sent"] == 3 and t.stage == "handed_off"


# ============================================================================ "move it by 15 minutes"


def book_at(w, company, when):
    w.judge(company, "Works for me.", ask("interested", "check_calendar", date_time=local(when)),
            ask("interested", "book_meeting", date_time=local(when)), ask("interested", "done"))
    assert w.thread(company).stage == "booked"


MOVE = (ask("counter_proposed", "check_calendar", shift_minutes=15),
        ask("counter_proposed", "book_meeting", shift_minutes=15), ask("counter_proposed", "done"))


def test_move_by_15_minutes(sent):
    three, sent.cal = a_working_slot(15), FakeGoogle()
    book_at(sent, "alpha.io", three)
    sent.judge("alpha.io", "Please extend or reschedule my meet by 15 minutes.", MOVE[0])
    t = sent.thread("alpha.io")
    m = sent.db.get(Meeting, t.meeting_id)
    assert (m.original_start, m.current_start) == (three, three + timedelta(minutes=15)) and t.stage == "booked"
    assert sent.cal.starts == [three + timedelta(minutes=15)] and sent.cal.moves == 1  # one event, at the new time
    assert "I've moved our call to" in sent.sender.sent[-1]["body"]
    assert sent.sender.sent[-1]["subject"] == f"New time: {calendar.spoken(three + timedelta(minutes=15))}"


def test_the_booking_email_says_when_and_a_reply_to_it_is_matched(sent):
    three, sent.cal = a_working_slot(15), FakeGoogle()
    book_at(sent, "alpha.io", three)
    m, when = sent.sender.sent[-1], calendar.spoken(three)
    assert m["subject"] == f"You're booked: {when}"
    assert f"Great, you're booked for {when}. A Google Calendar invite is on its way." in m["body"]
    t = sent.thread("alpha.io")  # without the private reply address, the subject alone still finds the conversation
    mail = InboundEmail(id="x", sender=t.prospect_email, to=("someone@else.example",), subject=f"Re: {m['subject']}",
                        body="Can we move it by 15 minutes?", message_id=None, received_at=datetime.now(UTC))
    assert agent._match(sent.db, mail).id == t.id


def test_move_by_15_into_another_appointment_offers_other_times(sent):
    three = a_working_slot(15)
    sent.cal = FakeGoogle([three + timedelta(minutes=30)])  # something else starts right after the call
    book_at(sent, "alpha.io", three)
    sent.judge("alpha.io", "Push it by 15 minutes please.", MOVE[0])
    assert sent.cal.starts == [three] and sent.cal.moves == 0  # the booking was never touched
    assert "A)" in sent.sender.sent[-1]["body"] and sent.thread("alpha.io").stage == "booked"


def test_a_timeout_in_the_middle_of_a_move_is_finished_next_time(sent):
    three, sent.cal = a_working_slot(15), FakeGoogle()
    book_at(sent, "alpha.io", three)
    sent.cal.fail = [google_calendar.CalendarError("timeout", transient=True)]
    sent.judge("alpha.io", "15 minutes later?", MOVE[0])
    assert sent.cal.starts == [three] and sent.thread("alpha.io").state["pending"]["tool"] == "book_meeting"
    sent.tick(ask("unclear", "done"))
    assert sent.cal.starts == [three + timedelta(minutes=15)]


def test_a_meeting_sent_as_our_own_invite_is_moved_by_our_own_invite(sent):
    """Booked while Google was not connected: the prospect must not end up with two events."""
    three, sent.cal = a_working_slot(15), None
    book_at(sent, "alpha.io", three)
    sent.cal = FakeGoogle()
    sent.judge("alpha.io", "15 minutes later please", MOVE[0])
    t = sent.thread("alpha.io")
    assert not sent.cal.events and t.state["invite_sequence"] == 1 and sent.sender.sent[-1]["attachments"]
    assert sent.db.get(Meeting, t.meeting_id).current_start == three + timedelta(minutes=15)


def test_gmail_wrapped_quote_header_is_removed():
    body = "APPROVE\n\nOn Tue, 22 Dec 2026 at 21:00, Growth Lead <\nonboarding@resend.dev> wrote:\n\n> Draft for Dana"
    assert strip_quoted(body) == "APPROVE"


def test_a_name_without_best_is_signed_once():
    assert lay_out("Hi Dana,\n\nWorth a call?\n\nSam", sign_as="Sam") == "Hi Dana,\n\nWorth a call?\n\nBest,\nSam"


def test_a_one_paragraph_email_is_laid_out_without_changing_words():
    flat = ("Hi Leon, noting that Cast serves teams, I wanted to write. Sprinto automates SOC 2. It collects evidence. "
            "Open to a call next week?")
    out = lay_out(flat, sign_as="Growth Lead")
    assert out == ("Hi Leon,\n\nNoting that Cast serves teams, I wanted to write.\n\nSprinto automates SOC 2. It collects "
                   "evidence.\n\nOpen to a call next week?\n\nBest,\nGrowth Lead")
    assert lay_out(out, sign_as="Growth Lead") == out  # already laid out: untouched
    assert lay_out(flat + " Best, Growth Lead", sign_as="Growth Lead") == out


