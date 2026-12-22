# Development Roadmap

Each phase is **independently testable**: it ends with something that can be run and checked without the later phases existing. External APIs are behind interfaces, so every phase can be tested with recorded fixtures before any live key is used.

> Tags: **[Case]** case study · **[Map]** Components Map · **[Rec]** our recommendation.

---

### Phase 1 — Project foundation
**Goal:** Running skeletons, no business logic.
- Backend: FastAPI app, `/health` endpoint, settings loaded from `.env` via pydantic-settings, logging.
- Database: PostgreSQL connection, SQLAlchemy base, Alembic migrations set up (no domain tables yet, or only `workflow_runs`).
- Frontend: Next.js + TypeScript + Tailwind + shadcn/ui initialised; one page calling `/health`.
- Tooling: linters/formatters, test runners, `.env.example`.

**Done when:** backend and frontend start locally; frontend shows backend health; one backend test and one migration pass.

### Phase 2 — Company discovery & data ingestion — [Map]
- RSS reader for TechCrunch and Google News; Dealroom pending decision.
- Manual "submit websites" endpoint for the Monday list **[Case]**.
- Domain normalisation, de-duplication, shortlist of N (default 10).
- Tables: `companies`, `source_items`, `workflow_runs`.
- Scheduler for weekday 8 AM **[Map]** (configurable).

**Done when:** a run (scheduled or manual) produces a de-duplicated shortlist in the DB from fixture feeds.

### Phase 3 — ICP qualification — [Map] [Case]
- Versioned rubric configuration (Stage 1, Stage 2, POC, Evidence Map thresholds).
- Gemini client + qualification agent with Pydantic output.
- LangGraph skeleton with the four verdict branches.
- Tables: `rubric_configs`, `qualification_decisions`.

**Done when:** given stored page text, the agent returns a validated verdict citing rubric criteria; routing tested with a mocked LLM.

### Phase 4 — Company research & evidence collection — [Map]
- Page fetcher (robots.txt, rate limit, timeout), HTML cleaner, extractor.
- Scraping loop: homepage → careers / trust / pricing, max 4 extra pages, flag-for-human fallback.
- Tables: `pages`, `evidence`.
- LangGraph checkpointing.

**Done when:** for a fixture company site, the loop stops correctly in all four branches and every evidence row has a URL and snippet.

### Phase 5 — Buying signal analysis — [Case] [Map Stage 2]
- Signal analysis agent: audit readiness, enterprise pressure, security/compliance hiring, trust-page maturity.
- Permitted Stage 2 sources (e.g. public job boards) as workers.

**Done when:** each qualified company has cited signals; uncited signals are rejected by validation.

### Phase 6 — Decision-maker & contact discovery — [Map]
- Hunter.io client behind an interface; fake client for tests.
- POC hierarchy walk: Compliance/Security → CTO → CEO.
- Table: `contacts` with confidence and which hierarchy level matched.

**Done when:** with the fake client, the correct contact is selected for each hierarchy case, and the daily record (company + POC email + evidence + status) is available via API.

### Phase 7 — Outreach draft generation — [Case]
- Drafting agent using company evidence, contact and (later) learned style rules.
- Table: `drafts`.
- **No sending.**

**Done when:** drafts reference company-specific evidence ids; a check flags drafts with no company-specific fact.

### Phase 8 — Human review & approval — [Case] [Map]
- Dashboard: daily record, company detail with evidence, flagged queue, draft editor, approve/reject.
- SSE live run progress.
- LangGraph interrupt/resume for human checkpoints.
- Table: `draft_edits` (before/after).

**Done when:** the Growth Lead can review, edit and approve a draft end to end; approval changes status only.

### Phase 9 — Feedback & learning — [Case]
- Edit-learning agent proposes style rules from `draft_edits`.
- Growth Lead confirms/rejects rules; confirmed rules are fed into the drafting agent.
- Qualification overrides recorded as feedback on the rubric.
- Recharts views: funnel, edit-type trends.

**Done when:** after recorded edits of a recurring kind (e.g. shortening the ask), a proposed rule appears, and once confirmed new drafts reflect it.

### Phase 10 — Production readiness — [Rec]
- Auth for the dashboard, secrets management, rate/cost caps, retries, structured logs, error alerting.
- Deployment target, backups, data-retention policy for scraped content and personal data (emails).
- End-to-end test of a full run against staging keys.

**Done when:** a scheduled run completes unattended in a deployed environment with monitoring.

---

## Not yet in the roadmap (from the case study)

**[Case]** also describes: reply triage, follow-up timing, call scheduling (30 min, weekdays 10:00–18:00 IST, not back to back), calendar invites and CRM status updates. These are **not** in the Components Map and **not** in the ten phases above. They need an explicit decision before being planned — see the open questions in the README.
