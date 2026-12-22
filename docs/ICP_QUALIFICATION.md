# ICP Qualification Agent (Part 5)

**Question it answers:** *Is this company a suitable potential customer for Sprinto?*
It does not answer whether the company is buying now; that is [Buying Signals](BUYING_SIGNALS.md).

## Workflow (LangGraph, one agent)

```
load_context ─► reason (Gemini) ─► validate_output ─┬─► validate_evidence ─► score ─► persist ─► END
                    ▲                               │
                    └──── malformed, retries left ──┤
                                                    └─► fail ─► END
```

| Node | Deterministic? | What it does |
|---|---|---|
| `load_context` | yes | Marks the run `assessing`. Quotes compliance, security, enterprise, funding, customer and hiring sentences from pages the discovery run actually retrieved, storing them as `observed_fact` evidence. Builds the company record, noting how each field was obtained (observed / derived / entered manually / not available). |
| `reason` | Gemini | One call with `response_schema = ModelAssessment`, temperature 0. Website text sits between `<<<EVIDENCE>>>` markers and is declared untrusted. |
| `validate_output` | yes | Pydantic validation. A malformed reply gets `LLM_MALFORMED_RETRIES` (default 1) more call(s), then the run fails. |
| `validate_evidence` | yes | Every cited ID must be a UUID, exist, belong to this company, and fit the dimension (category, or the excerpt contains a dimension keyword). Invalid IDs are rejected and recorded. A dimension the model rated but could not support with valid evidence becomes `unknown`. |
| `score` | yes | Calculates the score, status and confidence (below). |
| `persist` | yes | Inserts a new `icp_assessments` row with links to the valid evidence, the model and prompt versions, and metadata. Moves the company to `assessed`, unless a reviewer has already put it in a later state. |
| `fail` | yes | Marks the run `failed` with a safe message. **No assessment is written; nothing is substituted.** |

## Gemini integration (`app/qualification/llm.py`)

- `LLMProvider` protocol → `GeminiProvider` (google-genai). Adding another provider means writing one class.
- The key comes from `GEMINI_API_KEY` (server-side only). The model is `GEMINI_MODEL`.
- No key: `503 ai_not_configured` is returned before any run is recorded.
- Errors are typed: rate limit (429), unavailable (5xx/timeout), request rejected (401/403/404 — not retried), malformed response.
- Retries: up to `LLM_MAX_ATTEMPTS` with exponential backoff and jitter (longer for 429).
- Logged per call: provider, model, latency, token counts and attempts. Prompt and response text are never logged or stored.

## Scoring (`icp-score-v1`, `app/qualification/scoring.py`)

- Points per dimension: strong 100 · moderate 65 · weak 30 · not_fit 0. **`unknown` is excluded, not scored as 0.**
- Configurable weights: business model fit 0.35 · company stage 0.15 · enterprise orientation 0.25 · compliance relevance 0.25.
- Score = Σ(weight × points) ÷ Σ(weights of known dimensions).
- Coverage = weight share of known dimensions.

Rules, in order:

| Rule | Condition | Outcome |
|---|---|---|
| R1 | Business-model fit unknown, or coverage below 50% | `insufficient_evidence` (no score) |
| R2 | Business model not a fit | `not_qualified` |
| R3 | Score ≥ 70 / < 40 / otherwise | `qualified` / `not_qualified` / `needs_review` |
| R4 | Contradictions reported and R3 gave a definite answer | `needs_review` |
| R5 | Model's own recommendation disagrees with R3's definite answer | `needs_review` |

Confidence is separate from the score:
- It starts at the model's confidence, capped by coverage (≥ 0.85 high, ≥ 0.6 medium, else low).
- It drops one level if any evidence reference was rejected.

## Human decisions

Reviewer actions are appended to `human_decisions` with `assessment_id`. The assessment row is never edited:
- **Accept** → `accept_recommendation`.
- **Reject** → `qualification_override`, with the reviewer's status and a required comment.
- **Mark for manual review** → `mark_for_review`, which also moves the company to `needs_review`.

## Known limitations

- Evidence is limited to the pages that discovery retrieved (about five per company). Funding and employee count are often unknown.
- The keyword evidence collector quotes sentences; it cannot read images, PDFs or JavaScript-rendered pages.
- Relevance checks on evidence are category/keyword based, not semantic.
- The default model name must exist for your API key; set `GEMINI_MODEL` if it does not.
