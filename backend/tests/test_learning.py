"""Feedback loop: Act -> Signal -> Capture -> Store -> Retrieve -> Apply."""

from __future__ import annotations

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from app.models import Company
from app.outreach import learning
from tests.fakellm import FakeProvider
from tests.test_outreach import (  # noqa: F401  (fixtures are used by name)
    ORIGINAL_BODY,
    ORIGINAL_SUBJECT,
    FakeSender,
    _wire,
    context_of,
    good_draft,
    make_company,
    new_draft,
    send_test,
    test_only,
    use_ai,
    use_sender,
)

EDITED_BODY = (
    "Hi Dana,\n\n"
    "Congrats on the new GRC analyst role — SOC 2 is clearly on the roadmap.\n\n"
    "Sprinto automates evidence collection and control monitoring, so audits take weeks instead of months.\n\n"
    "Open to a 15-minute call on Thursday?\n\n"
    "Best,\nSam"
)


# ----------------------------------------------------------------------------- Capture (pure)


def test_capture_names_the_parts_that_changed():
    changes = {c["part"]: c for c in learning.capture(ORIGINAL_SUBJECT, ORIGINAL_BODY, "Quick SOC 2 question",
                                                      EDITED_BODY)}
    assert {"hook", "cta", "subject"} <= set(changes)
    assert "Congrats" in changes["hook"]["after"] and not changes["hook"]["after"].startswith("Hi")
    assert changes["cta"]["ask_changed"] is True  # 20-minute call -> 15-minute call
    assert changes["subject"]["before"] == ORIGINAL_SUBJECT


def test_capture_of_an_unchanged_email_is_empty():
    assert learning.capture(ORIGINAL_SUBJECT, ORIGINAL_BODY, ORIGINAL_SUBJECT, ORIGINAL_BODY) == []


def test_capture_flags_a_much_shorter_email():
    short = "Hi Dana,\n\nSprinto automates SOC 2 evidence collection.\n\nWorth a 15-minute call?\n\nBest,\nSam"
    parts = {c["part"]: c for c in learning.capture(ORIGINAL_SUBJECT, ORIGINAL_BODY, ORIGINAL_SUBJECT, short)}
    assert parts["length"]["change"] == "shortened"


# ----------------------------------------------------------------------------- Retrieve (pure)


ICP = {"industry": "fintech", "company_size": "51-200", "geographic_market": "us", "funding_stage": "series_a",
       "business_model": "b2b saas", "persona": "Security or compliance lead"}


@pytest.mark.xfail(raises=NotImplementedError, reason="relevance() is still to be written")
def test_relevance_is_between_zero_and_one_and_prefers_closer_icps():
    same = learning.relevance(ICP, dict(ICP))
    close = learning.relevance(ICP, {**ICP, "geographic_market": "eu"})
    far = learning.relevance(ICP, {k: "other" for k in ICP})
    assert 0 <= far < close <= same <= 1


@pytest.mark.xfail(raises=NotImplementedError, reason="relevance() is still to be written")
def test_relevance_copes_with_unknown_fields():
    unknown = {k: None for k in ICP}
    value = learning.relevance(ICP, unknown)
    assert 0 <= value <= 1
    assert learning.relevance(unknown, unknown) <= learning.relevance(ICP, dict(ICP))


# ----------------------------------------------------------------------------- Store


def test_a_test_send_stores_a_learning_with_the_captured_changes(client, db, test_only):
    d = new_draft(client, db)
    use_sender(FakeSender())
    send_test(client, d, body=EDITED_BODY)
    out = client.get("/api/v1/outreach/learnings").json()
    [row] = out["learnings"]
    assert row["decision"] == "edited" and row["company_name"] == "Ledgerline" and row["is_test"] is True
    assert 0 < row["delta_score"] <= 100
    assert row["icp"]["industry"] == "fintech" and row["icp"]["persona"]
    assert {"hook", "cta"} <= {c["part"] for c in row["changes"]}
    assert [s["key"] for s in out["stages"]] == ["act", "signal", "capture", "store", "retrieve", "apply"]


def test_sending_as_written_is_stored_as_a_zero_delta(client, db, test_only):
    d = new_draft(client, db)
    use_sender(FakeSender())
    send_test(client, d)
    [row] = client.get("/api/v1/outreach/learnings").json()["learnings"]
    assert row["decision"] == "sent_as_written" and row["delta_score"] == 0 and row["changes"] == []


def test_a_rejection_is_stored_with_its_reason(client, db):
    d = new_draft(client, db)
    client.post(f"/api/v1/outreach/drafts/{d['id']}/reject", json={"reason": "Too salesy for a CISO."})
    [row] = client.get("/api/v1/outreach/learnings").json()["learnings"]
    assert row["decision"] == "rejected" and row["delta_score"] == 100 and row["reason"] == "Too salesy for a CISO."


def test_learnings_are_append_only(client, db):
    d = new_draft(client, db)
    client.post(f"/api/v1/outreach/drafts/{d['id']}/reject", json={"reason": "No."})
    with pytest.raises(DBAPIError):
        db.execute(text("UPDATE outreach_learnings SET reason = 'changed'"))
    db.rollback()
    with pytest.raises(DBAPIError):
        db.execute(text("DELETE FROM outreach_learnings"))
    db.rollback()


# ----------------------------------------------------------------------------- Retrieve + Apply (end to end)


def _set_industry(db, name: str, industry: str) -> None:
    c = db.query(Company).filter_by(name=name).one()
    c.industry = industry
    db.commit()


def test_the_next_draft_gets_the_closest_icp_learning_first(client, db, test_only):
    use_sender(FakeSender())
    a = new_draft(client, db, name="Healthco", domain="healthco.example")
    _set_industry(db, "Healthco", "Healthcare")
    b = new_draft(client, db, name="Payline", domain="payline.example")  # Fintech, like the target
    send_test(client, a, body=EDITED_BODY)
    send_test(client, b, body=EDITED_BODY.replace("Thursday", "Friday"))

    cid, _ = make_company(db, name="Northwind", domain="northwind.example")  # Fintech
    provider = use_ai(FakeProvider(good_draft()))
    r = client.post(f"/api/v1/companies/{cid}/outreach/drafts/generate", json={})
    assert r.status_code == 202, r.text
    ctx = context_of(provider.calls[0])
    assert "industry" in ctx["learnings"][0]["same_icp_on"]
    assert "Friday" in ctx["learnings"][0]["sent_body"]  # Payline (same industry) ranks above Healthco
    assert all("Payline" not in str(x) and "Healthco" not in str(x) for x in ctx["learnings"])  # names left out

    run = client.get(f"/api/v1/companies/{cid}/outreach/drafting").json()
    used = client.get(f"/api/v1/outreach/drafts/{run['result_id']}").json()["generation_details"]
    assert used["past_decisions_used"][0]["company"] == "Payline"
    assert "industry" in used["past_decisions_used"][0]["matched"]
    stages = {s["key"]: s["count"] for s in client.get("/api/v1/outreach/learnings").json()["stages"]}
    assert stages["store"] == 2 and stages["apply"] >= 1

    # Per-draft trace: the new draft shows what it was given; Payline's draft shows who reused its lesson.
    trace = client.get(f"/api/v1/outreach/drafts/{run['result_id']}/loop").json()
    assert trace["target_icp"]["industry"] == "fintech"
    assert trace["inputs"][0]["company"] == "Payline" and trace["inputs"][0]["changes"]
    payline = client.get(f"/api/v1/outreach/drafts/{b['id']}/loop").json()
    assert payline["reused_by"][0]["company_name"] == "Northwind" and payline["reused_by"][0]["round"] == 1


# ----------------------------------------------------------------------------- per-draft trace


def test_trace_lists_each_round_this_draft_taught(client, db, test_only):
    d = new_draft(client, db)
    use_sender(FakeSender())
    d = send_test(client, d)  # round 1: as written
    send_test(client, d, body=EDITED_BODY)  # round 2: edited
    trace = client.get(f"/api/v1/outreach/drafts/{d['id']}/loop").json()
    assert [r["decision"] for r in trace["rounds"]] == ["sent_as_written", "edited"]
    assert [r["round"] for r in trace["rounds"]] == [1, 2]
    assert trace["rounds"][0]["delta_score"] == 0 < trace["rounds"][1]["delta_score"]
    assert trace["inputs"] == [] and trace["reused_by"] == []
    assert trace["prompt_version"] == "outreach-draft-v6" and trace["target_icp"]["persona"]
    assert trace["learns"] is True


def test_trace_of_a_missing_draft_is_404(client, db):
    r = client.get("/api/v1/outreach/drafts/00000000-0000-0000-0000-000000000000/loop")
    assert r.status_code == 404
