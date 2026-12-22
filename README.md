# Sprinto AI Lead Discovery & Outreach Intelligence Platform

An AI-assisted research tool for Sprinto's Growth Lead. It finds Series A–C B2B SaaS companies, checks them against an explicit, evidence-based Ideal Customer Profile, finds the right person to contact, and prepares a personalised first-email draft. **A human reviews every decision and every email. The system never sends email on its own.**

Based on the *"The Monday List"* case study and the *Components Map — Lead Discovery & Outreach Automation*.

## Status

- **Part 1 — foundation:** docs and structure. ✅
- **Part 2 — frontend dashboard:** Next.js app in `frontend/` with a sample-data Demo Mode. ✅
- **Part 3 — backend foundation:** FastAPI + PostgreSQL + Alembic, REST API v1, and the frontend connected in **Live Mode**. ✅
- **Part 4 — company discovery engine:** paste or upload websites; the backend validates them, reads each company's public pages (respecting robots.txt), extracts company details with cited evidence and shows per-company progress. See [docs/DISCOVERY_ENGINE.md](docs/DISCOVERY_ENGINE.md). ✅
- **Part 5 — ICP qualification agent:** LangGraph + Gemini assess each researched company on four dimensions from stored evidence; references are validated, the score is calculated by fixed rules, history and reviewer decisions are kept. See [docs/ICP_QUALIFICATION.md](docs/ICP_QUALIFICATION.md). ✅
- **Part 6 — buying signal intelligence:** source adapters (company newsroom/blog/careers/security pages, Greenhouse/Lever/Ashby boards, Google News RSS, TechCrunch), deterministic candidate extraction, Gemini classification, evidence validation, deterministic strength + freshness, reviewer confirmation. See [docs/BUYING_SIGNALS.md](docs/BUYING_SIGNALS.md). ✅
- **Part 7 — decision-maker discovery & contact intelligence:** reads public team / about / news pages (and Hunter.io when a key is set), extracts named people and titles, scores role relevance, responsibility alignment, company context and evidence quality with fixed rules, uses Gemini only to interpret context, keeps email discovery and verification separate and stores the provider's actual verification result; reviewer choices go to the audit trail. See [docs/CONTACT_INTELLIGENCE.md](docs/CONTACT_INTELLIGENCE.md). ✅
- **Part 8 — outreach review:** Gemini drafts a first email to the reviewer-selected decision-maker from stored evidence; the draft appears in Outreach Review, where the Growth Lead edits it (the original is immutable), compares versions (real text diff, side-by-side or inline), sees a deterministic, versioned disagreement score with its breakdown, approves, and sends over SMTP only on explicit confirmation. Full history is kept. See [docs/OUTREACH_REVIEW.md](docs/OUTREACH_REVIEW.md). ✅
- Not built yet: outreach drafting. Nothing sends email.

## Run locally (Windows)

Prerequisites: Python 3.12+, Node 20+, PostgreSQL (installed as a Windows service).

### 1. Start PostgreSQL

This machine uses a **portable PostgreSQL 16** on `127.0.0.1:55432`. Its programs come from the `pgserver` Python wheel and its data lives in `D:\SprintoCase\local-pg`, outside the repo. The installed PostgreSQL 19 service on port 5432 is not used, because its `postgres` password wasn't available.

```powershell
powershell -ExecutionPolicy Bypass -File backend\scripts\local-pg.ps1 start    # after every reboot
powershell -ExecutionPolicy Bypass -File backend\scripts\local-pg.ps1 status
```

<details><summary>Using a normal PostgreSQL install instead</summary>

Point both URLs in `backend/.env` at port 5432, then run `scripts\setup-local-db.ps1`. It asks for the `postgres` password and creates the role and both databases.
</details>

### 2. Backend: one-time setup

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\python -m pip install -r requirements.txt
Copy-Item .env.example .env          # set the password and port in both database URLs
.\.venv\Scripts\alembic upgrade head
```

On this machine these steps are already done: the `sprinto_app` role (not a superuser) and the `sprinto_ai` and `sprinto_ai_test` databases exist, and the migration is applied.

### 3. Start the backend

```powershell
cd backend
.\.venv\Scripts\uvicorn app.main:app --reload --port 8000
```

- Swagger UI: http://localhost:8000/docs
- Health check: http://localhost:8000/api/v1/health

### 4. Start the frontend

```powershell
cd frontend
npm install
Copy-Item .env.example .env.local    # NEXT_PUBLIC_BACKEND_URL=http://localhost:8000
npm run dev
```

Open http://localhost:3000.
- The pill in the top bar switches between **Live Mode** (backend data) and **Demo Mode** (sample data).
- Companies submitted on **Company Discovery** in Live Mode are saved to PostgreSQL and stay after a refresh.

### Tests

```powershell
cd backend
.\.venv\Scripts\python -m pytest
```

Tests use `TEST_DATABASE_URL` (a separate database), rebuilt from the migrations on every run. Discovery tests never touch real websites: `tests/fakeweb.py` serves fictional fixture pages through an `httpx.MockTransport`.

Frontend checks: `npm run lint`, `npx tsc --noEmit`, `npm run build`.

### Docs

- [API documentation](docs/API_DOCUMENTATION.md)
- [Database schema and ER diagram](docs/DATABASE_SCHEMA.md)
- [Company discovery engine](docs/DISCOVERY_ENGINE.md)

### Demo (Part 4)

1. Start PostgreSQL, the backend and the frontend (steps 1–4 above). The top bar should show **Live Mode**.
2. Open http://localhost:3000/discovery and paste a few company websites, or upload a CSV with a `website` column.
3. Click **Start Discovery**. You land on the batch page, which updates every 2 seconds.
4. Open a company record to see each extracted field with its source URL, excerpt and status (Observed / Derived / Not available), plus every page attempted.
5. If a company failed or is partial, click **Retry** on the batch page. The same company record is reused.

Website research makes real requests to the sites you submit (about five pages per company, at least one second apart).

### Demo (Parts 5–7)

1. Put your Gemini key in `backend/.env` as `GEMINI_API_KEY=…` (and optionally `GEMINI_MODEL`), then restart the backend. Without a key the buttons below answer *"AI is not configured"* and nothing is run.
2. Open a company that has completed website research and click **Run ICP qualification**. The run happens in the background; the panel shows the status, score, confidence, dimensions, evidence, missing information and contradictions when it finishes.
3. Record your decision (accept, reject with your own status, or mark for review). It is added to the audit trail; the AI assessment is not changed. **Reassess** creates a new assessment and keeps the old one in the history.
4. Click **Run buying-signal analysis**. The panel lists every source checked (including ones refused by robots.txt or not accessible), and the signal timeline with strength, confidence, publication date, freshness and source link. Expand a signal to see the quoted source text separately from the AI interpretation, and confirm, reject or mark it for review.
5. The **Buying Signals** page and the **Command Centre** show signals across companies, next to ICP fit — never combined.
6. For a company whose ICP status is **Qualified**, click **Find decision-makers**. The panel shows the recommended contact (why, responsibilities, evidence, uncertainty), every other candidate with scores, and each email's status exactly as the provider reported it. Without `HUNTER_API_KEY` discovery still runs from public pages, and **Verify** answers *"Email verification is not configured"*.
7. Approve the recommendation, select another person, reject someone, or mark discovery incomplete — each is an audit-trail entry. The **Contact Intelligence** page shows totals across companies.

## Repository layout

```
sprinto-ai-platform/
├── frontend/   # Next.js dashboard (src/lib/api = backend client)
├── backend/    # FastAPI app, Alembic migrations, tests
├── docs/
│   ├── PROJECT_OVERVIEW.md      # business problem, requirements, source vs recommendation
│   ├── PROJECT_ARCHITECTURE.md  # components, data flow, human-in-the-loop
│   ├── AGENT_WORKFLOW.md        # Actor→Trigger→Input→Context→Processing→AI→Output
│   ├── DEVELOPMENT_ROADMAP.md   # 10 independently testable phases
│   ├── DATABASE_SCHEMA.md       # ER diagram, constraints, indexes
│   └── API_DOCUMENTATION.md     # endpoints, schemas, errors
├── .env.example
├── .gitignore
└── README.md
```

## Principle

> Agents gather and analyse information. The database maintains records. The dashboard exposes decisions and evidence. The Growth Lead remains in control.

## Technology stack (proposed)

| Area | Choice | Purpose |
|---|---|---|
| Frontend | Next.js, TypeScript | Dashboard app with typed API contracts |
| | Tailwind CSS, shadcn/ui | Fast, consistent UI with owned (copied-in) components |
| | Recharts | Funnel and edit-trend charts |
| Backend | Python, FastAPI | Async REST + SSE API; Python has the best AI/scraping ecosystem |
| | Pydantic | Validates API payloads **and** LLM outputs |
| | LangGraph | Stateful workflow graph: branching, loops, checkpoints, human pauses |
| | LangChain | Model and tool wrappers used inside LangGraph nodes (used sparingly) |
| Database | PostgreSQL, SQLAlchemy (+ Alembic) | System of record; LangGraph checkpoint storage |
| AI | Google Gemini API | Qualification, signal analysis, drafting, edit learning |
| Contacts | Hunter.io | Email discovery by domain and role |
| Sources | RSS + permitted public pages | Discovery and evidence |
| Live updates | Server-Sent Events | One-way run progress to the dashboard |

## Open questions

See the final section of the Phase 1 summary and `docs/PROJECT_OVERVIEW.md` §9. Main ones:
1. Reply handling, scheduling, calendar and CRM are in the case study but not the Components Map or roadmap.
2. Input: daily RSS discovery (Map) vs a weekly list of websites (Case) — proposal: support both.
3. Dealroom, G2, Indeed, Wellfound access — paid or terms-restricted.
4. ~~Local PostgreSQL: native install vs Docker.~~ **Decided: native PostgreSQL install.**
