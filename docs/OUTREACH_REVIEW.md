# Outreach Review (Part 8)

> **Labels.** **[Req]** = stated in the Part 8 brief. **[Rec]** = my technical recommendation where the brief left a choice open.

## What it does

1. **[Req]** When the AI drafting run produces a first email for a qualified company's selected decision-maker, the draft appears in **Outreach Review** automatically, with status *Awaiting Review*.
2. **[Req]** The Growth Lead opens it, reads the original, edits the subject and body, compares the two versions, reviews a **disagreement score**, and decides whether to send.
3. **[Req]** Nothing is sent automatically. The AI original is immutable, and every draft, edit, score, approval and send attempt is kept.

## Where drafts come from

- **[Rec]** A Gemini drafting run (`outreach-draft-v1`), started from the company page or from *Ready for a draft* on the Outreach page.
- **[Rec]** Who gets one: the company must be ICP-qualified (or overridden to qualified by a reviewer), and its decision-maker must have been **approved or selected by a reviewer** in Contact Intelligence. The ranking's own pick is not enough.
- **[Rec]** What the model is given: only stored, evidence-backed facts.
  - The company profile.
  - The latest ICP assessment.
  - Up to five buying signals that were not rejected.
  - The selected contact.
  - Each evidence excerpt carries a label (`E1`, `E2`, …) that the model must cite. Excerpts are marked as data, never instructions.
- **[Rec]** Before a draft is stored it is validated. Output is rejected if it:
  - contains placeholder text (`[First Name]`, `{…}`, `TBD`);
  - cites a label it was not given;
  - cites no evidence at all;
  - contains a link that is not in the evidence;
  - is not usable JSON;
  - has a body outside 40–260 words.
- One retry is allowed. If the output is still unusable, the run fails with the reason and **no draft is created**. There is never a substitute draft.
- Without `GEMINI_API_KEY` the start request returns 503 and nothing is created.

## Recipient email (Hunter.io)

**[Req, Part 7 + user instruction]** Hunter.io supplies the point of contact's email. The drafting run does this first, before the draft's recipient is fixed:

1. **No stored address:** Hunter **Email Finder** is called with the person's name and the company domain. An address is kept only if Hunter found it on a public page and it is on the company's own domain. A pattern-guessed ("inferred") address is never stored.
2. **An address exists (stored or just found):** Hunter **Email Verifier** is called. Its own status is stored as returned (`valid` becomes *verified*; `invalid`, `accept_all` and `unknown` stay as they are). A result from the last `HUNTER_CACHE_DAYS` is reused, so it isn't paid for twice.
3. **The draft snapshots the result.** What Hunter did for this draft is recorded in `generation_details.email_lookup` and shown under **Recipient** in the review screen.

- If Hunter fails or hits its limit, the failure is recorded and the draft is still written. Send stays blocked while there is no address, or while the address is verified *invalid*.
- Without `HUNTER_API_KEY` no lookup runs. The draft records that, and uses whatever address Contact Intelligence already stored.

## Statuses

| Status | Meaning | Allowed actions |
|---|---|---|
| Awaiting Review | Generated, not opened yet | start review, edit, approve, reject |
| In Review | Opened in the workspace (recorded) | edit, approve, reject |
| Edited | At least one human version saved | edit, approve, reject |
| Ready to Send | A specific version (or the original) approved | send, edit (withdraws approval), reject |
| Sent | Delivered once; final | — |
| Failed | Last send attempt failed | send (retry), edit, reject |
| Rejected | Reviewer rejected it, with a reason | reopen |

## Storage

| Table | Rule |
|---|---|
| `outreach_drafts` | One row per AI draft, holding a snapshot of the recipient. A trigger rejects any change to the original subject, body, model, prompt version, recipient email or links, and rejects deletion. |
| `outreach_draft_versions` | Human versions 1, 2, … Append-only (trigger). Version 0 is the AI original on the draft row. |
| `disagreement_scores` | One per version and method: score, level, `methodology_version`, `weights` and the full breakdown. Append-only. |
| `outreach_sends` | Every attempt, with the exact subject and body sent, provider, message id and a sanitised error. Append-only. A partial unique index allows **one `sent` row per draft**. |
| `outreach_events` | Full history (`generated`, `review_started`, `edited`, `scored`, `approved`, `rejected`, `reopened`, `send_attempted`, `sent`, `send_failed`) with actor, status change and a sequence number. Append-only. |

## Comparison

**[Req]** The comparison is computed from the texts with Python's `difflib`, not by a model.

- **Word diff:** opcodes `equal`, `insert`, `delete` and `replace`. Whitespace is kept, so both texts rebuild exactly from them. The UI shows them **side by side** or **inline**.
- **Sentence alignment:**
  - Each edited sentence is paired with the most similar original sentence (similarity of at least 0.5).
  - Pairs are classed *unchanged*, *wording changed* (≥ 0.75) or *rewritten*.
  - Unpaired sentences are *added* or *removed*.
  - A paired sentence outside the longest run that kept its original order is marked *moved*.
- **Replaced phrases:** each `replace` operation, shown as *from → to*.
- **Subject:** diffed separately.

## Disagreement score (`disagreement-v1`)

**[Req]** The score runs from 0 to 100 and is fully deterministic.

**[Rec]** It is the weighted mean of five parameters, each 0–100:

**score = round(Σ weightᵢ × valueᵢ ÷ Σ weightᵢ)**

| Parameter | Default weight | Calculation |
|---|---|---|
| Magnitude of changes | 0.30 | (1 − word similarity of the bodies) × 100. Labelled *minor wording correction* (< 5%), *sentence-level edits* (< 20%), *paragraph-level rewrite* (< 45%) or *substantially rewritten*. |
| Number of changes | 0.15 | n = insertions + deletions + replacements in the body, plus the same in the subject. Value = 100 × (1 − e^(−n/6)). |
| Semantic changes | 0.25 | 60% × share of intent checks that fired + 40% × vocabulary distance (1 − Jaccard overlap of content words). A proxy for meaning, not an understanding of it. |
| Structural changes | 0.20 | 80% × mean change of the six sections present (1 − similarity; 1 if added or removed) + 20% × reordering. Reordering is 1 if the section order changed, otherwise the share of sentences moved. |
| Subject-line changes | 0.10 | (1 − word similarity of the subjects) × 100. |

The five **intent checks** for the semantic parameter fire when:
- the **opening** section is rewritten (≥ 60% changed);
- the **problem statement** is rewritten (≥ 60% changed);
- the **value proposition** is rewritten (≥ 60% changed);
- the **call to action** is added, removed, ≥ 50% changed, or asks for something different (a different meeting length, or a call vs. a reply vs. sending resources);
- the **overall strategy** changes: length changes by more than 40%, three or more sections are rewritten, or the section order changes.

The breakdown also records whether the **product pitch** was kept, removed or added.

**Sections** (rules `sections-v1`) are assigned by fixed keyword rules, applied the same way to both versions:
- **Closing:** everything from the sign-off line to the end.
- **Opening:** the greeting and the first sentence.
- **Call to action:** a sentence containing an ask, such as a question or a meeting request.
- **Value proposition:** a sentence mentioning Sprinto or what it does ("automates…").
- **Problem statement:** a sentence about compliance pain: audits, questionnaires, certification, enterprise deals.
- **Supporting context:** everything else.

These rules are heuristics. That's why the per-section result is shown next to the score instead of being hidden inside it.

**Levels:**

| Score | Level |
|---|---|
| 0 | No intervention |
| 1–20 | Light |
| 21–45 | Moderate |
| 46–70 | Substantial |
| 71–100 | Heavy |

**[Req]** A high score means the reviewer intervened a lot. It does **not** by itself mean the AI performed poorly: the reviewer may have changed strategy, added context the AI did not have, or preferred their own voice. A low score means the AI draft needed few modifications. The dashboard shows this note in the queue and next to every score.

**Configuration:**
- Weights come from `OUTREACH_WEIGHT_MAGNITUDE`, `_CHANGE_COUNT`, `_SEMANTIC`, `_STRUCTURAL` and `_SUBJECT` in `backend/.env`.
- Every score stores its weights and method version, so changing the weights or the method never rewrites an existing score. The test `test_changed_weights_never_rewrite_historical_scores` covers this.

## Sending

**[Rec]** Sending uses SMTP, configured in `backend/.env`:
- `SMTP_HOST`, `SMTP_PORT`, `SMTP_SECURITY`, `SMTP_USERNAME`, `SMTP_PASSWORD`, `SMTP_FROM_EMAIL`.
- Use an app password, never your main password.
- Without these settings, Send returns 503 *sending_not_configured* and nothing is recorded as sent.

A send happens only when **all** of these hold:
- The draft is *Ready to Send* (or *Failed*, for a retry).
- The request names the **approved version** (a stale version is rejected).
- `confirm: true` is sent. The UI shows the recipient, the sender and "can't be undone" before you confirm.
- The draft has a recipient address, and it was not verified as *invalid*.

The email goes to the recipient snapshot taken when the draft was written. If the contact's address changes later, the workspace says so and you generate a new draft.

## API

All paths are under `/api/v1`.

| Method | Path | Purpose |
|---|---|---|
| POST | `/companies/{id}/outreach/drafts/generate` | Start a drafting run (202) |
| GET | `/companies/{id}/outreach/drafting` | Latest drafting run |
| GET | `/companies/{id}/outreach/drafts` | A company's drafts |
| GET | `/outreach/drafts?status=&q=` | Review queue (filter by status; search company, contact, title, email) |
| GET | `/outreach/overview` · `/outreach/eligible` · `/outreach/config` | Counts · companies ready for a draft · AI, sending and scoring setup (never keys) |
| GET | `/outreach/drafts/{id}` | Workspace data: recipient, original, versions with scores, sends, events, allowed actions |
| POST | `/outreach/drafts/{id}/start-review` | Awaiting Review → In Review |
| POST | `/outreach/drafts/{id}/versions` | Save a version (`base_version_id` guards against overwrites) and score it |
| GET | `/outreach/drafts/{id}/compare?version_id=` | Word and sentence diff, replaced phrases, sections, score |
| POST | `/outreach/drafts/{id}/approve` · `/reject` · `/reopen` | Review decisions |
| POST | `/outreach/drafts/{id}/send` | Send the approved version (requires `confirm: true`) |

## "Email a company" dashboard (layout from the provided screenshots)

**[Req, user]** The Outreach page follows the provided layout: compose on the left, score on the right, then disagreement by week, then the score of each email. The review queue and the full review screen (comparison, history) stay below and one click away.

- **Compose:**
  - Pick a company: one that is ICP-qualified and has a reviewer-selected contact.
  - Optionally tell Gemini what to do differently, for example "Shorter and friendlier". This is stored with the draft and is immutable, like the original.
  - Click **Draft another**, then edit the subject and message.
  - **Send test email** or **Reject this draft** (a reason is required).
- **Test-only sending [Req, user]:**
  - `OUTREACH_SEND_MODE=test_only` is the default. Mail goes only to `OUTREACH_TEST_RECIPIENTS`, the team's own inboxes, and never to the company.
  - The prospect Send in the review screen is refused while this mode is on.
  - Mail is delivered with **Resend** (`RESEND_API_KEY`). Until a domain is verified, Resend's shared sender `onboarding@resend.dev` can only deliver to the address the Resend account was created with.
- **What a test send records:**
  - Edited text is saved and scored as a new version, and that version is approved.
  - The send row is stored with `is_test = true` and the draft becomes *Sent*.
  - Every attempt is kept, and a failed attempt can be retried.
- **Learning: the feedback loop [Req, user] (`capture-v1`, `app/outreach/learning.py`):**
  - **Act:** Gemini drafts the email (`outreach-draft-v3`).
  - **Signal:** the delta, meaning how much the Growth Lead changed the draft before sending it: 100 − the quality-v2 score. 0 = sent as written, 100 = rejected.
  - **Capture:** what changed, part by part, using the `sections-v1` rules. The parts are the **hook** (opening, greeting excluded), the **angle** (problem + value proposition), the **CTA** (flagged `ask_changed` when the meeting length or kind of ask differs), the **subject**, and the **length** (counted when it changes by more than 20%).
  - **Store:** one append-only `outreach_learnings` row per sent review round or rejection (migration `0010`). Each row holds the delta, the before and after text, the captured changes, and an ICP snapshot: industry, size, region, funding stage, business model and kind of person.
  - **Retrieve:** a draft's latest decision on *other* companies, ranked by `learning.relevance()` (ICP match). Ties go to the larger delta, then to the more recent decision. The top `OUTREACH_LEARNING_EXAMPLES` (default 3) are kept.
  - **Apply:** they go into the prompt as `learnings`, with the matching ICP fields and the per-part changes but no company names. The draft records which learnings it used, with their relevance and matched fields.
  - `GET /outreach/learnings` returns a live count per stage and the stored learnings. The Outreach page shows them in the **Feedback loop** card.

### Quality score (`quality-v2`, 0–100, deterministic) [Req, user]

The score is measured from how much the Growth Lead changed Gemini's draft before sending it.

| Parameter | Default weight | Points |
|---|---|---|
| Magnitude of change: share of the wording (subject + body) that differs. Major changes are a penalty; few changes are a positive sign. | 0.5 | weight × 100 × word similarity |
| Number of changes: separate insertions, deletions and replacements in subject and body. Few are a positive sign; many are a red flag. | 0.5 | weight × 100 × e^(−n/6) |

- Sent exactly as written scores **100**. Rejected drafts are not scored.
- Weights come from `OUTREACH_QUALITY_WEIGHT_MAGNITUDE` / `_CHANGES` and are normalised to sum to 1.
- Each score is stored in `email_quality_scores` with its method version, weights and details. The table is append-only, and new weights never rewrite old scores.

### Disagreement score by week

- Each finished draft counts as: 0 if sent as written, the stored disagreement score of the sent version if edited, or 100 if rejected.
- Drafts are grouped by ISO week (Monday) and **kind of person**.
- Kind of person is assigned by fixed rules on the recipient's title and address: CEO or founder; Security or compliance lead; Engineering or IT lead; Operations or finance lead; Team inbox (generic addresses such as `security@`); Other.
- A row shows its mean only once it has **3** emails ("Needs N more" until then).

### API added

| Method | Path | Purpose |
|---|---|---|
| POST | `/outreach/drafts/{id}/send-test` | Send the on-screen text to a test address (`to` must be in `OUTREACH_TEST_RECIPIENTS`, `confirm: true`) |
| GET | `/outreach/insights` | Weekly disagreement by kind of person; every sent email with its quality score |

`POST /companies/{id}/outreach/drafts/generate` also accepts `instructions` (≤ 500 characters). Migration `0007_outreach_compose` adds `outreach_drafts.instructions`, `outreach_sends.is_test` and the `email_quality_scores` table.

## Not built yet

- Replies and follow-ups.
- Demo mode has no sample drafts; it shows a notice instead of inventing AI emails.

## Review rounds and what each score saves

- **Up to 5 review rounds per draft** (`OUTREACH_MAX_REVIEW_ROUNDS`, default 5). Each successful test send is one
  round and gets its own quality score. After a round the draft stays editable; a 6th test send is refused with
  `409 review_limit_reached`. Sending to the prospect still happens at most once, enforced by the database index
  `uq_outreach_sends_one_sent_per_draft` (now `status = 'sent' AND NOT is_test`, migration 0008).
- **Every score keeps its evidence** in `email_quality_scores.comparison`, frozen with the score (append-only):
  `before` (the original draft), `after` (the new draft that was sent), `changes` (word-level diff ops for subject
  and body; joining the `a` sides rebuilds the before text, the `b` sides the after text) and a `summary`.
- The score card shows a line graph of the draft's scores by round (5 slots; unused rounds shown empty) and, for
  the selected round, Before / Changes / New draft.
- Hand-written test drafts (`python -m app.outreach.test_drafts <Company> …`) are labelled "Test draft — not
  written by Gemini" and are excluded from Gemini's learning examples, the disagreement statistics and Contacts.
