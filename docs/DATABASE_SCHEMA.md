# Database Schema

PostgreSQL, managed with **Alembic** migrations (`backend/alembic/versions/`). Models live in `backend/app/models/entities.py`. The application never calls `create_all()`; the schema exists only through migrations.

Tags: **[Req]** = stated in the Part 3 brief · **[Rec]** = technical recommendation added here.

## Entity relationship diagram

```mermaid
erDiagram
    companies ||--o{ discovery_sources : "found via"
    companies ||--o{ evidence : "has"
    companies ||--o{ icp_assessments : "assessed by"
    companies ||--o{ buying_signals : "shows"
    companies ||--o{ contacts : "employs"
    companies ||--o{ workflow_executions : "processed by"
    companies ||--o{ human_decisions : "decided on"
    icp_assessments ||--o{ assessment_evidence : "cites"
    evidence ||--o{ assessment_evidence : "cited by"
    evidence |o--o{ buying_signals : "supports"

    companies {
        uuid id PK
        varchar name
        varchar website_url
        varchar domain UK "normalised, lowercase"
        varchar industry
        varchar business_model
        varchar funding_stage "CHECK enum"
        text description
        timestamptz discovered_at
        varchar workflow_status "CHECK enum"
        timestamptz created_at
        timestamptz updated_at
    }
    discovery_sources {
        uuid id PK
        uuid company_id FK "CASCADE"
        varchar source_type "CHECK enum"
        varchar source_url
        varchar discovery_method
        timestamptz discovered_at
    }
    evidence {
        uuid id PK
        uuid company_id FK "CASCADE"
        varchar source_url
        varchar page_title
        text excerpt
        varchar category "CHECK enum"
        varchar kind "observed_fact | ai_inference"
        timestamptz collected_at
        boolean source_available
        text reliability_notes
        timestamptz created_at
    }
    icp_assessments {
        uuid id PK
        uuid company_id FK "CASCADE"
        smallint icp_score "0-100 or NULL"
        varchar qualification_status "CHECK enum"
        text explanation
        jsonb missing_information
        varchar assessed_by "ai_agent | human | rule"
        varchar rubric_version
        timestamptz assessed_at
        timestamptz created_at
    }
    assessment_evidence {
        uuid assessment_id PK, FK "CASCADE"
        uuid evidence_id PK, FK "RESTRICT"
    }
    buying_signals {
        uuid id PK
        uuid company_id FK "CASCADE"
        varchar category "CHECK enum"
        text description
        varchar strength "strong | moderate | weak"
        uuid evidence_id FK "SET NULL"
        timestamptz detected_at
        timestamptz created_at
    }
    contacts {
        uuid id PK
        uuid company_id FK "CASCADE"
        varchar full_name
        varchar job_title
        varchar department
        varchar profile_url
        varchar email "unique per company, case-insensitive"
        varchar email_verification_status "CHECK enum"
        numeric identity_confidence "0-1"
        timestamptz discovered_at
        timestamptz created_at
        timestamptz updated_at
    }
    workflow_executions {
        uuid id PK
        uuid company_id FK "CASCADE"
        varchar workflow_name
        varchar status "CHECK enum"
        timestamptz started_at
        timestamptz completed_at
        text error_details
        timestamptz created_at
    }
    human_decisions {
        uuid id PK
        uuid company_id FK "RESTRICT"
        varchar decision_type "CHECK enum"
        varchar previous_status
        varchar new_status
        varchar reviewer
        text comments
        timestamptz decided_at
    }
```

## Tables

| Table | Purpose | Key rules |
|---|---|---|
| `companies` | One row per company **[Req A]** | `domain` is UNIQUE and must be lowercase (CHECK). Duplicates are rejected by the database, not only by application code. |
| `discovery_sources` | How and where a company was found **[Req B]** | Many per company: the same company can arrive by RSS and by manual list. |
| `evidence` | First-class, citable evidence **[Req C]** | `kind` separates an **observed fact** (quoted from a page) from an **AI inference** (model reasoning). `source_available` + `reliability_notes` record whether the page could be read and how trustworthy it is. |
| `icp_assessments` | ICP fit **[Req D]** | Append-only by convention: a re-assessment is a new row, and the latest `assessed_at` is current. Statuses: `qualified`, `not_qualified`, `needs_review`, `insufficient_evidence`. Score 0–100 or NULL (no score without enough evidence). |
| `assessment_evidence` | Which evidence an assessment cites **[Req D "supporting evidence references"]** | Many-to-many. `RESTRICT` on evidence: cited evidence cannot be deleted while an assessment relies on it. |
| `buying_signals` | Buying intent **[Req E]** | A **separate table** from assessments: ICP fit and intent are never combined into one score. Optional link to the evidence that supports the signal. |
| `contacts` | People to reach **[Req F]** | `email_verification_status` (is the mailbox deliverable?) and `identity_confidence` (is this the right person?) are separate columns. Part 7: UNIQUE (`company_id`, `person_key`) — one row per person per company; role scores, recommendation, email provenance and the provider's raw verification result. |
| `contact_evidence` | Evidence supporting a contact (Part 7) | Many-to-many, RESTRICT on evidence. |
| `contact_observations` | Every sighting of a person (Part 7) | Source, title, excerpt, dates. Title or affiliation changes become history, not overwrites. |
| `enrichment_requests` | Every email-provider call (Part 7) | Provider, operation, SHA-256 request key (cache), status, HTTP status, timing, sanitised result (no phone or social handles). Never the API key. |
| `discovery_batches` | One row per submission (Part 4) | `status` is recomputed after each company finishes. `file_name` is set for CSV uploads. |
| `discovery_batch_items` | Every submitted entry and its outcome (Part 4) | Unique `(batch_id, position)`. Blank, invalid and duplicate rows are kept with a message and the CSV `row_number`, so nothing is silently dropped. |
| `page_retrievals` | Every page fetch attempted (Part 4) | `status` covers `retrieved` and each failure type, plus `failure_reason`, `http_status`, the readable text (≤30k chars), `content_sha256` and duration. |
| `company_field_extractions` | Provenance of each extracted field (Part 4) | Unique `(execution_id, field)`. CHECK: `status = 'not_available'` ⇔ `value IS NULL`. Stores `method`, `confidence`, `source_url`, `excerpt`, and a link to `evidence`. |
| `workflow_executions` | Run history per company **[Req G]** | `error_details` holds a sanitised message, never a stack trace. CHECK `completed_at >= started_at`. |
| `human_decisions` | Audit trail **[Req H]** | **Append-only, enforced by a database trigger** that rejects UPDATE and DELETE. The company FK is `RESTRICT`, so a company with decisions cannot be hard-deleted. |
| `outreach_drafts` | AI first-email drafts (Part 8) | Original subject/body/model/recipient are immutable (trigger); status and approval columns change. No deletes. |
| `outreach_draft_versions` | Human-edited versions (Part 8) | Append-only (trigger). UNIQUE (`draft_id`, `version_number`). |
| `disagreement_scores` | Deterministic disagreement per version (Part 8) | Append-only. Stores `methodology_version`, `weights` and the full breakdown. |
| `outreach_sends` | Every send attempt (Part 8) | Append-only; exact text sent. Partial unique index: at most one `sent` row per draft. |
| `outreach_events` | Draft history (Part 8) | Append-only; `seq` orders events within one transaction. |

## Design choices

- **UUID primary keys [Rec]** — safe to expose in URLs, don't leak record counts, and can be generated by future workers without a round trip.
- **UTC everywhere [Req]** — all timestamps are `timestamptz`; each connection sets a zero-offset session time zone (`GMT`, because the portable PostgreSQL build has no tz database); defaults come from the database's `now()`. The frontend converts to Asia/Kolkata for display.
- **Enums as VARCHAR + CHECK [Rec]** — the same safety as native PostgreSQL enums, but adding a value is a simple migration instead of `ALTER TYPE`. Python `StrEnum`s in `app/models/enums.py` are the single source of the allowed values.
- **Workflow status vs qualification [Rec]** — `companies.workflow_status` says *where* a company is in the pipeline (`new`, `queued`, `researching`, `researched`, `assessed`, `needs_review`, `approved_for_outreach`, `rejected`, `archived`). Whether it *fits* lives in `icp_assessments`, so neither field overloads the other.
- **Indexes [Req]**
  - every foreign key column is indexed (as the leading column of a composite index where one exists);
  - `(company_id, <time>)` composites serve "latest first per company" reads;
  - `companies.workflow_status` and `discovered_at` serve the list filters and sorting;
  - a partial unique index on `contacts (company_id, lower(email)) WHERE email IS NOT NULL` prevents duplicate contacts.
- **Cascade rules [Rec]**
  - research data (sources, evidence, assessments, signals, contacts, executions) is deleted with its company;
  - the audit trail is not: `RESTRICT` blocks the delete instead. Archiving a company uses `workflow_status = 'archived'`.
- **Personal data minimisation [Req]**
  - `contacts` stores only business details: name, title, department, a professional profile URL and a work email;
  - there are no phone numbers, home addresses, photos or free-text personal notes;
  - the API does not expose contacts yet.
- **Concurrency [Rec]**
  - discovery inserts use `INSERT … ON CONFLICT (domain) DO NOTHING`, so two simultaneous submissions of the same domain create one row;
  - recording a decision locks the company row (`SELECT … FOR UPDATE`), so `previous_status` is always accurate.

## Migrations

```powershell
cd backend
.\.venv\Scripts\alembic upgrade head      # apply
.\.venv\Scripts\alembic downgrade -1      # roll back one revision
.\.venv\Scripts\alembic check             # fail if models and migrations differ
```

- `0001_initial` creates all tables, constraints, indexes and the `human_decisions_append_only` trigger.
- `0002_discovery_engine` (Part 4):
  - adds the four discovery tables;
  - adds research columns on `companies`: `product_or_service`, `target_customers`, `geographic_market`, `company_size`, `research_status`, `last_researched_at`;
  - adds `discovery_sources.submitted_url`/`batch_id` and `evidence.execution_id`/`retrieval_id`;
  - adds `workflow_executions.batch_id`/`pages_*`;
  - widens the CHECK constraints for the new enum values.

  It remaps old execution statuses (`pending→queued`, `running→fetching_website`, `succeeded→completed`), and it has been tested in both directions (upgrade → downgrade → upgrade, with `alembic check` clean).

- `0003_icp_qualification` (Part 5):
  - `icp_assessments`: `confidence`, `dimensions` (JSONB: status, reasoning, facts, inferences, valid and rejected evidence IDs per dimension), `supporting_reasons`, `contradictions`, `recommended_action`, `model_recommendation` (what the model said before the scoring rules decided), `scoring_details` (weights, points, coverage, rules fired), `validation_issues`, `model_name`, `prompt_version`, `llm_metadata` (latency, tokens, attempts — never prompt or response text), `execution_id`. `rubric_version` holds the scoring version (`icp-score-v1`). Assessments are append-only by convention: a reassessment inserts a new row.
  - `human_decisions`: `assessment_id` (FK, RESTRICT) and `qualification_status` (the reviewer's verdict). New decision types `accept_recommendation`, `mark_for_review`.
  - `workflow_executions.status` gains `assessing`; partial unique index `uq_workflow_executions_active_qualification` allows one active qualification per company.
  - Downgrade refuses to run if Part 5 reviewer decisions exist (they are in the append-only audit trail).
- `0004_buying_signals` (Part 6):
  - `buying_signals` (reused) gains `status`, `observation_type`, `compliance_stage`, `relevance_explanation`, `uncertainty`, `contradictions`, `signal_score` (0–100, CHECK), `score_components`, `scoring_version`, `scored_at`, `confidence`, `published_at` (NULL = unknown), `published_date_source`, `retrieved_at`, `freshness` (at scoring time), `source_name`, `source_url`, `event_key`, `last_seen_at`, `model_name`, `prompt_version`, `execution_id`; UNIQUE (`company_id`, `event_key`) prevents duplicate signals for the same source and event. Categories are replaced by the five Part 6 categories (old values mapped).
  - New `signal_evidence` (signal ↔ evidence, RESTRICT on evidence) and `source_retrievals` (one row per source attempted per run, including refused and inaccessible sources).
  - `evidence` gains `source_name` and `published_at`; `human_decisions` gains `signal_id` and `signal_status` with decision types `confirm_signal`, `reject_signal`, `mark_signal_for_review`; `workflow_executions` gains `details` (run summary JSONB) and a partial unique index for one active signal analysis per company.

- `0005_contact_intelligence` (Part 7):
  - `contacts` gains `person_key` (backfilled from the name, then NOT NULL; UNIQUE with `company_id`), `source_name`, `source_url`, `last_seen_at`, `still_listed`, `is_outdated`; evaluation columns (`role_key`, `role_group`, `role_relevance`, `role_relevance_score` 0–100 CHECK, `responsibility_alignment`, `responsibility_basis`, `responsibilities`, `company_context_score`, `evidence_quality_score`, `contact_confidence`, `overall_score` 0–100 CHECK, `rank`, `recommendation`, `selection_reason`, `uncertainties`, `conflicts`, `score_components`, `scoring_version`, `interpretation_status`, `model_name`, `prompt_version`, `evaluated_at`, `execution_id`); and email columns (`email_source`, `email_provenance`, `email_provider_score`, `email_discovered_at`, `email_discovery_note`, `email_verification_provider`, `email_provider_status`, `email_verification_score`, `email_verified_at`).
  - `email_verification_status` values become `not_checked`, `verified`, `invalid`, `accept_all`, `unknown`, `unavailable` (old values remapped in both directions).
  - New `contact_evidence`, `contact_observations`, `enrichment_requests`. `evidence.category` gains `people`.
  - `human_decisions` gains `contact_id` (FK RESTRICT) and `contact_status`, with decision types `approve_contact`, `select_contact`, `reject_contact`, `mark_contacts_incomplete`. A partial unique index allows one active contact discovery per company.
  - Downgrade refuses to run if Part 7 decisions or `people` evidence exist.

All were tested upgrade → downgrade → upgrade with `alembic check` clean.

The test suite builds its database from scratch with these migrations on every run.
- `0006_outreach_review` (Part 8): the five outreach tables, their immutability/append-only triggers, the one-sent-per-draft index and the active-drafting-run index. Downgrade refuses while drafts exist.
