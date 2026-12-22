# API Documentation — v1

The base URL is `http://localhost:8000/api/v1`. Interactive docs are at **http://localhost:8000/docs** (Swagger UI) and `/redoc`; both are disabled when `APP_ENV=production`.

Scope as of Part 4:
- The API records companies and **researches their public websites**. See [DISCOVERY_ENGINE.md](DISCOVERY_ENGINE.md) for how.
- No endpoint calls an AI model, qualifies companies, detects buying signals, finds contacts or sends email.
- Assessment and signal endpoints return empty results until later phases write that data.
- They never fabricate results.

## Conventions

| | |
|---|---|
| Format | JSON (`Content-Type: application/json`) |
| IDs | UUID strings |
| Timestamps | ISO 8601, UTC (`2026-12-18T09:30:00.123456Z` or `+00:00`) |
| Enums | lowercase snake_case strings |
| Auth | None yet (local, single-user). Planned before any shared deployment. |
| CORS | Only `FRONTEND_URL` (default `http://localhost:3000`), methods `GET`/`POST` |

### Error shape

Every error response has the same body:

```json
{ "error": { "code": "validation_error", "message": "The request is invalid.", "details": [ { "field": "website_url", "message": "Value error, Contains spaces" } ] } }
```

| Status | `code` | When |
|---|---|---|
| 404 | `not_found` | Unknown company id or route |
| 409 | `conflict` | `POST /companies` with a domain that already exists (`details.company_id` names the existing record) |
| 413 | `batch_too_large` | More than 200 websites in one discovery submission |
| 422 | `validation_error` | Malformed body, query or path (e.g. bad UUID, unknown enum, page size > 100) |
| 422 | `invalid_decision` | Decision is inconsistent (e.g. `status_change` without `new_status`) |
| 503 | `database_unavailable` | PostgreSQL is unreachable |
| 500 | `database_error` / `internal_error` | Unexpected failure. Details are logged on the server, never returned. |

Error responses never include SQL, stack traces, hostnames, credentials or the submitted input.

---

## Health

### `GET /health`

**200** when everything works; **503** with the same body when the database is down.

```json
{ "status": "ok", "backend": "ok", "database": "ok", "version": "0.3.0", "time": "2026-12-18T09:30:00Z" }
```

`status` is `"ok"` or `"degraded"`; `database` is `"ok"` or `"unavailable"`.

---

## Companies

### `GET /companies`

Query parameters:

| Param | Type | Default | Notes |
|---|---|---|---|
| `page` | int ≥ 1 | 1 | |
| `page_size` | 1–100 | 20 | |
| `search` | string ≤ 200 | — | Case-insensitive match on name **or** domain. `%` and `_` are literal. |
| `status` | `WorkflowStatus` | — | Repeat to filter by several: `?status=new&status=needs_review` |
| `sort` | `-discovered_at` \| `discovered_at` \| `name` \| `-name` \| `-updated_at` | `-discovered_at` | Ties broken by id, so pages are stable. |

**200**

```json
{
  "items": [ { "id": "…", "name": "Ledgerline", "website_url": "https://ledgerline.io", "domain": "ledgerline.io",
               "industry": null, "business_model": null, "funding_stage": null, "description": null,
               "discovered_at": "…", "workflow_status": "new", "created_at": "…", "updated_at": "…" } ],
  "total": 1, "page": 1, "page_size": 20, "pages": 1
}
```

`WorkflowStatus`: `new`, `queued`, `researching`, `assessed`, `needs_review`, `approved_for_outreach`, `rejected`, `archived`.

### `GET /companies/{company_id}`

**200** returns a company plus `discovery_sources: [{ id, source_type, source_url, discovery_method, discovered_at }]`. **404** if the id is unknown; **422** if it is not a UUID.

### `POST /companies`

Creates one company.

```json
{ "website_url": "https://www.ledgerline.io/pricing", "name": "Ledgerline", "industry": "Fintech",
  "business_model": "B2B SaaS", "funding_stage": "series_b", "description": "…" }
```

- Only `website_url` is required.
- The URL is normalised: `domain` becomes `ledgerline.io` and `website_url` becomes `https://ledgerline.io`.
- If `name` is omitted, a placeholder is derived from the domain.

| Response | Meaning |
|---|---|
| **201** | The company detail, with an `api` discovery source. |
| **409** | The domain already exists. |
| **422** | The input is invalid. |

`FundingStage`: `seed`, `series_a`, `series_b`, `series_c`, `series_d_plus`, `unknown`.

---

## Discovery

Submissions return immediately. Research runs in the background and is followed by polling.

### `POST /discovery/submit`

Accepts up to 200 raw website strings.

```json
{ "websites": ["ledgerline.io", "https://www.LEDGERLINE.io/about", "existing.io", "not a url", ""],
  "source_type": "manual_submission" }
```

`source_type` is one of `manual_submission` (default), `csv_upload`, `api` or `rss_feed`.

**What happens to each entry, in order**
1. Blank entries are reported as `blank`.
2. Validation and normalisation (see DISCOVERY_ENGINE.md → URL normalisation). Failures are reported as `invalid`, with the reason.
3. Duplicates within the submission are reported as `duplicate_in_batch`.
4. Existing companies, checked with one query:
   - incomplete or never researched → `requeued`;
   - already researched, or being researched now → `already_exists`.
5. New companies are inserted with `ON CONFLICT (domain) DO NOTHING` (safe under concurrent submissions) → `created`.
6. Each `created` or `requeued` company gets a discovery source (with `submitted_url`) and a queued execution.

**200**

```json
{
  "batch_id": "…",
  "status": "queued",
  "summary": { "received": 5, "created": 1, "requeued": 1, "already_exists": 0, "duplicate_in_batch": 1, "invalid": 1, "blank": 1 },
  "results": [
    { "position": 0, "row_number": null, "input": "ledgerline.io", "outcome": "created", "domain": "ledgerline.io",
      "company_id": "…", "execution_id": "…", "message": "New company — research queued" },
    { "position": 1, "input": "https://www.LEDGERLINE.io/about", "outcome": "duplicate_in_batch", "domain": "ledgerline.io", "message": "Appears earlier in this submission", "…": "…" },
    { "position": 2, "input": "existing.io", "outcome": "requeued", "…": "…" },
    { "position": 3, "input": "not a url", "outcome": "invalid", "domain": null, "message": "Contains spaces", "…": "…" },
    { "position": 4, "input": "", "outcome": "blank", "message": "Blank row", "…": "…" }
  ],
  "note": "New companies were recorded and queued for website research. Poll GET /discovery/{batch_id} for progress."
}
```

Errors:
- 413 `batch_too_large` (more than 200 entries);
- 422 `validation_error` (an empty list, or an unknown `source_type`).

### `POST /discovery/upload`

`multipart/form-data` with a `file` field.

Requirements:
- a `.csv` file, UTF-8 (a BOM is accepted), at most 1 MB and 200 rows;
- a header row with one of these columns (case-insensitive): `website`, `url`, `domain`, `company_website`, `website_url`, `homepage`.

The response is the same as `/submit`, with `row_number` set to the line in the file (the header is line 1). Blank, invalid and duplicate rows are listed, never dropped.

Errors: 422 `invalid_csv`. Examples:
- wrong extension or content type;
- not UTF-8;
- empty file;
- no rows;
- missing website column (`details.found_columns` lists what was found).

### `GET /discovery?limit=10`

Recent batches, newest first: `id`, `status`, `source_type`, `file_name`, `submitted_at`, `completed_at`, `received`.

### `GET /discovery/{batch_id}`

Progress for polling.

```json
{
  "id": "…", "status": "processing", "source_type": "manual_submission", "file_name": null,
  "submitted_at": "…", "completed_at": null,
  "summary": { "received": 5, "created": 4, "requeued": 1, "…": 0 },
  "counts": { "total": 5, "queued": 0, "in_progress": 2, "completed": 2, "partially_completed": 1, "failed": 0 },
  "companies": [
    { "execution_id": "…", "company_id": "…", "domain": "posthog.com", "name": "PostHog",
      "status": "partially_completed", "research_status": "incomplete",
      "started_at": "…", "completed_at": "…", "pages_selected": 4, "pages_retrieved": 4,
      "error_details": "1 of 4 additional pages could not be retrieved." }
  ]
}
```

Statuses:
- batch `status`: `submitted`, `validating`, `queued`, `processing`, `completed`, `partially_completed`, `failed`;
- company `status`: `queued`, `fetching_website`, `extracting_information`, `saving_records`, `completed`, `partially_completed`, `failed`, `cancelled`.

Errors: 404 for an unknown batch.

### `GET /discovery/{batch_id}/results`

Every submitted entry, in order. Each item has its validation outcome plus `company_name`, `execution_status`, `research_status`, `unavailable_fields` (e.g. `["company_size", "funding_stage"]`) and `error_details`.

### `POST /discovery/{batch_id}/retry`

- Queues a new research run for each company in the batch whose current run is `failed` or `partially_completed`.
- It reuses the same company records, so no duplicates are created.
- Returns the batch status.
- 409 `nothing_to_retry` when there is nothing to retry.

---

## Research data (per company)

Each endpoint returns **404** if the company does not exist.

### `GET /companies/{id}/assessment`

The latest ICP assessment with full detail, or `null`. Shape documented under **ICP qualification** below.

### `GET /companies/{id}/research`

The latest website research for a company.

```json
{
  "company_id": "…", "research_status": "complete",
  "execution": { "status": "completed", "pages_retrieved": 5, "…": "…" },
  "pages": [
    { "url": "https://vanta.com", "final_url": "https://www.vanta.com/", "page_type": "homepage", "status": "retrieved",
      "http_status": 200, "failure_reason": null, "title": "…", "retrieved_at": "…", "duration_ms": 412, "text_length": 1896 }
  ],
  "fields": [
    { "field": "name", "value": "Vanta", "status": "observed", "method": "open_graph", "confidence": "high",
      "source_url": "https://www.vanta.com/", "excerpt": "og:site_name = \"Vanta\"", "evidence_id": "…" },
    { "field": "company_size", "value": null, "status": "not_available", "method": "none", "confidence": null,
      "source_url": null, "excerpt": null, "evidence_id": null }
  ],
  "unavailable_fields": ["geographic_market", "company_size", "funding_stage"]
}
```

Values:
- page `status`: `retrieved`, `failed`, `blocked`, `robots_disallowed`, `not_html`, `too_large`, `off_domain`, `login_required`, `unsafe_address`;
- field `status`: `observed` (stated on the page), `derived` (a fixed keyword rule; not a stated fact) or `not_available`.

### `GET /companies/{id}/evidence`

A list of evidence records, newest first; `[]` if none.

```json
[ { "id": "…", "company_id": "…", "source_url": "https://…/security", "page_title": "Security",
    "excerpt": "SOC 2 Type II audit in progress.", "category": "compliance", "kind": "observed_fact",
    "collected_at": "…", "source_available": true, "reliability_notes": null } ]
```

`kind` is `observed_fact` (quoted from the source) or `ai_inference` (model reasoning). The UI must label them differently.

### `GET /companies/{id}/signals`

The company's signal timeline. Documented under **Buying signals** below.

### `GET /companies/{id}/decisions` · `POST /companies/{id}/decisions`

The human decision audit trail, oldest first. *Added beyond the Part 3 endpoint list so the audit trail is testable through the API.*

```json
{ "decision_type": "status_change", "new_status": "needs_review", "reviewer": "growth.lead", "comments": "Check funding" }
```

| `decision_type` | Effect on `workflow_status` |
|---|---|
| `status_change` | Sets `new_status`, which is required. |
| `approve_outreach` | Sets `approved_for_outreach`. |
| `reject_company` | Sets `rejected`. |
| `request_research` | Sets `queued`. |
| `qualification_override` | No status change. With `assessment_id`: the reviewer rejects that AI assessment; `qualification_status` (their verdict) and `comments` are required. |
| `accept_recommendation` | No status change. Requires `assessment_id`; stores the AI status as the reviewer's verdict. |
| `mark_for_review` | Sets `needs_review`. Requires `assessment_id`. |
| `confirm_signal` · `reject_signal` · `mark_signal_for_review` | No status change. Requires `signal_id`; stores `signal_status` = `confirmed_observation` / `rejected_candidate` / `needs_review`. |
| `approve_contact` | No status change. Requires `contact_id` of the contact the ranking recommended (`422` otherwise — use `select_contact`). Stores `contact_status` = `approved`. |
| `select_contact` | No status change. Requires `contact_id` of a contact of this company; the reviewer's choice replaces the ranking's pick in `/contacts/recommended`. Stores `selected`. |
| `reject_contact` | No status change. Requires `contact_id`. Stores `rejected`; a rejected contact is never shown as the recommendation. |
| `mark_contacts_incomplete` | No status change. No `contact_id`; `comments` required (what is missing). Discovery status becomes `marked_incomplete`. |

Assessment, signal and contact rows are never modified by a decision: the API shows the reviewer's verdict next to the AI result (`reviews`, `review`, `effective_status`).

- **201** returns the stored decision, including the `previous_status` captured at write time.
- Decisions cannot be edited or deleted. A database trigger rejects `UPDATE` and `DELETE`.

---

## ICP qualification (Part 5)

Runs in the background. Start → `202` with the run; poll `GET /qualification` until `status` is terminal.

| Method & path | Purpose |
|---|---|
| `POST /companies/{id}/qualify` | Start the first assessment. `409 already_assessed` if one exists (use reassess). |
| `POST /companies/{id}/reassess` | Create a new assessment; earlier ones are kept. |
| `GET /companies/{id}/qualification` | Latest run: `status` (`queued` → `assessing` → `completed` / `failed`), `error_details`, `result_id`. `null` if never run. |
| `GET /companies/{id}/assessment` | Latest assessment (detail). `null` if none. |
| `GET /companies/{id}/assessments` | History, newest first (summaries). |
| `GET /companies/{id}/assessments/{assessment_id}` | One assessment (detail). |
| `GET /qualification/overview` | Every company: research state, latest run, latest assessment summary, latest reviewer verdict. |

Start errors: `404` company; `409 research_required` (no completed website research), `409 run_in_progress`, `409 already_assessed`; `503 ai_not_configured` (no `GEMINI_API_KEY`; nothing is recorded).

Assessment detail:

```json
{ "id": "…", "company_id": "…", "qualification_status": "qualified", "icp_score": 88, "confidence": "medium",
  "assessed_by": "ai_agent", "assessed_at": "…", "model_name": "gemini-3.8-flash", "prompt_version": "icp-prompt-v1",
  "rubric_version": "icp-score-v1", "explanation": "…", "model_recommendation": "qualified",
  "dimensions": { "business_model_fit": { "status": "strong", "model_status": "strong", "reasoning": "…",
      "observed_facts": ["…"], "inferences": ["…"], "evidence_ids": ["…"], "rejected_evidence_ids": [], "validation_note": null },
    "company_stage": { "status": "unknown", "…": "…" }, "enterprise_orientation": { "…": "…" }, "compliance_relevance": { "…": "…" } },
  "supporting_reasons": ["…"], "missing_information": ["Employee count"], "contradictions": [],
  "recommended_action": "…", "scoring_details": { "weights": {}, "dimension_points": {}, "evidence_coverage": 0.85,
    "raw_score": 87.65, "rules_applied": ["R3: score 88 …"], "confidence": {} },
  "validation_issues": [ { "dimension": "compliance_relevance", "evidence_id": "…", "reason": "belongs to another company" } ],
  "llm_metadata": { "provider": "gemini", "model": "…", "latency_ms": 4100, "usage": { "total_tokens": 5300 } },
  "execution_id": "…", "supporting_evidence_ids": ["…"], "evidence": [ "EvidenceOut…" ], "reviews": [ "DecisionOut…" ] }
```

Statuses: `qualified`, `not_qualified`, `needs_review`, `insufficient_evidence` (`icp_score` is `null`). Dimension status: `strong`, `moderate`, `weak`, `not_fit`, `unknown`.

## Buying signals (Part 6)

| Method & path | Purpose |
|---|---|
| `POST /companies/{id}/signals/analyze` | Start analysis. Needs an ICP assessment (`409 assessment_required`). `409 already_analysed` after a successful run (use refresh). |
| `POST /companies/{id}/signals/refresh` | Research again. Existing signals are kept; a known event is not duplicated (`last_seen_at` updates). |
| `GET /companies/{id}/signals/analysis` | Latest run: status, every source attempted (`sources[]`), and `details` (summary, candidates, duplicates dropped, validation issues, model/prompt/scoring versions). |
| `GET /companies/{id}/signals?category=&include_rejected=` | Timeline: newest publication first, unknown dates last. Rejected candidates hidden by default. |
| `GET /companies/{id}/signals/{signal_id}` | One signal with `evidence[]` and `reviews[]`. |
| `GET /signals/overview?category=` | Totals, per-company summary (ICP status shown alongside), recent signals. |

Run status: `queued` → `fetching_website` (sources) → `extracting_information` (candidates) → `assessing` (Gemini) → `completed`, `partially_completed` (an attempted source failed or was refused) or `failed` (model failure: no signals saved; source evidence kept).

Signal:

```json
{ "id": "…", "company_id": "…", "category": "security_compliance_hiring", "description": "Hiring a Senior Security Engineer to own SOC 2.",
  "status": "confirmed_observation", "effective_status": "confirmed_observation", "observation_type": "direct_observation",
  "compliance_stage": null, "relevance_explanation": "…", "uncertainty": null, "contradictions": [],
  "signal_score": 98, "strength": "strong", "confidence": "high",
  "score_components": { "version": "signal-score-v1", "components": { "relevance": 100, "evidence_quality": 90, "recency": 100, "specificity": 100 },
                        "weights": { "relevance": 0.4, "evidence_quality": 0.2, "recency": 0.2, "specificity": 0.2 }, "raw_score": 98.0,
                        "note": "Indicator of observed buying-signal strength, not a purchase probability." },
  "scoring_version": "signal-score-v1", "scored_at": "…", "published_at": "…", "published_date_source": "greenhouse first_published",
  "retrieved_at": "…", "freshness": "fresh", "freshness_at_detection": "fresh", "source_name": "greenhouse",
  "source_url": "https://boards.greenhouse.io/…/jobs/1", "model_name": "…", "prompt_version": "signal-prompt-v1",
  "execution_id": "…", "detected_at": "…", "last_seen_at": "…", "evidence_id": "…", "evidence_ids": ["…"], "review": null }
```

Categories: `security_compliance_hiring`, `enterprise_expansion`, `compliance_initiative`, `security_team_development`, `funding_growth` (context only), `other`. Status: `confirmed_observation`, `reasonable_inference`, `needs_review`, `rejected_candidate`. Freshness: `fresh`, `recent`, `aging`, `stale`, `unknown` (no publication date — never invented). Source status: `retrieved`, `no_results`, `not_found`, `robots_disallowed`, `blocked`, `login_required`, `not_accessible`, `failed`.

## Contact intelligence (Part 7)

| Method & path | Purpose |
|---|---|
| `POST /companies/{id}/contacts/discover` | **202.** Start decision-maker discovery. Needs ICP status Qualified — the reviewer's verdict on the latest assessment wins over the AI's (`409 qualification_required`, `details.icp_status`). `409` while a run is active. Re-running is allowed: people are matched by name and history is kept. |
| `GET /companies/{id}/contacts/discovery` | Latest run (same shape as a signal run): status, every source attempted (`sources[]`), and `details` — `summary`, `candidates`, `people_not_in_relevant_roles`, `departments`, `company_context`, `interpretation` (`not_needed` / `not_configured` / `completed` / `failed`), `hunter_requests`, `validation_issues`, `ranking`, `missing_information`, `email`. |
| `GET /companies/{id}/contacts?include_rejected=` | All contacts, ranked. Reviewer-rejected people are hidden unless `include_rejected=true`. |
| `GET /companies/{id}/contacts/{contact_id}` | One contact with `evidence[]`, `observations[]` (every sighting: source, title, date), `reviews[]` and `enrichment_requests[]` (provider calls: operation, status, HTTP status, time — never the key). |
| `GET /companies/{id}/contacts/recommended` | The output schema below. |
| `POST /contacts/{contact_id}/verify-email` | Body `{ "force": false }`. Hunter.io email verifier on the stored address; a result younger than `HUNTER_CACHE_DAYS` is reused unless `force`. `409 no_email` · `503 email_verification_not_configured` (no `HUNTER_API_KEY`) · `429 email_provider_rate_limited` · `502 email_provider_error`. Nothing is marked verified on failure. |
| `POST /contacts/{contact_id}/find-email` | Hunter.io email finder for one contact (same errors). Only an address the provider **found** on a public page, on the company's own domain, is stored; pattern-inferred (guessed) addresses are discarded. |
| `GET /contacts/overview` | `contacts_discovered`, `companies_with_contacts`, `verified_emails`, `contacts_requiring_review`, and one row per company. |

Run status: `queued` → `fetching_website` (team / about / news pages, Hunter domain search) → `extracting_information` (candidates) → `assessing` (only when context needs interpreting) → `saving_records` (contacts, email discovery and verification) → `completed`, `partially_completed` (a source, Gemini or Hunter.io failed — the deterministic result is still saved and labelled), or `failed`.

`GET /companies/{id}/contacts/recommended`:

```json
{ "company_id": "…",
  "recommended_contact": {
    "contact_id": "…", "full_name": "Jane Doe", "job_title": "Chief Information Security Officer", "department": "Security",
    "role_relevance": "high", "responsibility_alignment": "strong", "responsibility_basis": "stated",
    "responsibilities": [{ "statement": "Leads the SOC 2 programme.", "evidence_ids": ["…"], "basis": "stated" }],
    "confidence": "high", "overall_score": 92,
    "selection_reason": "… Preferred over Raj Iyer on … This is a likely stakeholder, not a confirmed budget owner.",
    "uncertainties": [], "supporting_evidence_ids": ["…"],
    "email": "jane.doe@example.com", "email_verification_status": "verified", "review_status": null },
  "recommended_by": "ranking",
  "ai_recommended_contact": { "…": "the ranking's own pick, shown even when a reviewer chose someone else" },
  "other_candidates": [ { "…": "same shape, ranked" } ],
  "contact_discovery_status": "completed",
  "missing_information": ["…"],
  "departments": [{ "department": "Security", "reason": "…" }],
  "interpretation": { "status": "completed", "model": "…", "suggestion_agrees_with_ranking": true },
  "summary": "…", "run": { "…": "latest run" } }
```

(Names above are illustrative placeholders, not data.) `recommended_by`: `reviewer` (latest `approve_contact` / `select_contact` not later rejected), `ranking`, or `none`. `contact_discovery_status`: `not_started`, `running`, `completed`, `partially_completed`, `failed`, `no_contacts_found`, `marked_incomplete`.

Contact fields, besides name, title, department, `profile_url`, `source_name`, `source_url`: `role_key`, `role_group` (`security_compliance_leadership`, `technical_leadership`, `other_stakeholder`, `executive`), `role_relevance` (+ `role_relevance_score`), `responsibility_alignment` (`strong` / `moderate` / `weak` / `unknown`), `responsibility_basis` (`stated` in a source / inferred from `title` / inferred from company `context`), `company_context_score`, `evidence_quality_score`, `contact_confidence`, `overall_score`, `rank`, `recommendation` (`recommended` / `alternative` / `not_relevant`), `selection_reason`, `uncertainties`, `conflicts`, `score_components`, `scoring_version` (`contact-score-v1`), `interpretation_status`, `model_name`, `prompt_version`, `last_seen_at`, `still_listed`, `is_outdated`, and email fields: `email`, `email_source`, `email_provenance` (Hunter's `found` / `previously_found`), `email_provider_score`, `email_discovered_at`, `email_discovery_note`, `email_verification_status`, `email_verification_provider`, `email_provider_status` (Hunter's raw result), `email_verification_score`, `email_verified_at`.

| `email_verification_status` | Meaning |
|---|---|
| `not_checked` | An address may be stored; no verification has run. Finding an address never sets "verified". |
| `verified` | Hunter's verifier returned `valid`. |
| `invalid` | The verifier returned `invalid`. |
| `accept_all` | The mail server accepts every address; deliverability cannot be confirmed. |
| `unknown` | The verifier returned `unknown`, `webmail` or `disposable` (raw value kept in `email_provider_status`). |
| `unavailable` | No professional address found or kept — including a person who opted out with the provider (HTTP 451), whose address is then removed. |

## Outreach review (Part 8)

Endpoints, statuses, the comparison and the disagreement-score formula are documented in [OUTREACH_REVIEW.md](OUTREACH_REVIEW.md). Only `POST /outreach/drafts/{id}/send` sends email, and only for an approved version with `confirm: true`.

## Database entities

See [DATABASE_SCHEMA.md](DATABASE_SCHEMA.md) for the ER diagram, constraints and indexes.

## How the frontend talks to the backend

```
Browser (Next.js on :3000)
  │  fetch, JSON, CORS-allowed origin
  ▼
FastAPI (:8000)  /api/v1/*  ── SQLAlchemy ──► PostgreSQL (:5432)
```

**Configuration**
- `frontend/.env.local` sets `NEXT_PUBLIC_BACKEND_URL`. This is the only backend setting the browser sees, and it contains no secrets.
- Database credentials and API keys live only in `backend/.env`.

**Client code** (`frontend/src/lib/api/`)
- `client.ts` holds `apiRequest()`. It applies a 10-second timeout and turns every failure into a typed `ApiError` (`network`, `timeout`, `http`, `config`).
- `endpoints.ts` holds one typed function per endpoint.
- `use-api.ts` is a hook returning a `loading`, `error` or `success` state. It cancels stale requests and offers `reload()`.

**Demo vs Live** (`lib/data-mode.ts`, switch in the top bar)
- **Live:** the Command Centre company list, company pages with UUID ids, and Discovery submissions use the backend. A failed call shows an error with Retry. **It never falls back to sample data.**
- **Demo:** the Part 2 sample dashboard (`lib/sample-data.ts`), labelled *Sample*. Nothing is stored.
