# Decision-Maker Discovery & Contact Intelligence (Part 7)

Answers, for an ICP-qualified company: **who** is the most relevant publicly identifiable person for a SOC 2 / ISO 27001 conversation, **why**, **which responsibilities** the evidence supports, whether a **professional email** exists publicly, and what the provider's **verifier actually said** about it.

> **Source requirement vs. recommendation.** Items marked **[Brief]** come from the Part 7 brief. Items marked **[Recommendation]** are implementation choices made here (weights, thresholds, page limits); they live in settings and can be changed.

A recommended contact is a **likely stakeholder**, never described as a confirmed economic buyer or budget owner unless a source states that responsibility **[Brief]**. Nothing here sends email or drafts outreach **[Brief]**.

## Workflow

LangGraph `contact_discovery` (`backend/app/contacts/graph.py`):

```
load_context → retrieve_signals → identify_departments → discover_profiles → extract_candidates
   ├─ no relevant people → finish_without_contacts
   └─ evaluate (deterministic) ─┬─ interpretation needed + Gemini configured → interpret ⇄ validate_interpretation → rank
                                └─ otherwise ────────────────────────────────────────────────────────────────→ rank
rank → persist_contacts → email_discovery → email_verification → finalize
```

- Runs only when the effective ICP status is **Qualified** (the reviewer's verdict wins over the AI's) **[Brief]**. Buying signals are used as context but are **not required** **[Brief]**.
- Each run is a `workflow_executions` row; one active discovery per company (partial unique index).

## Sources

| Adapter | What it reads | Notes |
|---|---|---|
| `company_website` | Homepage, then pages linked as about / team / leadership / people / company (matched by URL path or exact nav label) | Name + title cards, "Name — Title" lines, schema.org `Person` JSON-LD, a public profile link inside the same card. robots.txt respected, ≥1 s between requests (Part 4 fetcher). |
| `company_newsroom` | The company's own news / press pages | "Name, Title at Company" and "Title Name" in announcements. Publication dates kept; used for staleness. |
| `hunter_domain_search` | Hunter.io domain search (only with `HUNTER_API_KEY`) | Only addresses Hunter **found** on public pages are kept; phone numbers and social handles are dropped before storage. |
| `linkedin`, `conference_speakers` | — | Recorded as **not accessible**. Restricted professional networks are not scraped, and no login walls, CAPTCHAs, paywalls or anti-bot protections are bypassed **[Brief]**. |

Every adapter returns source name, URL, name, title, department, profile URL, excerpt and retrieval timestamp **[Brief]**. Every attempt — including refused or inaccessible sources — is stored in `source_retrievals`.

**[Recommendation]** People whose title names *another* organisation ("Head of Engineering, Acme") are customers or partners quoted on the site and are ignored (counted in the run summary). Homepages contribute only structured data, because they carry testimonials. This was added after a live check: without it, a product page's customer quotes appeared as that company's staff.

## Role taxonomy

`backend/app/contacts/roles.py`, matched most-specific first:

| Group | Roles (role relevance score) |
|---|---|
| Security & compliance leadership **[Brief]** | CISO 100 · CSO 100 · Chief Compliance / Trust Officer 95 · Head / VP / Director of Security 95 · Head of Compliance 95 · GRC Manager 90 · Compliance Manager 90 · Director of Security Engineering 85 |
| Technical leadership **[Brief]** | CTO 70 · CIO 65 · VP Engineering 60 · Head of Engineering 55 |
| Other stakeholders **[Brief]** | InfoSec Manager 85 · SecOps Manager 80 · Privacy Officer 75 · Security Engineer 55 |
| Executive **[Recommendation]** | CEO / Founder 35 · COO 35 — relevant only at small companies with no security or technical leader |

The scores are a **[Recommendation]**. People in other roles (marketing, sales…) are counted but **not stored** — less personal data **[Brief: avoid unnecessary personal information]**.

## Evaluation and ranking (deterministic, `contact-score-v1`)

Four scores per candidate **[Brief]**, combined with weights **[Recommendation]**:

| Component | Weight | How |
|---|---|---|
| Role relevance | 0.35 | Taxonomy score for the best-sourced title. |
| Responsibility alignment | 0.30 | `strong` 100 / `moderate` 65 / `weak` 30 / `unknown` 15. **Stated** when a sourced sentence about the person names a compliance / security responsibility; otherwise inferred from the **title** or from **company context** — the basis is always shown. |
| Company context | 0.20 | Uses size, whether a dedicated security function exists, and whether a technical leader exists. Example **[Brief]**: at a small SaaS company with no security function, the CTO scores 95 here (inferred from context), but only 40 when a CISO is listed. |
| Evidence quality | 0.15 | Source reliability (company site 90, newsroom 80, Hunter 55), +10 when sources agree, −20 for conflicting titles, −30 when possibly outdated. |

- **Confidence:** low if outdated or evidence < 50; high only with evidence ≥ 85, no conflicts, and strong/moderate alignment from a stated or title basis; conflicts cap it at medium.
- **Recommendation:** the top-ranked candidate with role relevance ≥ 50, overall ≥ 45 and not outdated. Others with relevance ≥ 50 are alternatives. If nobody qualifies, there is **no** recommendation — the system says no decision-maker was identified rather than promoting a weak match.
- **Selection reason:** generated from the scores, including "Preferred over X on …" and the stakeholder disclaimer.

### Conflicts, staleness and history

- **Conflicting titles** (different roles for the same person across sources) are kept and shown. The more reliable source's title wins, and confidence is capped.
- **Possibly outdated:** not on a current team page, and either the provider says the person is no longer listed or the newest mention is older than `CONTACT_OUTDATED_DAYS` (540). Outdated people are never recommended.
- **History:** every sighting is a `contact_observations` row. A title change updates the contact and adds an uncertainty ("was 'VP of Engineering'"). People no longer listed are kept with `still_listed = false`, not deleted.

## Gemini (only for context)

Called only when interpretation adds something: a technical or executive role in the top 3, any conflicting titles, or two or more plausible candidates. It receives candidates with their evidence IDs and may:

- describe responsibilities, each citing evidence IDs — every ID is validated against this company's evidence, and unsupported responsibilities are dropped;
- **lower** an alignment freely, or **raise** it one level only with valid evidence; `strong` requires the person's own evidence plus a responsibility statement.

It cannot reorder the ranking **[Brief: "Do not let the LLM arbitrarily rank contacts"]**. Its suggested contact is stored and compared (`suggestion_agrees_with_ranking`). Without a key the deterministic result is labelled `not_configured`. On failure it is labelled `failed` and the run is `partially_completed` — never silently replaced **[Brief]**.

## Hunter.io

`backend/app/contacts/hunter.py` (client) and `enrichment.py` (service):

- The key comes from `HUNTER_API_KEY` in the backend environment, sent as the `X-API-KEY` header — never in a URL, never to the frontend, never stored **[Brief]**.
- **Discovery and verification are separate** **[Brief]**: domain search / email finder produce an address with status `not_checked`. Only the email verifier sets a verification status.
- **Guessed addresses are never stored** **[Brief]**: pattern-inferred results and addresses off the company's domain are discarded and the reason is recorded.
- Statuses are mapped from the verifier's own result **[Brief]**: `valid` → Verified, `invalid` → Invalid, `accept_all` → Accept-all, `unknown` / `webmail` / `disposable` → Unknown (raw value kept), nothing found → Unavailable.
- **Rate limits and failures:** 403 (rate limit) and 5xx / timeouts are retried with backoff up to `HUNTER_MAX_ATTEMPTS`; 429 (quota), 401 (bad key) and 400 are not retried. 202 (verification pending) is polled briefly. **451** (the person asked the provider to stop processing their data) clears any stored address.
- **No repeated calls:** every request is logged in `enrichment_requests` with a SHA-256 request key; identical successful requests within `HUNTER_CACHE_DAYS` reuse the stored result. Per run, the finder runs for at most `CONTACT_EMAIL_LOOKUP_TOP_N` contacts, and only the recommended contact is verified automatically.
- **Without a key** everything except email still works. Verify / find-email return `503 email_verification_not_configured` **[Brief]**.

## Human review

From the company page **[Brief]**: approve the recommended contact, select a different candidate, reject a candidate, mark discovery incomplete (comment required). Each is an append-only `human_decisions` row with `contact_id` and `contact_status`; contact rows and the ranking are not edited. The reviewer's choice is shown as the recommendation, and the ranking's own pick stays visible beside it.

## Tests

`backend/tests/test_contacts.py` covers the 15 required cases plus extra ones. Websites are FakeWeb fixtures, Hunter.io is an `httpx.MockTransport` running the real client code, and Gemini is a fake provider — no live services **[Brief]**. Fixture people and companies are fictional.

## Limitations

- Team pages rendered only by JavaScript are not seen (no headless browser).
- Names and titles are found by text patterns; unusual layouts can be missed, and a missing person means "not found", not "does not exist".
- LinkedIn and conference-speaker sources are not used (restricted, or no permitted source).
- Hunter.io calls use provider credits; results are only as current as Hunter's index.
