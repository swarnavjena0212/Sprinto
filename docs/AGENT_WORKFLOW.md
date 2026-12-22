# Agent Workflow

> Tags: **[Case]** case study · **[Map]** Components Map · **[Rec]** our recommendation.

This document maps the Components Map's columns onto the application and explains which steps are AI reasoning, which are deterministic code, and how LangGraph ties them together.

---

## 1. The seven stages

`ACTOR → TRIGGER → INPUT → CONTEXT → PROCESSING → AI → OUTPUT`

| Stage | Meaning in the Components Map | Meaning in our application |
|---|---|---|
| **ACTOR** | Who performs the step: System, Gemini API, Hunter.io, Database (System), Dashboard **[Map]** | Each actor maps to a code boundary: `System` → backend workers/scheduler; `Gemini API` → agent nodes; `Hunter.io` → contact worker; `Database` → SQLAlchemy repositories; `Dashboard` → Next.js frontend |
| **TRIGGER** | Daily cron, 8 AM weekdays **[Map]** | Scheduler job that starts a `workflow_run`. **[Rec]** Also a manual trigger: "submit a list of websites" (the Monday list **[Case]**) |
| **INPUT** | TechCrunch, Dealroom, Google News RSS (Stage 1); G2, Indeed, Wellfound, Greenhouse, company website (Stage 2) **[Map]** | Raw source data fetched by deterministic workers and stored in `source_items` / `pages` |
| **CONTEXT** | Stage 1 rubric, Stage 2 ICP rubric, POC rubric **[Map]**; Evidence Map settings **[Map]** | The active, versioned `rubric_config` loaded into graph state at run start, so every decision records which rubric version it used |
| **PROCESSING** | Shortlist + dedupe; scrape → extract → fetch-another-page loop **[Map]** | Deterministic workers: RSS parse, domain normalisation, dedupe, HTTP fetch, HTML clean, text extraction |
| **AI** | "Qualify: is there enough evidence?" **[Map]** | Gemini-backed agent nodes with structured outputs (see §2) |
| **OUTPUT** | Daily record: ICP-fit companies with POC email, evidence and status **[Map]** | Rows in PostgreSQL, rendered by the dashboard |

## 2. Three kinds of components

### 2.1 AI agents — reasoning under ambiguity

Use an LLM **only** where the decision needs judgement over unstructured text and cannot be written as a rule.

| Agent | Why it needs reasoning | Source |
|---|---|---|
| **Qualification agent** | Deciding whether "we serve Fortune 500 banks" + a "Security Engineer" job post amount to compliance pressure is judgement, not a regex | [Map] |
| **Signal analysis agent** | Interpreting buying signals (audit prep, enterprise pressure, trust page maturity) and citing them | [Case]; separation from qualification is [Rec] |
| **Outreach drafting agent** | Writing something that "could not have been sent to anyone else on the list" | [Case] |
| **Edit-learning agent** | Generalising recurring human edits into reusable rules | [Case] |

Every agent:
- receives only evidence already stored, never browses on its own;
- returns a **Pydantic model** (validated, retried on malformed output);
- must cite evidence ids for its claims — uncited claims are rejected **[Rec]**.

### 2.2 Deterministic workers — predictable operations

These are plain Python functions. Making them agents would add cost, latency and nondeterminism for no benefit.

| Worker | Operation | Source |
|---|---|---|
| `rss_reader` | Pull & parse feeds | [Map] |
| `stage1_filter` | **[Rec]** Rule-based pre-filter where possible (e.g. funding round keywords "Series A/B/C" in an article). Ambiguous cases go to the qualification agent | [Map] rubric; split is [Rec] |
| `deduplicator` | Normalise domains, drop companies already seen | [Map] |
| `shortlister` | Cap at N companies (default 10) | [Map] |
| `page_fetcher` | Request, robots.txt check, rate limit, timeout | [Map] |
| `html_cleaner` | Parse and clean to text | [Map] |
| `extractor` | Pull structured facts (links to careers/trust/pricing, job titles, cert badges). **[Rec]** rules first; LLM extraction only if rules fail | [Map] |
| `page_selector` | Pick the next page from careers → trust → pricing **[Map]** | [Map] |
| `contact_finder` | Hunter.io domain search, walk POC hierarchy: Compliance/Security → CTO → CEO | [Map] |
| `persister` | Write results to DB | [Map] |

### 2.3 LangGraph orchestration — coordination

LangGraph owns **control flow and state**, not business logic:

- A typed `State` object (Pydantic / TypedDict) carries `run_id`, `rubric_config`, the current company, collected evidence ids, page count and the latest verdict.
- **Nodes** = the agents and workers above.
- **Conditional edges** implement the Map's branches (`not_fit`, `needs_more_info`, `limit_reached`, `enough_evidence`).
- **Checkpointer** (PostgreSQL-backed **[Rec]**) persists state after each node, so a run can resume and human-approval pauses survive restarts.
- **Fan-out** over the shortlist so companies are researched independently **[Rec]**.

## 3. The graph

### 3.1 Discovery (once per run) — [Map]

```
[trigger] → rss_reader → stage1_filter → deduplicator → shortlister(N=10) → fan-out per company
```

### 3.2 Research loop (per company) — [Map]

```
page_fetcher(homepage) → html_cleaner → extractor → QUALIFICATION AGENT
                                                        │
        ┌──────────────────┬────────────────────────────┼──────────────────────┐
   not_fit            needs_more_info                limit_reached         enough_evidence
     │                     │                              │                      │
   DROP          page_selector → page_fetcher       FLAG FOR HUMAN         (continue)
 (stored with     (careers / trust / pricing)       (pause; dashboard
   reason)          → html_cleaner → extractor        queue)
                    → QUALIFICATION AGENT
                    (max 4 extra pages)
```

"Enough", the page limit and the fallback come from the **Evidence Map** configuration **[Map]**.

### 3.3 After qualification

```
enough_evidence → signal analysis agent [Case/Rec]
               → contact_finder (Hunter.io, POC hierarchy) [Map]
               → persister → daily record on dashboard [Map]
               → drafting agent [Case]              ← not on the Map
               → HUMAN REVIEW (interrupt) [Case]    ← approve / edit / reject
               → edit stored → edit-learning agent [Case]
```

**No node sends email.** Approval sets `drafts.status = approved` and stops there.

## 4. Routing rules (to be set in Evidence Map)

| Verdict | Condition (initial proposal, **[Rec]**) | Next step |
|---|---|---|
| `not_fit` | Clear disqualifier, e.g. not B2B software, or clearly pre-seed/public | Drop, store reason |
| `needs_more_info` | Rubric criteria unresolved and pages remain | Fetch next page |
| `limit_reached` | 4 extra pages fetched, still unresolved **[Map]** | Flag for human |
| `enough_evidence` | Configured minimum of criteria met with citations | Continue |

The exact thresholds are a **Growth Lead decision** **[Map: "set by you"]** and **[Case]** "you will have to defend that decision". We will not hard-code them.

## 5. What is deliberately *not* an agent

- Scheduling, fetching, parsing, de-duplicating, rate-limiting, Hunter lookups, DB writes, SSE emission.
- Choosing the next page type — the Map gives a fixed order; the agent may *suggest* a page but the worker enforces the cap.
- Status transitions — a state machine in `services/`, not an LLM.

Rule of thumb: **if we can write a unit test with an exact expected output, it is a worker.**
