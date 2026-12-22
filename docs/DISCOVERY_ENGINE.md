# Company Discovery Engine (Part 4)

This document explains how a list of websites becomes company records with cited evidence.

Labels used below:
- **[Req]** — taken from the Part 4 brief.
- **[Rec]** — my technical recommendation or choice.

Out of scope for this phase [Req]: ICP qualification, buying signals, decision-maker discovery and email generation. None of them run.

## Pipeline

```
paste / CSV ─► POST /discovery/submit | /discovery/upload
                 │  validate → normalise → de-duplicate (in batch, then against DB)
                 │  record batch + one item per entry (every entry, with its outcome)
                 │  create/reuse company, add discovery source (submitted URL kept)
                 │  create one workflow_execution per company to research  (status: queued)
                 ▼
            DiscoveryRunner (thread pool, 3 workers)          ◄── GET /discovery/{batch_id} (polled every 2 s)
                 │  fetching_website       homepage → robots.txt → safety checks → GET
                 │                          + up to 4 linked internal pages (about, product, …)
                 │  extracting_information parse HTML → deterministic extractors → validation
                 │  saving_records         page_retrievals, evidence, company_field_extractions,
                 │                          fill empty company columns — one transaction
                 ▼
            completed | partially_completed | failed     (batch status recomputed after each company)
```

### Code layout

| Module | Responsibility |
|---|---|
| `app/utils/url.py` | URL normalisation and validation (shared with `POST /companies`) |
| `app/discovery/csv_input.py` | CSV checks: type, encoding, size, required column, blank rows, line numbers |
| `app/discovery/fetcher.py` | Polite, bounded retrieval of one site |
| `app/discovery/html.py` | HTML → title, meta, Open Graph, JSON-LD, h1, links, readable text |
| `app/discovery/pages.py` | Chooses internal pages from links actually found on the homepage |
| `app/discovery/extract.py` | Deterministic field extractors |
| `app/discovery/validate.py` | Rejects boilerplate, empty or oversized values before saving |
| `app/discovery/research.py` | Runs one company end to end and persists the results |
| `app/discovery/runner.py` | Background worker pool, plus an inline runner for tests |
| `app/services/discovery.py` | Batches, items, retry and the read models for the API |

## URL normalisation [Req]

`normalise_website()` is the single service for this. It:
- accepts `http`/`https` and bare domains, and rejects other schemes (`ftp:`, `mailto:`, `javascript:`…);
- rejects credentials in the URL, IP addresses, `localhost`, spaces and malformed hostnames;
- lowercases, strips `www.`, and drops the port, path, query and fragment;
- treats the domain as the company identity, so `https://www.Acme.io/about#team` and `acme.io` are the same company.

The original input is stored separately:
- `discovery_sources.submitted_url` holds what was submitted;
- `discovery_batch_items.raw_input` holds the input exactly as received.

**Not every domain is a company website [Req].**
- A normalised domain is only a candidate until its homepage has been retrieved.
- A redirect to another site (e.g. a parked domain, or `basecamp.com/security` → `37signals.com`) is **not followed** and is recorded as `off_domain`.

## Retrieval [Req]

| Rule | How |
|---|---|
| robots.txt | Fetched once per origin and checked for every page, our user agent included (`SprintoLeadResearchBot/0.1`). It follows RFC 9309: 4xx means no restrictions, 5xx means disallow everything, and an unreachable robots.txt is reported as a connection failure. |
| Timeouts | 5 s to connect, 10 s to read. |
| Size | HTML only, streamed, and abandoned past 2 MB (`too_large`). |
| Redirects | Followed by hand, at most 5, and only within the same site. Every hop is re-checked. |
| Rate | At least 1 s between requests to the same site. At most 1 + 4 pages per company, and 3 companies in parallel. |
| Access boundaries | 401 → `login_required`; 403/429 → `blocked`; a CAPTCHA or bot-challenge page → `blocked`; a homepage that is a login form → `login_required`. **One attempt; nothing is bypassed or retried around.** No cookies or credentials are ever sent. |
| Network safety [Rec] | Hostnames that resolve to private, loopback or link-local addresses are refused (`unsafe_address`). This is checked on every redirect hop. |

An unreachable site:
- is recorded with its reason;
- leaves the company with `research_status = incomplete` and `workflow_status = new`;
- **is not treated as evidence that the company is unsuitable [Req].**

## Page selection [Req]

1. Start from the homepage.
2. From links **actually found on the homepage**, pick at most one page per type, in this priority order: about, product, solutions, customers, industries, security, trust, careers, news.
3. Skip:
   - links to other sites;
   - links with query strings;
   - files (.pdf, images…);
   - login, sign-up, legal and cookie pages.

**No URL is ever guessed.** The settings `MAX_EXTRA_PAGES_PER_COMPANY` (default 4, range 0–10) and `DISCOVERY_PAGE_TYPES` control this.

## Extraction [Req]

All extraction is deterministic. There is no LLM in this phase [Rec]: a later, optional interpretation step would be stored separately as `ai_inference`.

| Field | Sources, in priority order | Status |
|---|---|---|
| name | `og:site_name` → JSON-LD `Organization.name` → `<title>` segment matching the domain | observed |
| website | the homepage URL actually retrieved | observed |
| description | meta description → `og:description` → JSON-LD → first substantial About/home paragraph | observed |
| product / service | homepage or product page `<h1>` | observed |
| industry | keyword taxonomy over headline + body text; must clearly beat the runner-up | **derived** |
| business model | phrase rules (demo/trial/per-seat + enterprise/teams → "B2B SaaS", …) | **derived** |
| target customers | "built for … teams/companies…", "trusted by N companies" | observed |
| geographic market | "serving / customers in …", JSON-LD address country, "headquartered in …" | observed |
| company size | JSON-LD `numberOfEmployees`, "team of N", "N employees" | observed |
| funding stage | only an explicit round on the company's own pages ("raised a Series A…") | observed |

Each field result stores:
- **value**;
- **status**: `observed` / `derived` / `not_available`;
- **method**: `meta_tag`, `open_graph`, `json_ld`, `html_title`, `html_heading`, `page_text`, `text_pattern` or `keyword_rule`;
- **confidence**: high / medium / low;
- **source URL**;
- **excerpt**.

A field with nothing reliable is saved as `not_available` with a NULL value. A database CHECK enforces this. **Nothing is invented.**

**Updating the company record [Rec].** Research fills a company column only when one of these holds:
- the column is empty;
- it still holds the value from the previous research run;
- it holds the domain-based placeholder name.

Values a person entered (e.g. through `POST /companies`) are never overwritten. The research tab still shows what this run found.

## Evidence [Req]

Every non-missing field creates one `evidence` row with:
- the company id, source URL, page title and excerpt;
- a category (`company_profile`, `product`, `customers`, `funding`);
- `collected_at`, `source_available`, and `execution_id` + `retrieval_id`;
- a **kind**:
  - `observed_fact` — quoted from the page;
  - `rule_inference` — a keyword rule's interpretation. The excerpt shows the text the rule matched, and the reliability notes say it is not a stated fact.

The retrieval status of every page attempted is kept in `page_retrievals`, including failures and their reasons.

## Workflow states [Req]

| Level | States |
|---|---|
| Batch | submitted → validating → queued → processing → completed / partially_completed / failed |
| Company (execution) | queued → fetching_website → extracting_information → saving_records → completed / partially_completed / failed |

What the outcomes mean:
- `partially_completed`: the homepage was read, but a linked page failed or the name or description could not be found. Research is marked *incomplete*.
- `failed`: the homepage itself could not be retrieved.
- An unexpected exception in one company is caught and recorded on that company only. Its message is sanitised, and the other companies continue.

## Why no Redis/Celery [Req: explain]

The tool runs locally for one user, with batches of at most 200 companies, and each company takes a few seconds of network waiting.

- A `ThreadPoolExecutor` inside the API process is enough for that.
- All state lives in PostgreSQL, so on startup any execution left unfinished by a crash or restart is **re-queued** (`DISCOVERY_RECOVER_ON_STARTUP`).
- A broker becomes worthwhile when work must be shared across several API processes or machines, or must survive deployments without re-running. The runner sits behind `get_runner()`, so swapping in Celery or RQ later changes one module.

## Progress updates: polling, not SSE [Req: choose]

- The batch page polls `GET /discovery/{batch_id}` every 2 s and **stops once the batch is finished**.
- Company stages change a few times per minute, so SSE would add connection handling for no visible gain.
- No progress percentages are shown. The UI shows each company's real stage and the counts per state.

## Retry [Req]

`POST /discovery/{batch_id}/retry` creates a **new execution for the same company** for every failed or partially completed company in the batch.
- No company or discovery-source rows are duplicated.
- The research view shows the latest finished run.
- Resubmitting a domain that is already researched returns `already_exists` and does not research it again.
- Resubmitting a domain with incomplete research re-queues it (`requeued`).
- Resubmitting a domain that is being researched right now returns `already_exists` ("Research already in progress").
