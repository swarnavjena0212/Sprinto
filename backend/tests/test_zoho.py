"""The Zoho CRM copy: the real client and sync step against a fake Zoho HTTP server, on a real database."""

from __future__ import annotations

import importlib.util
import json
from urllib.parse import parse_qs

import httpx
import pytest
from sqlalchemy.orm import sessionmaker

from app.agent import engine as agent, zoho
from app.core.config import BACKEND_DIR, get_settings
from tests.test_agent import PROSPECT, _agent_settings, ask, interested, model, world  # noqa: F401
from tests.test_outreach import _wire  # noqa: F401


class FakeZoho:
    """Leads are unique by email, as Zoho's upsert makes them. `fail` maps a path ending to a canned response."""

    def __init__(self):
        self.leads: dict[str, dict] = {}
        self.notes: list[dict] = []
        self.sign_ins, self.posts, self.bad_tokens = 0, [], set()
        self.fail: dict[str, httpx.Response] = {}
        self.client = zoho.ZohoClient(client_id="id", client_secret="secret", refresh_token="refresh",
                                      accounts_url="https://accounts.zoho.in", transport=httpx.MockTransport(self))

    def __call__(self, r: httpx.Request) -> httpx.Response:
        for ending, response in self.fail.items():
            if r.url.path.endswith(ending):
                return response
        if r.url.path == "/oauth/v2/token":
            assert r.url.host == "accounts.zoho.in" and not r.url.query  # secrets stay out of the URL
            assert parse_qs(r.content.decode())["grant_type"] == ["refresh_token"]
            self.sign_ins += 1
            return httpx.Response(200, json={"access_token": f"t{self.sign_ins}", "expires_in": 3600,
                                             "api_domain": "https://www.zohoapis.in"})
        assert r.url.host == "www.zohoapis.in"
        token = r.headers["Authorization"].removeprefix("Zoho-oauthtoken ")
        if token in self.bad_tokens:
            return httpx.Response(401, json={"code": "INVALID_TOKEN", "status": "error", "message": "invalid"})
        body = json.loads(r.content)
        self.posts.append((r.url.path, body))
        row = body["data"][0]
        if r.url.path == "/crm/v8/Leads/upsert":
            lead = self.leads.setdefault(row["Email"], {"id": str(1000 + len(self.leads))})
            lead.update(row)
            return httpx.Response(200, json={"data": [{"status": "success", "details": {"id": lead["id"]}}]})
        assert r.url.path == "/crm/v8/Notes"
        self.notes.append(row)
        return httpx.Response(201, json={"data": [{"status": "success", "details": {"id": "1"}}]})


@pytest.fixture()
def z(world, engine):  # noqa: F811
    fake = FakeZoho()
    factory = sessionmaker(bind=engine)  # expires objects on commit, like the app's default
    fake.sync = lambda: zoho.sync(factory, fake.client)
    fake.tick = lambda provider=None: agent.tick(
        factory, inbox=world.inbox, provider_factory=lambda: provider or model(ask("unclear", "done")),
        sender_factory=lambda: world.sender, zoho_factory=lambda: fake.client)
    return fake


def test_each_stage_change_updates_the_same_lead_and_adds_a_note(world, z):  # noqa: F811
    assert z.tick().crm_synced == 1
    lead = z.leads[PROSPECT]
    assert lead["Lead_Status"] == "Attempted to Contact" and lead["Company"] == "Ledgerline"
    before = world.thread().updated_at

    world.inbox.reply(world.thread(), "Not for us, please remove me.")
    r = z.tick(model(ask("not_interested", "update_crm", note="Declined."), ask("not_interested", "done")))
    assert (r.crm_synced, r.errors) == (1, [])
    assert len(z.leads) == 1 and lead["Lead_Status"] == "Lost Lead"
    assert [n["Note_Content"].split(":")[0] for n in z.notes] == ["Contacted", "Not interested"]
    assert z.notes[0]["Parent_Id"] == {"module": {"api_name": "Leads"}, "id": lead["id"]}

    t = world.thread()
    assert zoho.sync_status(t) == "synced" and t.zoho_lead_id == lead["id"] and t.updated_at > before
    assert z.tick().crm_synced == 0 and len(z.notes) == 2  # nothing is sent twice
    assert world.thread().updated_at == t.updated_at
    assert z.sign_ins == 1  # the access token is reused


def test_the_upsert_never_starts_zoho_automations(world, z):  # noqa: F811
    z.sync()
    body = z.posts[0][1]
    assert body["trigger"] == [] and body["duplicate_check_fields"] == ["Email"]


def test_every_app_stage_has_a_zoho_status():
    assert set(zoho.LEAD_STATUS) == {s.value for s in zoho.P}


def test_a_zoho_outage_does_not_stop_the_agent_and_is_sent_later(world, z):  # noqa: F811
    z.fail["/Leads/upsert"] = httpx.Response(503)
    world.inbox.reply(world.thread(), "No thanks.")
    r = z.tick(model(ask("not_interested", "update_crm"), ask("not_interested", "done")))
    assert r.replies_processed == 1 and world.company().pipeline_stage == "not_interested"
    assert "busy" in r.errors[0]
    for _ in range(zoho.MAX_ATTEMPTS + 1):
        z.sync()
    assert zoho.sync_status(world.thread()) == "pending"  # an outage never uses up the attempts
    z.fail.clear()
    assert z.sync() == (1, []) and z.leads[PROSPECT]["Lead_Status"] == "Lost Lead"
    assert world.thread().zoho_error is None


def test_a_rejected_record_is_given_up_until_the_next_change(world, z):  # noqa: F811
    z.fail["/Leads/upsert"] = httpx.Response(202, json={"data": [{
        "status": "error", "code": "INVALID_DATA", "message": "invalid data", "details": {"api_name": "Email"}}]})
    for _ in range(zoho.MAX_ATTEMPTS):
        assert "invalid data (Email)" in z.sync()[1][0]
    assert z.sync() == (0, []) and zoho.sync_status(world.thread()) == "failed"
    z.fail.clear()
    interested(world)  # a new stage change is a new try
    assert z.sync() == (1, []) and z.leads[PROSPECT]["Lead_Status"] == "Contacted"


def test_a_revoked_access_token_is_replaced_once(world, z):  # noqa: F811
    z.sync()
    z.bad_tokens = {"t1"}
    interested(world)
    assert z.sync() == (1, []) and z.sign_ins == 2


def test_a_refused_sign_in_names_the_settings(world, z):  # noqa: F811
    z.fail["/oauth/v2/token"] = httpx.Response(200, json={"error": "invalid_client"})
    done, errors = z.sync()
    assert done == 0 and "invalid_client" in errors[0] and "ZOHO_CLIENT_ID" in errors[0]


def test_a_change_made_while_zoho_answers_is_still_pending(world, z, monkeypatch):  # noqa: F811
    note = z.client.add_note

    def slow(lead, text):
        interested(world)
        note(lead, text)
    monkeypatch.setattr(z.client, "add_note", slow)
    assert z.sync() == (1, [])
    assert zoho.sync_status(world.thread()) == "pending"


def test_api_shows_zoho_only_when_connected(world):  # noqa: F811
    get = lambda: world.client.get("/api/v1/agent/conversations").json()  # noqa: E731
    out = get()
    assert out["config"]["crm"] == "app" and out["items"][0]["zoho_status"] is None
    s = get_settings()
    s.zoho_client_id, s.zoho_client_secret, s.zoho_refresh_token = "a", "b", "c"  # conftest restores them
    out = get()
    assert out["config"]["crm"] == "zoho" and out["items"][0]["zoho_status"] == "pending"


def test_connect_script_saves_only_the_refresh_token(tmp_path):
    spec = importlib.util.spec_from_file_location("zoho_connect", BACKEND_DIR / "scripts" / "zoho_connect.py")
    script = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(script)
    env = tmp_path / ".env"
    env.write_text("A=1\nZOHO_REFRESH_TOKEN=\nB=2\n", encoding="utf-8")
    script.save(env, r"1000.a\1b")
    assert env.read_text(encoding="utf-8") == "A=1\nZOHO_REFRESH_TOKEN=1000.a\\1b\nB=2\n"
