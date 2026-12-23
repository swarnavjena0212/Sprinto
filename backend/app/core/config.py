"""Environment-based settings, loaded once and validated by pydantic-settings."""

from functools import lru_cache
from pathlib import Path

from pydantic import Field, PostgresDsn, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=BACKEND_DIR / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_env: str = Field(default="development")
    log_level: str = Field(default="INFO")

    database_url: PostgresDsn
    test_database_url: PostgresDsn | None = None

    # Browser origins allowed to call the API (CORS). Comma-separated, e.g.
    # "https://app.vercel.app,http://localhost:3000". No wildcards.
    frontend_url: str = Field(default="http://localhost:3000")
    # Let a public HTTPS site (e.g. the Vercel deployment) call this backend on localhost.
    # Chrome asks for this in the CORS preflight. Only for a backend running on your own PC.
    cors_allow_private_network: bool = False

    @field_validator("database_url", "test_database_url", mode="before")
    @classmethod
    def _psycopg_driver(cls, v):
        """Hosts such as Railway hand out postgres:// or postgresql:// URLs; this app uses psycopg 3."""
        if isinstance(v, str):
            for prefix in ("postgres://", "postgresql://"):
                if v.startswith(prefix):
                    return "postgresql+psycopg://" + v[len(prefix):]
        return v

    @property
    def cors_origins(self) -> list[str]:
        return [o.strip().rstrip("/") for o in self.frontend_url.split(",") if o.strip()]

    # Server-side only. Never sent to the frontend or written to logs.
    gemini_api_key: str | None = None
    hunter_api_key: str | None = None

    # Guards for list endpoints and bulk submission.
    max_page_size: int = 100
    max_discovery_batch: int = 200
    max_csv_bytes: int = 1_000_000

    # ---- Discovery engine (Part 4) ----
    # Pages fetched per company in addition to the homepage.
    max_extra_pages_per_company: int = Field(default=4, ge=0, le=10)
    # Page types worth reading, in priority order. Only links actually found on
    # the homepage are used; URLs are never guessed.
    discovery_page_types: list[str] = Field(
        default=["about", "product", "solutions", "customers", "industries", "security", "trust", "careers", "news"]
    )
    scraper_user_agent: str = "SprintoLeadResearchBot/0.1 (+research tool; respects robots.txt)"
    scraper_connect_timeout_seconds: float = 5.0
    scraper_read_timeout_seconds: float = 10.0
    scraper_max_page_bytes: int = 2_000_000
    scraper_max_redirects: int = 5
    # Minimum pause between two requests to the same website.
    scraper_min_delay_seconds: float = 1.0
    # Companies researched in parallel (different websites).
    discovery_concurrency: int = Field(default=8, ge=1, le=8)
    # Re-queue runs left unfinished by a previous server process.
    discovery_recover_on_startup: bool = True

    # ---- ICP qualification (Part 5) ----
    gemini_model: str = "gemini-3.8-flash"
    # Used when gemini_model answers "too many requests": Google counts free requests per model. Empty -> no backup.
    gemini_fallback_model: str = "gemini-3.1-flash-lite"
    llm_timeout_seconds: float = Field(default=30.0, ge=5, le=600)
    # Attempts per model call for transient failures (rate limits, 5xx, timeouts).
    llm_max_attempts: int = Field(default=3, ge=1, le=5)
    # Extra model calls when the response is malformed or fails schema validation.
    llm_malformed_retries: int = Field(default=1, ge=0, le=2)
    # Scoring weights per ICP dimension; normalised over the dimensions that have evidence.
    icp_weight_business_model_fit: float = Field(default=0.35, gt=0)
    icp_weight_company_stage: float = Field(default=0.15, gt=0)
    icp_weight_enterprise_orientation: float = Field(default=0.25, gt=0)
    icp_weight_compliance_relevance: float = Field(default=0.25, gt=0)
    icp_qualified_threshold: int = Field(default=70, ge=0, le=100)
    icp_not_qualified_threshold: int = Field(default=40, ge=0, le=100)
    # Below this share of total weight with evidence, the outcome is "insufficient evidence".
    icp_min_evidence_coverage: float = Field(default=0.5, ge=0, le=1)

    # ---- Buying signals (Part 6) ----
    # Freshness by days since publication: ≤ fresh → fresh, ≤ recent → recent, ≤ aging → aging, else stale.
    signal_fresh_days: int = Field(default=30, ge=1)
    signal_recent_days: int = Field(default=90, ge=1)
    signal_aging_days: int = Field(default=180, ge=1)
    signal_weight_relevance: float = Field(default=0.4, gt=0)
    signal_weight_evidence_quality: float = Field(default=0.2, gt=0)
    signal_weight_recency: float = Field(default=0.2, gt=0)
    signal_weight_specificity: float = Field(default=0.2, gt=0)

    @property
    def is_production(self) -> bool:
        return self.app_env.lower() == "production"

    # ---- Contact intelligence (Part 7) ----
    # Weights of the deterministic contact ranking (contact-score-v1).
    contact_weight_role_relevance: float = Field(default=0.35, gt=0)
    contact_weight_responsibility: float = Field(default=0.30, gt=0)
    contact_weight_company_context: float = Field(default=0.20, gt=0)
    contact_weight_evidence_quality: float = Field(default=0.15, gt=0)
    # A sighting older than this (publication or provider "last seen" date) is treated as possibly outdated.
    contact_outdated_days: int = Field(default=540, ge=30)
    # Public company pages read for people (about / team / leadership / newsroom), besides the homepage.
    contact_max_pages: int = Field(default=5, ge=1, le=10)
    # Email lookups per run (top-ranked candidates without an address), and whether the recommended
    # contact's address is verified during discovery. Each is a paid Hunter.io request.
    contact_email_lookup_top_n: int = Field(default=2, ge=0, le=10)
    contact_verify_recommended: bool = True
    hunter_base_url: str = "https://api.hunter.io/v2"
    hunter_timeout_seconds: float = Field(default=25.0, ge=2, le=120)
    hunter_max_attempts: int = Field(default=3, ge=1, le=5)
    # A successful Hunter.io answer is reused for this long instead of calling again.
    hunter_cache_days: int = Field(default=30, ge=0)

    # ---- Outreach review (Part 8) ----
    # Disagreement-score weights (disagreement-v1). Stored with every score, so changing them never rewrites
    # historical scores. Keys: magnitude, change_count, semantic, structural, subject.
    outreach_weight_magnitude: float = Field(default=0.30, ge=0)
    outreach_weight_change_count: float = Field(default=0.15, ge=0)
    outreach_weight_semantic: float = Field(default=0.25, ge=0)
    outreach_weight_structural: float = Field(default=0.20, ge=0)
    outreach_weight_subject: float = Field(default=0.10, ge=0)
    # Sender identity used in the drafting prompt's sign-off and in the From header.
    outreach_sender_name: str = "Growth Lead"
    outreach_sender_company: str = "Sprinto"
    # SMTP for human-approved sends. Unset host = sending not configured (Send explains this; nothing is faked).
    smtp_host: str | None = None
    smtp_port: int = Field(default=587, ge=1, le=65535)
    smtp_username: str | None = None
    smtp_password: str | None = None
    smtp_from_email: str | None = None
    smtp_security: str = Field(default="starttls", pattern="^(starttls|ssl|none)$")
    smtp_timeout_seconds: float = Field(default=20.0, ge=2, le=120)
    # Resend (resend.com) HTTP API. Used instead of SMTP when RESEND_API_KEY is set.
    resend_api_key: str | None = None
    resend_from_email: str = "onboarding@resend.dev"  # Resend's shared test sender until a domain is verified
    resend_timeout_seconds: float = Field(default=20.0, ge=2, le=120)
    # test_only: emails go only to OUTREACH_TEST_RECIPIENTS (the team's own inboxes), never to prospects.
    # prospect: the review screen may also send to the prospect after approval and confirmation.
    outreach_send_mode: str = Field(default="test_only", pattern="^(test_only|prospect)$")
    outreach_test_recipients: str = ""  # comma-separated
    # Quality score of a sent email (quality-v2): weights of its two parameters (normalised to sum to 1).
    outreach_quality_weight_magnitude: float = Field(default=0.5, ge=0)
    outreach_quality_weight_changes: float = Field(default=0.5, ge=0)
    # Past reviewer decisions (edits, rejections) given to Gemini as style guidance for the next draft.
    outreach_email_drafts: bool = False  # also email each new draft to OUTREACH_REVIEW_EMAIL for review by reply
    outreach_learning_examples: int = Field(default=3, ge=0, le=10)
    # How many times one draft can be test-sent for review (each round is scored; the graph shows them all).
    outreach_max_review_rounds: int = Field(default=5, ge=1, le=20)

    # ---- The automatic run: opening the website the first time starts it (POST /runs/open).
    run_auto_start: bool = True
    run_company_count: int = Field(default=20, ge=1, le=50)
    # Extra websites read at the same time, because many block robots. The first `run_company_count` that work are kept.
    run_spare_companies: int = Field(default=10, ge=0, le=50)
    run_read_workers: int = Field(default=12, ge=1, le=12)
    run_shortlist_size: int = Field(default=3, ge=1, le=10)
    # Companies whose people are looked up before giving up on filling the shortlist (each costs Hunter credits).
    run_max_contact_lookups: int = Field(default=5, ge=1, le=20)
    # Never picked: Sprinto itself and direct competitors.
    run_excluded_domains: str = "sprinto.com,vanta.com,drata.com,secureframe.com,scrut.io,conveyor.com"
    # Where draft previews go. Empty = the first of OUTREACH_TEST_RECIPIENTS.
    outreach_review_email: str = ""
    # One inbox that stands in for every company: in test-only mode the final emails go here. Setting it allows it.
    outreach_company_email: str = ""

    # ---- Meetings page: how many of a person's recent replies (Resend receiving inbox) are read per check.
    meetings_max_messages: int = Field(default=10, ge=1, le=50)
    # ---- Google Calendar: the reply agent sees when you are busy and books there, with a Meet link (Google sends the
    # invite). A "Desktop app" OAuth client; scripts/google_connect.py gets the refresh token. Never sent to the
    # frontend. Without it the agent uses the app's own calendar (CALENDAR_* below) and emails an .ics invite.
    google_client_id: str | None = None
    google_client_secret: str | None = None
    google_refresh_token: str | None = None
    google_calendar_id: str = "primary"
    google_timeout_seconds: float = Field(default=20.0, gt=0, le=120)
    # ---- Zoho CRM: every CRM stage change is copied there (the app's own record stays the working one). From a Zoho
    # "Self Client"; scripts/zoho_connect.py gets the refresh token. Never sent to the frontend. Empty = no copy.
    zoho_client_id: str | None = None
    zoho_client_secret: str | None = None
    zoho_refresh_token: str | None = None
    # The sign-in server of the account's region: .in, .com, .eu, .com.au, .jp, .sa, .com.cn or zohocloud.ca
    zoho_accounts_url: str = Field(default="https://accounts.zoho.in", pattern=r"^https://")
    zoho_timeout_seconds: float = Field(default=20.0, gt=0, le=120)

    # ---- Reply agent (Outreach to Meeting). Replies reach Resend at r-<code>@AGENT_REPLY_DOMAIN (your Resend
    # receiving domain, e.g. abc123.resend.app). Without it no Reply-To is set and replies cannot be read.
    agent_reply_domain: str | None = None
    agent_poll_seconds: int = Field(default=1, ge=0, le=3600)  # 0 = only when "Check replies" is pressed
    agent_reply_window_hours: int = Field(default=120, ge=1, le=24 * 30)  # Sequence 1: no reply after this = end
    agent_slot_window_hours: int = Field(default=72, ge=1, le=24 * 30)  # Sequence 2: silence = hand off
    agent_max_steps: int = Field(default=6, ge=2, le=20)  # tool requests per reply before the turn is handed off
    agent_max_slot_rounds: int = Field(default=3, ge=1, le=10)  # times emails before a counter-offer goes to you
    agent_max_answers: int = Field(default=3, ge=1, le=10)  # answers to questions before you take over
    agent_inbox_page_size: int = Field(default=50, ge=1, le=100)

    # ---- The Growth Lead's calendar (the app's own: working hours minus booked meetings and held offers).
    calendar_timezone: str = "Asia/Kolkata"
    calendar_workdays: str = "mon,tue,wed,thu,fri"
    calendar_day_start: str = Field(default="10:00", pattern=r"^\d{2}:\d{2}$")
    calendar_day_end: str = Field(default="18:00", pattern=r"^\d{2}:\d{2}$")
    # Saturday and Sunday can have their own hours. Empty: a weekend day in CALENDAR_WORKDAYS uses the hours above.
    calendar_weekend_start: str = Field(default="", pattern=r"^(\d{2}:\d{2})?$")
    calendar_weekend_end: str = Field(default="", pattern=r"^(\d{2}:\d{2})?$")
    calendar_meeting_minutes: int = Field(default=30, ge=10, le=240)
    calendar_min_notice_hours: int = Field(default=24, ge=0, le=24 * 14)
    calendar_horizon_days: int = Field(default=10, ge=1, le=60)
    calendar_slots_offered: int = Field(default=3, ge=2, le=5)
    calendar_meeting_title: str = "Intro call with Sprinto"

    @property
    def agent_reply_configured(self) -> bool:
        return bool((self.agent_reply_domain or "").strip()) and bool((self.resend_api_key or "").strip())

    @property
    def outreach_quality_weights(self) -> dict[str, float]:
        return {"magnitude": self.outreach_quality_weight_magnitude, "changes": self.outreach_quality_weight_changes}

    @property
    def outreach_test_recipient_list(self) -> list[str]:
        """Every address test-only mode may write to: yours, plus the inbox standing in for the companies."""
        out: dict[str, str] = {}
        for e in (*self.outreach_test_recipients.split(","), self.outreach_company_email):
            if "@" in e.strip():
                out.setdefault(e.strip().lower(), e.strip())
        return list(out.values())

    @property
    def review_email(self) -> str | None:
        own = [e.strip() for e in self.outreach_test_recipients.split(",") if "@" in e.strip()]
        return self.outreach_review_email.strip() or (own[0] if own else None)

    @property
    def company_email(self) -> str | None:
        return self.outreach_company_email.strip() or None

    @property
    def outreach_weights(self) -> dict[str, float]:
        return {"magnitude": self.outreach_weight_magnitude, "change_count": self.outreach_weight_change_count,
                "semantic": self.outreach_weight_semantic, "structural": self.outreach_weight_structural,
                "subject": self.outreach_weight_subject}


@lru_cache
def get_settings() -> Settings:
    return Settings()  # type: ignore[call-arg]  # values come from env / .env
