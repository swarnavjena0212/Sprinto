# Buying Signal Intelligence (Part 6)

**Question it answers:** *Is there observable public evidence that this company may currently have a reason to invest in compliance automation?*

This is a separate assessment from ICP fit. The two are stored, scored and shown separately and are never combined.

## Research sources (`app/signals/sources.py`)

Every adapter returns a `SourceResult` with the same fields:
- source name and URL
- retrieval status, HTTP status and failure reason
- items, each with title, URL, publication date (or `None`), how the date was obtained, retrieval date, normalised text and kind (`job_posting` / `article` / `page`)

All HTTP goes through Part 4's `WebsiteFetcher` (one per host per run), which applies:
- robots.txt
- SSRF protection
- one second between requests to the same host
- a redirect limit and a 2 MB cap
- anti-bot detection

Refused, failed and inaccessible sources are stored in `source_retrievals`, and the run continues with the remaining sources.

| Adapter | Source | Notes |
|---|---|---|
| `company_website` | Homepage plus linked newsroom / press / blog / careers / security / trust / pricing / enterprise pages | Only pages linked from the homepage. Newsroom `<article>` blocks become separate items with their own `<time datetime>`. Records links to hosted job boards. |
| `greenhouse` | Greenhouse public Job Board API | Only a board linked from the company's own site, never guessed. Date from `first_published` (or `updated_at`). |
| `lever` | Lever public postings API | Same rule; date from `createdAt`. |
| `ashby` | Ashby public job board API | Same rule; date from `publishedAt`. |
| `google_news_rss` | Google News RSS search for the exact name | Items that don't mention the name are dropped. **In practice robots.txt disallows automated agents, so this is recorded as `robots_disallowed`.** |
| `techcrunch` | TechCrunch WordPress search API | Also refused by robots.txt in practice. |
| `dealroom` | — | `not_accessible`: needs a licensed key; not contacted. |
| `wellfound` | — | `not_accessible`: login and anti-bot; not contacted. |

## Workflow (LangGraph, one agent, one model call per attempt)

```
load_profile ─► retrieve_sources ─► extract_candidates ─► sufficiency ─┬─► interpret (Gemini) ─► validate_output ─► validate_and_score ─► persist
                                                                       └─► finish_without_signals (no Gemini call)
```

**Deterministic steps:**
- retrieval
- date parsing: ISO, RFC-822, epoch; future or implausible dates are rejected
- URL canonicalisation
- de-duplication:
  - same URL, same normalised content, or same syndicated headline
  - sentences repeated on 2 or more pages of the company site (navigation, footers) never become candidates
- category rules
- evidence storage
- reference validation
- freshness
- scoring

**Gemini:** category, status, observation vs inference, compliance stage, relevance explanation, uncertainty and contradictions — for all candidates in a single call.

**Validation rules (code):**
- Cited evidence must be the quoted evidence of a candidate in this run. Anything else (made-up IDs, another company's evidence) is rejected and recorded; a signal with no valid evidence becomes `needs_review`.
- `confirmed_observation` needs a direct observation whose category rule matches the source text. Otherwise it is lowered to `reasonable_inference` with a visible note.
- If the model's compliance stage contradicts the source wording (e.g. "pursuing" read as "achieved"), the contradiction is recorded and the signal becomes `needs_review`. The same applies to any contradiction the model reports.
- Candidates the model did not judge are stored as `needs_review`. Unknown candidate IDs are ignored and recorded.
- If Gemini fails, the run is `failed` and no signals are written. The quoted source evidence and the source log are kept.

## Signal strength (`signal-score-v1`, `app/signals/scoring.py`)

`score = Σ weight × component` with configurable weights: relevance 0.4, evidence quality 0.2, recency 0.2, specificity 0.2.

| Component | Values |
|---|---|
| Relevance | Compliance in progress 100 · security/compliance hiring 90 (100 when the role names SOC 2/ISO 27001/GRC) · security team 75 · compliance already achieved 70 · enterprise expansion 60 · general positioning 50 · funding/growth 30 · other 20 |
| Evidence quality | Company site or ATS 90 · TechCrunch 80 · news aggregator 65 · −15 for inference · −20 if a reference was rejected |
| Recency | Fresh 100 · recent 75 · aging 45 · stale 15 · unknown 40 |
| Specificity | Names a compliance framework 100 · security role/team 70 · enterprise 45 · general 25 |

- Strength bands: strong ≥ 70, moderate ≥ 40, otherwise weak.
- Confidence starts at the model's value. It is capped at medium when the date is unknown, when the signal is an inference, or when it needs review, and lowered one level when a reference was rejected.
- **The score indicates how strong the observed signal is. It is not a probability of purchase.**

## Freshness

Freshness counts days since publication:
- ≤ 30 → fresh
- ≤ 90 → recent
- ≤ 180 → aging
- otherwise stale
- no date → **unknown**, never invented

Thresholds are configurable. The value at scoring time is stored (`freshness_at_detection`), and the API also returns the value as of today. Old signals are never deleted.

## History and duplicates

- `event_key = sha256(category | canonical URL | normalised excerpt)`, unique per company.
- **Refresh** keeps every existing signal. If the same event is seen again, only `last_seen_at` changes; the classification and score stay as recorded. New events are added.
- Reviewer decisions (`confirm_signal`, `reject_signal`, `mark_signal_for_review`) are appended to the audit trail. The API shows `status` (AI) and `effective_status` (latest reviewer verdict) side by side.

## Known limitations

- News sources (Google News, TechCrunch) refuse automated agents via robots.txt, so in practice signals come from the company's own pages and any job board linked from them.
- Job boards are found only when the careers page links to them. JavaScript-rendered career sites are not read.
- Most company pages carry no publication date, so many signals have freshness "unknown".
- Category rules are English keyword patterns; Gemini can reject false candidates but cannot add signals the rules missed.
- Name matching in news search is by exact name, so companies with common-word names may pick up unrelated articles. These are dropped only when the name is absent; Gemini is told to flag the rest.
