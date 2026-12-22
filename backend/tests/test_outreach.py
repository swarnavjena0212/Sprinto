"""Part 8 — outreach review: drafting, review queue, editing, comparison, disagreement scoring, sending.

Gemini and SMTP are replaced by fakes; everything else (database, triggers, diff, scoring) is real.
"""

from __future__ import annotations

import json
import re

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from app.contacts.hunter import get_hunter_client_factory
from app.core.config import get_settings
from app.main import app
from app.models import Company, Contact, Evidence, HumanDecision, IcpAssessment
from app.outreach import scoring
from app.outreach.sender import SendResult, get_sender_factory
from app.qualification.llm import AINotConfiguredError, LLMUnavailableError, get_llm_provider_factory
from tests.fakellm import FakeProvider, failing
from tests.test_contacts import FakeHunter, verifier

ORIGINAL_BODY = (
    "Hi Dana,\n\n"
    "Saw that Ledgerline is hiring a GRC analyst to own SOC 2 readiness. Teams at your stage often lose weeks "
    "to evidence collection before the first audit.\n\n"
    "Sprinto automates evidence collection and control monitoring, so audits take weeks instead of months.\n\n"
    "Would a 20-minute call next week be useful to compare notes on your audit plan?\n\n"
    "Best,\nSam"
)
ORIGINAL_SUBJECT = "SOC 2 readiness at Ledgerline"


# ----------------------------------------------------------------------------- fixtures and helpers


def context_of(prompt: str) -> dict:
    return json.loads(re.search(r"CONTEXT \(JSON\):\n(.*)\n\nWrite the email", prompt, re.S).group(1))


def good_draft(subject=ORIGINAL_SUBJECT, body=ORIGINAL_BODY, cite=None):
    def responder(prompt):
        labels = list(context_of(prompt)["evidence"])
        return {"subject": subject, "body": body, "claims": [], "cited_evidence": cite if cite is not None else labels[:2],
                "personalization_basis": "Hiring a GRC analyst (E1).", "uncertainties": []}
    return responder


class FakeSender:
    provider = "fake-smtp"
    from_email = "growth@sprinto.example"

    def __init__(self, *results: SendResult):
        self.results = list(results) or [SendResult(True, "<msg-1@sprinto.example>", None)]
        self.sent: list[dict] = []

    def send(self, *, to_email, to_name, subject, body, reply_to=None, headers=None, attachments=None):
        mail = {"to": to_email, "name": to_name, "subject": subject, "body": body}
        # Reply-agent extras are recorded only when used, so plain sends compare as before.
        mail.update({k: v for k, v in (("reply_to", reply_to), ("headers", headers),
                                        ("attachments", attachments)) if v})
        self.sent.append(mail)
        return self.results[min(len(self.sent), len(self.results)) - 1]


@pytest.fixture(autouse=True)
def _wire():
    # Default: no Hunter.io, whatever backend/.env holds.
    app.dependency_overrides[get_hunter_client_factory] = lambda: (lambda: None)
    settings = get_settings()
    saved = settings.outreach_send_mode, settings.outreach_test_recipients
    # The original Part 8 tests exercise sending to the prospect; test-only mode has its own tests below.
    settings.outreach_send_mode, settings.outreach_test_recipients = "prospect", "team@sprinto.example"
    yield
    settings.outreach_send_mode, settings.outreach_test_recipients = saved
    for dep in (get_llm_provider_factory, get_sender_factory, get_hunter_client_factory):
        app.dependency_overrides.pop(dep, None)


def use_ai(provider):
    app.dependency_overrides[get_llm_provider_factory] = lambda: (lambda: provider)
    return provider


def use_sender(sender):
    app.dependency_overrides[get_sender_factory] = lambda: (lambda: sender)
    return sender


def make_company(db, *, icp="qualified", email="dana@ledgerline.example", email_status="verified",
                 select=True, name="Ledgerline", domain="ledgerline.example"):
    c = Company(name=name, website_url=f"https://{domain}", domain=domain, industry="Fintech")
    db.add(c)
    db.flush()
    ev_job = Evidence(company_id=c.id, source_url=f"https://{domain}/careers/grc-analyst", category="hiring",
                      excerpt="We are hiring a GRC Analyst to lead our SOC 2 Type II readiness.")
    ev_person = Evidence(company_id=c.id, source_url=f"https://{domain}/team", category="people",
                         excerpt="Dana Reyes — Head of Security, owns security and compliance.")
    db.add_all([ev_job, ev_person])
    db.flush()
    a = IcpAssessment(company_id=c.id, qualification_status=icp, icp_score=82, explanation="Series B fintech SaaS.",
                      assessed_by="ai_agent", confidence="high")
    a.evidence = [ev_job]
    contact = Contact(company_id=c.id, person_key="dana reyes", full_name="Dana Reyes", job_title="Head of Security",
                      email=email, email_verification_status=email_status, recommendation="recommended", rank=1)
    contact.evidence = [ev_person]
    db.add_all([a, contact])
    db.flush()
    if select:
        db.add(HumanDecision(company_id=c.id, decision_type="approve_contact", reviewer="Growth Lead",
                             contact_id=contact.id, contact_status="approved"))
    db.commit()
    return str(c.id), str(contact.id)


def generate(client, cid, provider=None, expect=202):
    if provider is not None:
        use_ai(provider)
    r = client.post(f"/api/v1/companies/{cid}/outreach/drafts/generate", json={})
    assert r.status_code == expect, r.text
    return r.json()


def new_draft(client, db, **kw) -> dict:
    cid, _ = make_company(db, **kw)
    generate(client, cid, FakeProvider(good_draft()))
    run = client.get(f"/api/v1/companies/{cid}/outreach/drafting").json()
    assert run["status"] == "completed", run
    return client.get(f"/api/v1/outreach/drafts/{run['result_id']}").json()


def save(client, d, subject, body, base="current", expect=201):
    base_id = d["current"]["version_id"] if base == "current" else base
    r = client.post(f"/api/v1/outreach/drafts/{d['id']}/versions",
                    json={"subject": subject, "body": body, "base_version_id": base_id})
    assert r.status_code == expect, r.text
    return r.json()


def approve(client, d, version_id="current"):
    vid = d["current"]["version_id"] if version_id == "current" else version_id
    r = client.post(f"/api/v1/outreach/drafts/{d['id']}/approve", json={"version_id": vid})
    assert r.status_code == 200, r.text
    return r.json()


def send(client, d, *, confirm=True, version_id="approved"):
    vid = d["approved_version_id"] if version_id == "approved" else version_id
    return client.post(f"/api/v1/outreach/drafts/{d['id']}/send", json={"version_id": vid, "confirm": confirm})


# ----------------------------------------------------------------------------- drafting


def test_generated_draft_appears_in_queue_with_immutable_original(client, db):
    provider = FakeProvider(good_draft())
    cid, contact_id = make_company(db)
    run = generate(client, cid, provider)
    assert run["workflow_name"] == "outreach_drafting"

    queue = client.get("/api/v1/outreach/drafts").json()
    assert queue["total"] == 1 and queue["counts"]["awaiting_review"] == 1
    item = queue["items"][0]
    assert item["company_name"] == "Ledgerline" and item["contact_name"] == "Dana Reyes"
    assert item["contact_title"] == "Head of Security" and item["recipient_email"] == "dana@ledgerline.example"
    assert item["subject"] == ORIGINAL_SUBJECT and item["disagreement_score"] is None
    assert item["status"] == "awaiting_review"

    d = client.get(f"/api/v1/outreach/drafts/{item['id']}").json()
    assert d["original"]["body"] == ORIGINAL_BODY and d["original"]["prompt_version"] == "outreach-draft-v5"
    assert d["current"]["version_number"] == 0 and d["versions"] == []
    cited = d["generation_details"]["cited_evidence"]
    assert cited and all(c["evidence_id"] and c["source_url"].startswith("https://") for c in cited)
    assert [e["event_type"] for e in d["events"]] == ["generated"]

    # The prompt carried the stored evidence and the selected person, nothing invented.
    ctx = context_of(provider.calls[0])
    assert ctx["recipient"]["full_name"] == "Dana Reyes"
    excerpts = [e["excerpt"] for e in ctx["evidence"].values()]
    assert any("GRC Analyst" in x for x in excerpts) and any("Head of Security" in x for x in excerpts)


def test_drafting_requires_qualification_selection_and_ai(client, db):
    not_qualified, _ = make_company(db, icp="not_qualified", domain="nq.example", name="NQ")
    r = generate(client, not_qualified, FakeProvider(good_draft()), expect=409)
    assert r["error"]["code"] == "qualification_required"

    unselected, _ = make_company(db, select=False, domain="us.example", name="US")
    r = generate(client, unselected, expect=409)
    assert r["error"]["code"] == "contact_selection_required"

    ok, _ = make_company(db, domain="ok.example", name="OK")

    def no_key():
        raise AINotConfiguredError("Set GEMINI_API_KEY.")

    app.dependency_overrides[get_llm_provider_factory] = lambda: no_key
    r = generate(client, ok, expect=503)
    assert r["error"]["code"] == "ai_not_configured"
    assert client.get(f"/api/v1/companies/{ok}/outreach/drafting").json() is None  # no run was created
    assert client.get("/api/v1/outreach/drafts").json()["total"] == 0


@pytest.mark.parametrize("bad", [
    good_draft(body=ORIGINAL_BODY.replace("Dana", "[First Name]")),
    good_draft(cite=["E99"]),
    good_draft(body=ORIGINAL_BODY + "\n\nSee https://made-up.example/case-study"),
    lambda _p: "not json at all",
])
def test_unusable_model_output_is_never_stored(client, db, bad):
    cid, _ = make_company(db)
    provider = FakeProvider(bad)
    generate(client, cid, provider)
    run = client.get(f"/api/v1/companies/{cid}/outreach/drafting").json()
    assert run["status"] == "failed" and run["result_id"] is None
    assert "validation" in run["error_details"] or "could not be used" in run["error_details"]
    assert len(provider.calls) == 2  # one retry, then give up
    assert client.get("/api/v1/outreach/drafts").json()["total"] == 0


def test_model_retry_then_success_and_provider_failure(client, db):
    cid, _ = make_company(db)
    generate(client, cid, FakeProvider(good_draft(cite=["E42"]), good_draft()))
    assert client.get(f"/api/v1/companies/{cid}/outreach/drafting").json()["status"] == "completed"

    cid2, _ = make_company(db, domain="down.example", name="Down")
    generate(client, cid2, FakeProvider(failing(LLMUnavailableError("timeout"))))
    run = client.get(f"/api/v1/companies/{cid2}/outreach/drafting").json()
    assert run["status"] == "failed" and "unavailable" in run["error_details"]
    assert client.get("/api/v1/outreach/drafts").json()["total"] == 1


# ----------------------------------------------------------------------------- queue and workspace


def test_queue_filters_and_search(client, db):
    a = new_draft(client, db)
    new_draft(client, db, domain="brightwire.example", name="Brightwire")
    client.post(f"/api/v1/outreach/drafts/{a['id']}/start-review", json={})
    assert client.get("/api/v1/outreach/drafts", params={"status": "in_review"}).json()["total"] == 1
    assert client.get("/api/v1/outreach/drafts", params={"status": "awaiting_review"}).json()["total"] == 1
    assert client.get("/api/v1/outreach/drafts", params={"q": "bright"}).json()["total"] == 1
    assert client.get("/api/v1/outreach/drafts", params={"q": "dana"}).json()["total"] == 2
    assert client.get("/api/v1/outreach/drafts", params={"q": "nobody"}).json()["total"] == 0
    assert client.get("/api/v1/outreach/drafts", params={"status": "bogus"}).status_code == 422


def test_editing_keeps_original_and_scores_each_version(client, db):
    d = new_draft(client, db)
    edited_body = ORIGINAL_BODY.replace("Would a 20-minute call next week be useful to compare notes on your "
                                        "audit plan?", "Open to a quick chat?")
    d = save(client, d, ORIGINAL_SUBJECT, edited_body)
    assert d["status"] == "edited" and d["original"]["body"] == ORIGINAL_BODY
    assert d["current"]["version_number"] == 1 and d["current"]["body"] == edited_body
    sc = d["latest_score"]
    assert sc["methodology_version"] == scoring.METHODOLOGY_VERSION
    assert sc["weights"] == scoring.DEFAULT_WEIGHTS
    keys = [p["key"] for p in sc["breakdown"]["parameters"]]
    assert keys == ["magnitude", "change_count", "semantic", "structural", "subject"]
    total = sum(p["contribution"] for p in sc["breakdown"]["parameters"])
    assert abs(total - sc["score"]) <= 1  # the breakdown adds up to the score
    cta_check = next(c for c in sc["breakdown"]["parameters"][2]["details"]["checks"] if c["key"] == "cta")
    assert cta_check["fired"]

    d = save(client, d, "Quick question, Dana", edited_body)  # subject-only edit on top
    assert [v["version_number"] for v in d["versions"]] == [1, 2]
    assert d["versions"][0]["score"]["score"] == sc["score"]  # earlier score untouched
    subj = next(p for p in d["latest_score"]["breakdown"]["parameters"] if p["key"] == "subject")
    assert subj["value"] > 50
    assert client.get("/api/v1/outreach/drafts").json()["items"][0]["disagreement_score"] == d["latest_score"]["score"]


def test_original_and_history_are_immutable_in_the_database(client, db):
    d = new_draft(client, db)
    d = save(client, d, ORIGINAL_SUBJECT, ORIGINAL_BODY + "\n\nP.S. Congrats on the launch.")
    for stmt in (f"UPDATE outreach_drafts SET original_body = 'x' WHERE id = '{d['id']}'",
                 f"DELETE FROM outreach_drafts WHERE id = '{d['id']}'",
                 f"UPDATE outreach_draft_versions SET body = 'x' WHERE draft_id = '{d['id']}'",
                 f"UPDATE disagreement_scores SET score = 0 WHERE draft_id = '{d['id']}'",
                 f"DELETE FROM outreach_events WHERE draft_id = '{d['id']}'"):
        with pytest.raises(DBAPIError):
            db.execute(text(stmt))
        db.rollback()
    db.execute(text(f"UPDATE outreach_drafts SET status = 'in_review' WHERE id = '{d['id']}'"))  # status may change
    db.rollback()


def test_stale_and_empty_edits_are_rejected(client, db):
    d = new_draft(client, db)
    first = save(client, d, ORIGINAL_SUBJECT, ORIGINAL_BODY + "\n\nP.S. one")
    r = save(client, d, ORIGINAL_SUBJECT, ORIGINAL_BODY + "\n\nP.S. two", base=None, expect=409)
    assert r["error"]["code"] == "stale_version"
    r = save(client, first, ORIGINAL_SUBJECT, ORIGINAL_BODY + "\n\nP.S. one", expect=422)
    assert r["error"]["code"] == "no_changes"


def test_comparison_uses_actual_text_differences(client, db):
    d = new_draft(client, db)
    assert client.get(f"/api/v1/outreach/drafts/{d['id']}/compare").status_code == 409  # nothing to compare yet
    edited = (
        "Hi Dana,\n\n"
        "Congrats on the Series B. Teams at your stage often lose months to evidence collection before the "
        "first audit.\n\n"
        "Would a 20-minute call next week be useful to compare notes on your audit plan?\n\n"
        "Best,\nSam"
    )
    d = save(client, d, "SOC 2 at Ledgerline", edited)
    c = client.get(f"/api/v1/outreach/drafts/{d['id']}/compare").json()
    ops = {o["op"] for o in c["body_diff"]}
    assert {"equal", "replace", "delete"} <= ops
    # Rebuilding each side from the opcodes gives back the exact texts.
    assert "".join(o["a"] for o in c["body_diff"]) == ORIGINAL_BODY
    assert "".join(o["b"] for o in c["body_diff"]) == edited
    assert "".join(o["b"] for o in c["subject_diff"]) == "SOC 2 at Ledgerline"
    assert {"from": "weeks", "to": "months"} in c["replaced_phrases"]
    kinds = {s["kind"] for s in c["sentences"]}
    assert {"unchanged", "modified", "removed"} <= kinds or {"unchanged", "rewritten", "removed"} <= kinds
    removed = [s["original"] for s in c["sentences"] if s["kind"] == "removed"]
    assert any(s.startswith("Sprinto automates") for s in removed)
    assert c["change_counts"]["words_removed"] > 0 and c["score"]["score"] > 0
    pitch = c["score"]["breakdown"]["parameters"][2]["details"]["pitch"]
    assert pitch == "removed"


# ----------------------------------------------------------------------------- approval and sending


def test_approve_send_and_history(client, db):
    sender = use_sender(FakeSender())
    d = new_draft(client, db)
    client.post(f"/api/v1/outreach/drafts/{d['id']}/start-review", json={})
    d = save(client, client.get(f"/api/v1/outreach/drafts/{d['id']}").json(), "Quick question", ORIGINAL_BODY)
    d = approve(client, d)
    assert d["status"] == "ready_to_send" and d["approved_version_number"] == 1

    assert send(client, d, confirm=False).json()["error"]["code"] == "send_blocked"
    assert send(client, d, version_id=None).json()["error"]["code"] == "stale_version"
    assert sender.sent == []

    r = send(client, d)
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["status"] == "sent" and d["actions"] == []
    assert sender.sent == [{"to": "dana@ledgerline.example", "name": "Dana Reyes", "subject": "Quick question",
                            "body": ORIGINAL_BODY}]
    (row,) = d["sends"]
    assert row["status"] == "sent" and row["subject"] == "Quick question" and row["message_id"]
    assert [e["event_type"] for e in d["events"]] == [
        "generated", "review_started", "edited", "scored", "approved", "send_attempted", "sent"]
    assert send(client, d).json()["error"]["code"] == "invalid_transition"  # never twice
    assert len(sender.sent) == 1


def test_editing_after_approval_withdraws_it(client, db):
    d = approve(client, new_draft(client, db), version_id=None)  # approve the untouched original
    assert d["status"] == "ready_to_send" and d["approved_version_number"] == 0
    d = save(client, d, ORIGINAL_SUBJECT, ORIGINAL_BODY + "\n\nP.S. Saw the launch.")
    assert d["status"] == "edited" and d["approved_version_id"] is None and "send" not in d["actions"]


def test_send_failure_is_recorded_and_can_be_retried(client, db):
    sender = use_sender(FakeSender(SendResult(False, None, "Could not reach the mail server (TimeoutError)."),
                                   SendResult(True, "<ok@x>", None)))
    d = approve(client, new_draft(client, db), version_id=None)
    d = send(client, d).json()
    assert d["status"] == "failed" and d["sends"][0]["error"].startswith("Could not reach")
    d = send(client, d).json()
    assert d["status"] == "sent" and [s["status"] for s in d["sends"]] == ["failed", "sent"]
    assert len(sender.sent) == 2


def test_send_without_smtp_configuration_sends_nothing(client, db):
    d = approve(client, new_draft(client, db), version_id=None)
    r = send(client, d)  # the real factory: backend/.env has no SMTP_HOST in tests
    assert r.status_code == 503 and r.json()["error"]["code"] == "sending_not_configured"
    d = client.get(f"/api/v1/outreach/drafts/{d['id']}").json()
    assert d["status"] == "ready_to_send" and d["sends"] == []
    assert "send_attempted" not in [e["event_type"] for e in d["events"]]


@pytest.mark.parametrize("email,status", [(None, None), ("dana@ledgerline.example", "invalid")])
def test_missing_or_invalid_address_blocks_sending(client, db, email, status):
    sender = use_sender(FakeSender())
    d = approve(client, new_draft(client, db, email=email, email_status=status), version_id=None)
    r = send(client, d)
    assert r.status_code == 409 and r.json()["error"]["code"] == "send_blocked"
    assert sender.sent == []


def test_reject_and_reopen(client, db):
    d = new_draft(client, db)
    assert client.post(f"/api/v1/outreach/drafts/{d['id']}/reject", json={"reason": ""}).status_code == 422
    d = client.post(f"/api/v1/outreach/drafts/{d['id']}/reject", json={"reason": "Wrong angle"}).json()
    assert d["status"] == "rejected" and d["actions"] == ["reopen"]
    assert save(client, d, "x", "y", expect=409)["error"]["code"] == "invalid_transition"
    d = client.post(f"/api/v1/outreach/drafts/{d['id']}/reopen", json={}).json()
    assert d["status"] == "in_review"
    assert client.get("/api/v1/outreach/overview").json()["counts"]["in_review"] == 1


def test_changed_weights_never_rewrite_historical_scores(client, db):
    settings = get_settings()
    d = new_draft(client, db)
    d = save(client, d, "Quick question", ORIGINAL_BODY)
    old = d["latest_score"]
    saved = settings.outreach_weight_subject
    settings.outreach_weight_subject = 0.9
    try:
        d = save(client, d, "Quick question for Dana", ORIGINAL_BODY)
    finally:
        settings.outreach_weight_subject = saved
    assert d["versions"][0]["score"] == old
    assert d["latest_score"]["weights"]["subject"] == 0.9
    assert client.get("/api/v1/outreach/config").json()["methodology"]["weights"]["subject"] == saved


# ----------------------------------------------------------------------------- scoring engine


def body_score(edited, subject=ORIGINAL_SUBJECT, **kw):
    return scoring.score(ORIGINAL_SUBJECT, ORIGINAL_BODY, subject, edited, **kw)


def test_score_scale_matches_amount_of_intervention():
    assert body_score(ORIGINAL_BODY).score == 0
    typo = body_score(ORIGINAL_BODY.replace("lose weeks", "lose many weeks"))
    sentence = body_score(ORIGINAL_BODY.replace(
        "Teams at your stage often lose weeks to evidence collection before the first audit.",
        "Most Series B fintechs hit their first security questionnaire long before they plan for it."))
    rewrite = body_score("Hey Dana — congrats on the Series B. Enterprise buyers will start sending security "
                         "questionnaires soon; happy to share how similar teams scoped SOC 2 if useful. Cheers, Sam",
                         subject="Congrats on the Series B")
    assert 0 < typo.score <= 20 and typo.level["key"] == "light"
    assert typo.score < sentence.score < rewrite.score
    assert rewrite.score >= 60
    assert rewrite.breakdown["interpretation"].startswith("The disagreement score measures")


def test_parameters_are_independent_and_explained():
    subject_only = scoring.score(ORIGINAL_SUBJECT, ORIGINAL_BODY, "Different subject entirely", ORIGINAL_BODY)
    params = {p["key"]: p for p in subject_only.breakdown["parameters"]}
    assert params["subject"]["value"] == 100 and params["magnitude"]["value"] == 0
    assert params["semantic"]["value"] == 0 and params["structural"]["value"] == 0
    assert params["change_count"]["details"]["subject_changes"] >= 1
    assert all(p["method"] for p in params.values())

    reordered = ORIGINAL_BODY.replace(
        "Sprinto automates evidence collection and control monitoring, so audits take weeks instead of months.\n\n"
        "Would a 20-minute call next week be useful to compare notes on your audit plan?",
        "Would a 20-minute call next week be useful to compare notes on your audit plan?\n\n"
        "Sprinto automates evidence collection and control monitoring, so audits take weeks instead of months.")
    r = body_score(reordered)
    structural = next(p for p in r.breakdown["parameters"] if p["key"] == "structural")
    assert structural["details"]["order_changed"] and structural["value"] >= 20


def test_weights_are_configurable_and_validated():
    edited = ORIGINAL_BODY.replace("weeks", "months")
    base = body_score(edited, subject="New subject")
    heavy_subject = body_score(edited, subject="New subject", weights={"subject": 5.0})
    assert heavy_subject.score > base.score and heavy_subject.weights["subject"] == 5.0
    with pytest.raises(ValueError):
        scoring.validate_weights({"tone": 1.0})
    with pytest.raises(ValueError):
        scoring.validate_weights({k: 0 for k in scoring.DEFAULT_WEIGHTS})


# ----------------------------------------------------------------------------- Hunter.io feeds the recipient


def use_hunter(fake):
    app.dependency_overrides[get_hunter_client_factory] = lambda: fake.factory()
    return fake


def finder(email, provenance="found"):
    return [(200, {"data": {"email": email, "score": 92, "provenance": provenance,
                            "verification": {"date": "2026-11-01", "status": "valid"}, "sources": []}})]


def test_drafting_finds_and_verifies_the_recipient_email_with_hunter(client, db):
    fake = use_hunter(FakeHunter(email_finder=finder("dana.reyes@ledgerline.example"),
                                 email_verifier=verifier("valid", 96)))
    d = new_draft(client, db, email=None, email_status="unavailable")
    assert fake.ops() == ["email_finder", "email_verifier"]
    assert d["recipient"]["email"] == "dana.reyes@ledgerline.example"
    assert d["recipient"]["email_status"] == "verified"  # the verifier's own result, not the finder's
    lookup = d["generation_details"]["email_lookup"]
    assert [s["operation"] for s in lookup["steps"]] == ["email_finder", "email_verifier"]
    assert lookup["steps"][1]["provider_status"] == "valid"


def test_existing_address_is_only_verified_and_the_provider_status_is_kept(client, db):
    fake = use_hunter(FakeHunter(email_verifier=verifier("accept_all", 70)))
    d = new_draft(client, db, email="dana@ledgerline.example", email_status="not_checked")
    assert fake.ops() == ["email_verifier"]
    assert d["recipient"]["email"] == "dana@ledgerline.example"
    assert d["recipient"]["email_status"] == "accept_all"


def test_guessed_hunter_address_is_not_used_as_recipient(client, db):
    use_hunter(FakeHunter(email_finder=finder("dana@ledgerline.example", provenance="inferred")))
    d = new_draft(client, db, email=None, email_status="unavailable")
    assert d["recipient"]["email"] is None
    assert d["generation_details"]["email_lookup"]["steps"][0]["outcome"] == "not_found"


def test_hunter_failure_is_recorded_and_does_not_block_the_draft(client, db):
    use_hunter(FakeHunter(email_finder=[(429, {"errors": [{"id": "too_many_requests"}]})]))
    d = new_draft(client, db, email=None, email_status="unavailable")
    assert d["recipient"]["email"] is None
    step = d["generation_details"]["email_lookup"]["steps"][-1]
    assert step["outcome"] == "failed" and "did not complete" in step["note"]


def test_without_hunter_the_lookup_is_recorded_as_not_configured(client, db):
    d = new_draft(client, db)
    lookup = d["generation_details"]["email_lookup"]
    assert lookup["configured"] is False and "HUNTER_API_KEY" in lookup["note"]


# ----------------------------------------------------------------------------- compose: test sends, quality, insights

from app.outreach import insights as insights_mod  # noqa: E402
from app.outreach.sender import ResendSender  # noqa: E402

TEST_TO = "team@sprinto.example"


def send_test(client, d, *, subject=None, body=None, to=TEST_TO, expect=200):
    r = client.post(f"/api/v1/outreach/drafts/{d['id']}/send-test", json={
        "subject": subject if subject is not None else d["current"]["subject"],
        "body": body if body is not None else d["current"]["body"],
        "base_version_id": d["current"]["version_id"], "to": to, "confirm": True})
    assert r.status_code == expect, r.text
    return r.json()


@pytest.fixture()
def test_only():
    settings = get_settings()
    settings.outreach_send_mode = "test_only"
    yield settings


def test_send_test_as_written_goes_only_to_the_test_address_and_is_scored(client, db, test_only):
    d = new_draft(client, db)
    sender = use_sender(FakeSender())
    d = send_test(client, d)
    assert [m["to"] for m in sender.sent] == [TEST_TO]  # never dana@ledgerline.example
    assert d["status"] == "sent" and d["versions"] == [] and d["approved_version_id"] is None
    assert d["sends"][0]["is_test"] is True and d["sends"][0]["to_email"] == TEST_TO
    q = d["quality_scores"][0]
    assert q["status"] == "scored" and q["score"] == 100 and q["rubric_version"] == "quality-v2"
    assert [c["key"] for c in q["criteria"]] == ["magnitude", "changes"]
    assert all(c["points"] == c["max_points"] == 50 for c in q["criteria"])
    types = [e["event_type"] for e in d["events"]]
    assert types[-3:] == ["approved", "send_attempted", "sent"]


def test_edited_text_is_saved_scored_and_sent(client, db, test_only):
    d = new_draft(client, db)
    sender = use_sender(FakeSender())
    edited = ORIGINAL_BODY.replace("Would a 20-minute call", "Would a quick 15-minute call")
    d = send_test(client, d, body=edited)
    assert sender.sent[0]["body"] == edited
    assert len(d["versions"]) == 1 and d["versions"][0]["score"]["score"] > 0
    assert d["approved_version_id"] == d["versions"][0]["id"] and d["status"] == "sent"
    row = client.get("/api/v1/outreach/insights").json()["emails"][0]
    assert row["what_you_did"] == "Edited, then sent" and row["disagreement"] == d["versions"][0]["score"]["score"]


def test_only_test_addresses_are_accepted(client, db, test_only):
    d = new_draft(client, db)
    sender = use_sender(FakeSender())
    r = client.post(f"/api/v1/outreach/drafts/{d['id']}/send-test", json={
        "subject": d["current"]["subject"], "body": d["current"]["body"], "base_version_id": None,
        "to": "dana@ledgerline.example", "confirm": True})
    assert r.status_code == 422 and r.json()["error"]["code"] == "not_a_test_address"
    assert sender.sent == [] and client.get(f"/api/v1/outreach/drafts/{d['id']}").json()["sends"] == []


def test_test_only_mode_blocks_sending_to_the_prospect(client, db, test_only):
    d = new_draft(client, db)
    d = approve(client, d, version_id=None)
    sender = use_sender(FakeSender())
    r = send(client, d)
    assert r.status_code == 409 and r.json()["error"]["details"]["mode"] == "test_only"
    assert sender.sent == []


def test_quality_score_drops_with_bigger_and_more_changes(client, db, test_only):
    use_sender(FakeSender())
    small = ORIGINAL_BODY.replace("20-minute", "15-minute")
    big = ("Hi Dana,\n\nQuick one: is SOC 2 on your roadmap this year?\n\nSprinto helps teams get audit-ready. "
           "Open to a chat?\n\nSam")
    scores = []
    for i, body in enumerate([ORIGINAL_BODY, small, big]):
        d = new_draft(client, db, name=f"Q{i}", domain=f"q{i}.example")
        d = send_test(client, d, body=body)
        scores.append(d["quality_scores"][0])
    assert scores[0]["score"] == 100 > scores[1]["score"] > scores[2]["score"]
    changes = next(c for c in scores[1]["criteria"] if c["key"] == "changes")
    assert changes["details"]["total"] == 1 and "positive sign" in changes["reason"]
    mag = next(c for c in scores[2]["criteria"] if c["key"] == "magnitude")
    assert "penalty" in mag["reason"]


def test_quality_weights_are_stored_and_never_rewrite_old_scores(client, db, test_only):
    settings = get_settings()
    use_sender(FakeSender())
    d = new_draft(client, db)
    d = send_test(client, d, body=ORIGINAL_BODY.replace("20-minute", "15-minute"))
    old = d["quality_scores"][0]
    saved = settings.outreach_quality_weight_changes
    settings.outreach_quality_weight_changes = 3.0
    try:
        d2 = new_draft(client, db, name="W", domain="w.example")
        d2 = send_test(client, d2, body=ORIGINAL_BODY.replace("20-minute", "15-minute"))
    finally:
        settings.outreach_quality_weight_changes = saved
    assert client.get(f"/api/v1/outreach/drafts/{d['id']}").json()["quality_scores"][0] == old
    weights = {c["key"]: c["weight"] for c in d2["quality_scores"][0]["criteria"]}
    assert weights == {"magnitude": 0.1429, "changes": 0.8571}


def test_failed_test_send_is_recorded_and_can_be_retried(client, db, test_only):
    d = new_draft(client, db)
    sender = use_sender(FakeSender(SendResult(False, None, "Resend did not send the email: invalid from"),
                                   SendResult(True, "re_123", None)))
    d = send_test(client, d)
    assert d["status"] == "failed" and d["quality_scores"] == []
    d = send_test(client, d)
    assert d["status"] == "sent" and len(sender.sent) == 2 and len(d["quality_scores"]) == 1


def test_weekly_disagreement_needs_three_emails_per_kind_of_person(client, db, test_only):
    use_sender(FakeSender())
    for i in range(2):
        d = new_draft(client, db, name=f"Co{i}", domain=f"co{i}.example")
        send_test(client, d)
    weekly = client.get("/api/v1/outreach/insights").json()["weekly"]
    assert weekly[0]["persona"] == "Security or compliance lead"
    assert weekly[0]["emails"] == 2 and weekly[0]["disagreement"] is None and weekly[0]["needs"] == 1
    d = new_draft(client, db, name="Co9", domain="co9.example")
    client.post(f"/api/v1/outreach/drafts/{d['id']}/reject", json={"reason": "Too generic."})
    ins = client.get("/api/v1/outreach/insights").json()
    row = ins["weekly"][0]
    assert row["emails"] == 3 and row["rejected"] == 1 and row["disagreement"] == pytest.approx(33.3)
    assert [e["number"] for e in ins["emails"]] == [2, 1] and ins["best_score"] is not None


def test_next_draft_learns_from_past_edits_and_follows_instructions(client, db, test_only):
    d = new_draft(client, db)
    use_sender(FakeSender())
    shorter = "Hi Dana,\n\nSaw the GRC analyst role. Sprinto automates SOC 2 evidence collection.\n\n" \
              "Worth a 15-minute call next week to compare notes on your audit plan and what slows it down?\n\nSam"
    send_test(client, d, body=shorter)
    cid, _ = make_company(db, name="Northwind", domain="northwind.example")
    provider = FakeProvider(good_draft())
    use_ai(provider)
    r = client.post(f"/api/v1/companies/{cid}/outreach/drafts/generate", json={"instructions": "Shorter and friendlier"})
    assert r.status_code == 202, r.text
    ctx = context_of(provider.calls[0])
    assert ctx["reviewer_instructions"] == "Shorter and friendlier"
    assert ctx["learnings"][0]["decision"] == "edited"
    assert ctx["learnings"][0]["sent_body"] == shorter
    run = client.get(f"/api/v1/companies/{cid}/outreach/drafting").json()
    new = client.get(f"/api/v1/outreach/drafts/{run['result_id']}").json()
    assert new["original"]["instructions"] == "Shorter and friendlier"
    assert new["generation_details"]["past_decisions_used"][0]["company"] == "Ledgerline"


def test_instructions_are_part_of_the_immutable_original(client, db):
    d = new_draft(client, db)
    with pytest.raises(DBAPIError):
        db.execute(text("UPDATE outreach_drafts SET instructions = 'x' WHERE id = :id"), {"id": d["id"]})
    db.rollback()


@pytest.mark.parametrize("title,email,expected", [
    ("Co-founder & CEO", "maya@x.io", "CEO or founder"),
    ("Head of Security", "dana@x.io", "Security or compliance lead"),
    ("VP Engineering", "li@x.io", "Engineering or IT lead"),
    ("CFO", "al@x.io", "Operations or finance lead"),
    ("Founder", "hello@x.io", "Team inbox"),
    (None, "sam@x.io", "Other"),
])
def test_persona_rules(title, email, expected):
    assert insights_mod.persona(title, email) == expected


def test_resend_sender_success_and_error_are_reported_as_returned():
    import httpx
    seen = []

    def handler(request):
        seen.append(request)
        if json.loads(request.content)["to"] == ["ok@sprinto.example"]:
            return httpx.Response(200, json={"id": "49a3999c"})
        return httpx.Response(403, json={"statusCode": 403, "name": "validation_error",
                                         "message": "You can only send testing emails to your own email address."})
    settings = get_settings().model_copy(update={"resend_api_key": "re_test_not_real"})
    sender = ResendSender(settings, transport=httpx.MockTransport(handler))
    ok = sender.send(to_email="ok@sprinto.example", to_name="Team", subject="Hi", body="Body")
    assert ok.ok and ok.message_id == "49a3999c"
    assert seen[0].headers["authorization"] == "Bearer re_test_not_real" and seen[0].headers["idempotency-key"]
    payload = json.loads(seen[0].content)
    assert payload["text"] == "Body" and payload["from"].endswith("<onboarding@resend.dev>")
    bad = sender.send(to_email="other@sprinto.example", to_name="Team", subject="Hi", body="Body")
    assert not bad.ok and "only send testing emails" in bad.error and "re_test" not in bad.error


# ----------------------------------------------------------------------------- hand-written test drafts

from app.outreach.test_drafts import TEST_CONTACT_NAME, create_test_drafts  # noqa: E402


def test_test_drafts_are_labelled_editable_and_kept_out_of_gemini_stats(client, db, test_only):
    make_company(db, name="Linear", domain="linear.example", select=False, icp="needs_review")
    [(_name, draft_id)] = create_test_drafts(db, ["Linear"])
    d = client.get(f"/api/v1/outreach/drafts/{draft_id}").json()
    assert d["original"]["provider"] == "test" and d["recipient"]["name"] == TEST_CONTACT_NAME
    assert d["recipient"]["email"] == TEST_TO
    # Listed for composing even though the company is not qualified, and flagged as a test.
    [item] = [e for e in client.get("/api/v1/outreach/eligible").json() if e["company_name"] == "Linear"]
    assert item["is_test"] is True and item["latest_draft_id"] == draft_id
    # The placeholder recipient is not a discovered person.
    contacts = client.get("/api/v1/contacts/overview").json()
    assert TEST_CONTACT_NAME not in str(contacts)
    # Edited and sent as a test: scored, but not counted as disagreement with Gemini or used for learning.
    use_sender(FakeSender())
    sent = send_test(client, d, body=d["current"]["body"] + "\n\nP.S. Edited by me.")
    assert sent["quality_scores"][0]["status"] == "scored"
    ins = client.get("/api/v1/outreach/insights").json()
    assert ins["weekly"] == [] and ins["emails"] == []
    from app.models import OutreachLearning
    assert db.query(OutreachLearning).count() == 0  # a test draft never feeds the feedback loop


def test_each_score_keeps_before_changes_and_after(client, db, test_only):
    d = new_draft(client, db)
    use_sender(FakeSender())
    edited = d["current"]["body"].replace("Hi Dana,", "Hello Dana,")
    sent = send_test(client, d, subject="A sharper subject", body=edited)
    cmp = sent["quality_scores"][0]["comparison"]
    assert cmp["before"] == {"subject": d["original"]["subject"], "body": d["original"]["body"]}
    assert cmp["after"] == {"subject": "A sharper subject", "body": edited}
    body_ops = [op for op in cmp["changes"]["body"] if op["op"] != "equal"]
    assert body_ops == [{"op": "replace", "a": "Hi", "b": "Hello"}]
    # The ops rebuild both texts exactly, so the snapshot is a faithful record of the edit.
    assert "".join(op["a"] for op in cmp["changes"]["body"]) == d["original"]["body"]
    assert "".join(op["b"] for op in cmp["changes"]["body"]) == edited
    assert cmp["summary"]["unchanged"] is False and cmp["summary"]["changes"] >= 2
    # Frozen: the score row (and its snapshot) cannot be rewritten.
    with pytest.raises(Exception):
        db.execute(text("UPDATE email_quality_scores SET comparison = '{}'::jsonb"))
        db.flush()
    db.rollback()


def test_a_draft_gets_at_most_five_scored_review_rounds(client, db, test_only):
    d = new_draft(client, db)
    use_sender(FakeSender())
    body = d["current"]["body"]
    scores = []
    for i in range(5):
        body = body + f"\n\nEdit {i + 1}."
        d = send_test(client, d, body=body)
        scores.append(d["quality_scores"][-1]["score"])
        assert d["review_rounds"] == {"used": i + 1, "max": 5} and d["status"] == "sent"
    assert len(d["quality_scores"]) == 5
    # More and bigger edits each round: the score never goes up.
    assert scores == sorted(scores, reverse=True) and scores[0] < 100
    r = client.post(f"/api/v1/outreach/drafts/{d['id']}/send-test", json={
        "subject": d["current"]["subject"], "body": body + "\n\nOne more.",
        "base_version_id": d["current"]["version_id"], "to": TEST_TO, "confirm": True})
    assert r.status_code == 409 and r.json()["error"]["code"] == "review_limit_reached"
    assert len(client.get(f"/api/v1/outreach/drafts/{d['id']}").json()["sends"]) == 5
