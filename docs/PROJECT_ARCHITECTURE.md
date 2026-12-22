# Project Architecture

> Tags: **[Case]** case study · **[Map]** Components Map · **[Rec]** our recommendation.
> Everything in this document that is not tagged [Case] or [Map] is a technical recommendation.

## Guiding principle

> **Agents gather and analyse information. The database maintains records. The dashboard exposes decisions and evidence. The Growth Lead remains in control.**

Concretely this means:

- No agent writes directly to an external system that affects a prospect (no email sending, no CRM writes) without an explicit human action.
- Every AI decision is stored *with the evidence that produced it* (URL, extracted snippet, rubric criterion), so the Growth Lead can defend why a company made the list **[Case]**.
- The database, not agent memory, is the source of truth. A workflow run can crash and be resumed from what is stored.

---

## 1. High-level view

```
                 ┌───────────────────────────────────────────────┐
                 │                 FRONTEND (Next.js)            │
                 │  Daily record · Company detail & evidence ·   │
                 │  Draft review/edit/approve · Rubric settings  │
                 └───────────────┬──────────────────▲────────────┘
                     REST (JSON) │                  │ SSE (live run progress)
                 ┌───────────────▼──────────────────┴────────────┐
                 │                BACKEND (FastAPI)              │
                 │  API layer  ─  Services  ─  Scheduler         │
                 │                    │                          │
                 │        ┌───────────▼───────────┐              │
                 │        │ LangGraph orchestrator│              │
                 │        │  ├─ deterministic     │              │
                 │        │  │  workers (fetch,   │              │
                 │        │  │  parse, dedupe,    │              │
                 │        │  │  Hunter lookup)    │              │
                 │        │  └─ AI agents (Gemini)│              │
                 │        └───────────┬───────────┘              │
                 └────────────────────┼──────────────────────────┘
                                      │ SQLAlchemy
                 ┌────────────────────▼──────────────────────────┐
                 │                  PostgreSQL                   │
                 │ companies · evidence · decisions · contacts · │
                 │ drafts · edits · runs · rubric config         │
                 └───────────────────────────────────────────────┘
                 External: RSS feeds · public web pages · Gemini API · Hunter.io
```

## 2. Frontend responsibilities (Next.js + TypeScript)

The frontend **displays and collects decisions; it does no research or AI work itself.**

- **Daily record view** **[Map]** — ICP-fit companies with POC email, evidence and status.
- **Company detail** — every piece of evidence (source URL, snippet, rubric criterion it supports), the qualification decision and its reasoning. Supports the case's need to *defend* each pick **[Case]**.
- **Flagged-for-human queue** **[Map]** — companies where the scraping loop hit its page limit without a confident decision.
- **Draft review** **[Case]** — read, edit, approve or reject each email draft. *Approval is a status change, not a send* (see §8).
- **Configuration** **[Map]** — the "Evidence Map": rubrics, what counts as "enough evidence", page limit, fallback behaviour. **[Rec]** editable in the UI and versioned in the database.
- **Run monitor** **[Rec]** — live progress of a workflow run via SSE.
- **Analytics** **[Rec]** — Recharts for funnel (discovered → qualified → contact found → drafted → approved) and edit-pattern trends.

## 3. Backend responsibilities (FastAPI + Python)

| Layer | Responsibility |
|---|---|
| **API** | REST endpoints for companies, evidence, drafts, approvals, config, runs; one SSE endpoint per run for progress events |
| **Services** | Business rules that are not AI: status transitions, de-duplication, validation, permission checks |
| **Scheduler** | Fires the weekday 8 AM trigger **[Map]**; also exposes a manual "run now / submit list" endpoint **[Rec]** to cover the Monday-list input **[Case]** |
| **Orchestration** | LangGraph graph that executes the workflow (see `AGENT_WORKFLOW.md`) |
| **Workers** | Deterministic code: HTTP fetch with robots.txt respect and rate limiting, HTML parse/clean, RSS parsing, de-dup, Hunter.io client |
| **Agents** | Gemini calls with structured (Pydantic) outputs — qualification, signal analysis, drafting |
| **Persistence** | SQLAlchemy models and repositories; LangGraph checkpoints |

**[Rec]** Suggested internal layout (created in Phase 1 implementation, not now):

```
backend/app/
  api/            # FastAPI routers
  core/           # settings, logging
  db/             # SQLAlchemy models, session, migrations
  services/       # non-AI business logic
  workers/        # deterministic operations (fetch, parse, hunter, rss)
  agents/         # Gemini-backed reasoning nodes + prompts
  graph/          # LangGraph state, nodes wiring, routing
  schemas/        # Pydantic request/response + LLM output models
```

## 4. Database responsibilities (PostgreSQL + SQLAlchemy)

The database is the **system of record**. Anticipated entities (**[Rec]**, finalised per phase):

| Entity | Holds |
|---|---|
| `companies` | Name, domain (unique — de-dup key), discovery source, stage, current status |
| `source_items` | Raw RSS / list entries that led to a company |
| `pages` | Fetched URLs, fetch time, cleaned text (or hash) |
| `evidence` | Snippet, URL, rubric criterion it supports/contradicts, extracted at |
| `qualification_decisions` | Verdict (`fit` / `not_fit` / `needs_more_info` / `flagged`), reasoning, rubric version, model used |
| `contacts` | Name, role, email, Hunter confidence, which POC-hierarchy level matched |
| `drafts` | AI draft, current text, status (`draft` / `approved` / `rejected`) |
| `draft_edits` | Before/after diff of each human edit — the raw material for learning **[Case]** |
| `rubric_configs` | Versioned Evidence Map: rubrics, thresholds, page limits **[Map]** |
| `workflow_runs` | Run id, trigger type, start/end, per-step status, errors |

Status values are explicit so the dashboard can show where each company is **[Map: "status"]**.

## 5. AI agent responsibilities

Agents **reason over evidence that deterministic workers already collected**. They never fetch, store or send on their own.

| Agent | Input | Output (Pydantic-validated) | Source |
|---|---|---|---|
| **Qualification agent** | Cleaned page text + Stage 1/2 rubric | Verdict + per-criterion evidence + reasoning; may ask for a specific next page | [Map] |
| **Signal analysis agent** | All evidence for a company | Buying signals (audit prep, enterprise pressure, security hiring) with citations | [Case] / [Map Stage 2] — split out as its own agent is [Rec] |
| **Outreach drafting agent** | Company evidence, contact, learned style rules | Email draft tied to company-specific facts | [Case] |
| **Edit-learning agent** | Pairs of draft → human-edited version | Candidate style rules ("opening too generic", "ask too long") for human confirmation | [Case] |

See `AGENT_WORKFLOW.md` for why other steps are *not* agents.

## 6. External integrations

| Integration | Purpose | Status in Phase 1 |
|---|---|---|
| **Google Gemini API** | LLM reasoning **[Map]** | Not integrated. Key placeholder only |
| **Hunter.io** | Email discovery by domain + role **[Map]** | Not integrated (paid beyond free tier) |
| **RSS** — TechCrunch, Google News | Company discovery **[Map]** | Not integrated |
| **Dealroom** | Discovery **[Map]** | ⚠ Mostly paid/API-gated. Needs a decision — see open questions |
| **G2, Indeed, Wellfound, Greenhouse** | Stage 2 signals **[Map]** | ⚠ Terms of service and anti-bot measures vary. Prefer public, permitted endpoints (e.g. Greenhouse public job board API) |
| **Company website** (home, careers, trust, pricing) | Primary evidence **[Map]** | Not integrated |
| Email send, calendar, CRM | Post-send workflow **[Case]** | **Out of scope** for now. No automatic sending |

**[Rec]** Every integration sits behind an interface in `workers/` so it can be replaced by a fake in tests and swapped without touching the graph.

## 7. Frontend ↔ backend communication

- **REST (JSON)** for all reads and user actions: list companies, view evidence, edit draft, approve, update rubric, start a run.
- **Server-Sent Events** for one-way live progress while a run executes (`run.started`, `company.discovered`, `company.qualified`, `company.flagged`, `run.completed`). SSE is chosen over WebSockets because traffic is server → client only, it works over plain HTTP and FastAPI supports it with a streaming response **[Rec]**.
- **[Rec]** Pydantic schemas in the backend are the contract; the frontend generates TypeScript types from FastAPI's OpenAPI schema so the two cannot drift.

## 8. How research results reach the dashboard

```
Trigger → LangGraph run
   └─ each node writes its result to PostgreSQL as it completes
        (evidence rows, decision rows, contact rows, draft rows)
   └─ the run also emits an SSE event after each write
Dashboard
   ├─ on load: GET /companies?date=today  → reads from DB
   └─ while a run is live: subscribes to SSE → refetches affected rows
```

The dashboard **always reads from the database**, never from in-memory agent state. SSE is only a "something changed" notification. This means a page reload, a crashed run or a second browser tab all show the same truth.

## 9. Human approval in the workflow

**[Case]** "I will read every email before it goes." **[Map]** "Flag for human".

Human checkpoints:

1. **Flagged companies** — loop hit its page limit. Human chooses fit / not fit / fetch a specific page.
2. **Qualification override** — human may overrule any AI verdict; the override is stored with a reason and becomes training signal.
3. **Draft approval** — every draft must be explicitly approved. **In this project, approval never triggers a send.** Sending remains a separate, manual action outside the system until a later phase is explicitly agreed.
4. **Learned rules** — style rules proposed by the edit-learning agent take effect only after the Growth Lead confirms them.

**[Rec]** Implementation: LangGraph's interrupt/human-in-the-loop support pauses the graph at a checkpoint; state is persisted; the approval endpoint resumes it.

## 10. Cross-cutting concerns (**[Rec]**)

- **Local infrastructure (decided):** PostgreSQL is installed natively on the development machine and runs as a Windows service. Backend and frontend also run natively. No Docker in development; containerisation, if needed, is a Phase 10 deployment decision.
- **Configuration** via environment variables (`.env`, never committed); `pydantic-settings` loads and validates them.
- **Respectful scraping:** robots.txt, per-domain rate limit, identifying user agent, page caps **[Map: max 4 extra pages]**.
- **Cost control:** per-run caps on LLM calls and Hunter lookups.
- **Observability:** structured logs keyed by `run_id` and `company_id`.
- **Testing:** every worker and agent node testable in isolation with recorded fixtures — no live API in unit tests.
