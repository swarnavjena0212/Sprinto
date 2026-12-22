# Production plan: an outcome-based outbound system for Sprinto

Status: **draft for approval. Nothing here is built yet.** Written 22 December 2026.
Sources: Sessions 1–4 (MU-AIAS), the current code, and the live rehearsal of 22 December.

## 0. Decisions made (22 December 2026)

| Decision | Choice | What it changes |
|---|---|---|
| Database | Supabase | Login comes from Supabase too |
| Who gets email | Approved test inboxes only | Real sending stays locked in code. Outcomes are marked **simulated** and never mixed with real ones |
| Budget | Free plans only | One run of 20 companies a week, not daily; replies arrive by webhook instead of constant checking (section 3) |
| Review | Everything first, then earn less | Section 5 as written |

## 1. The outcome

**One number decides whether the system works: qualified meetings booked per 100 companies contacted.**

Drafts written and emails sent are activity, not outcome. Session 3's funnel is the baseline to beat:

| 100 emails | Replies | Meetings | Deals | Value |
|---|---|---|---|---|
| assumed rates | 7.5 | 6.4 | 1.28 | about ₹6.4 lakh |

Numbers that must not get worse while that one improves:

- wrong company, person or claim in a sent email: **zero**
- emails to existing customers or people who opted out: **zero**
- review time per email, disagreement score, cost per meeting, opt-out rate

## 2. What the sessions require, and where we are

| Requirement | Session | Today | To do |
|---|---|---|---|
| Six-signal, 100-point rubric (buyer pressure 25, compliance intent 25, growth 15, certification gap 15, sensitive buyers 10, cloud-native 10) | 2 | Four different dimensions | **Replace** |
| 70+ qualify, 40–69 review, under 40 drop | 2 | Same thresholds | Keep |
| Already certified → stop | 2 | Not a stop rule | **Add** |
| Evidence loop: fetch another page only when a named fact is missing, at most 4 beyond the homepage | 2 | Reads a fixed set of pages | **Replace** |
| Decision-maker ladder; under ~50 people go to CTO or founder; nobody found → a person decides | 2 | Weighted role ranking | **Adjust** |
| Runs continuously | 2 | One run when the site opens | **Add** |
| Human gate: approve, edit, reject | 3 | Built (website and email) | Keep |
| Cold email through Gmail sign-in, not an email API | 3 | Gmail built with an app password | Move to Gmail OAuth |
| Save draft + final + context together | 3 | Built | Keep |
| Find lessons by words **and** meaning, top 5, nothing below a floor | 3 | Matches ICP fields only | **Add** |
| Disagreement score per segment per week | 3 | Built overall; not used to decide anything | Extend |
| Remove review only where it has converged, sample forever, bring it back when edits climb | 3 | Everything is reviewed | **Add** |
| Never email an existing customer: a fixed rule, not a lesson | 3 | **Missing** | **Add first** |
| Learn from replies, not only from edits | 3, 4 | Replies are stored, never learned from | **Add** |
| Reply agent: tools, state, retry table, caps, hand-off | 4 | Built on LangGraph | Keep, move to the worker |

Production gaps the sessions do not cover:

| Gap | Risk |
|---|---|
| No login on the API | Anyone who can reach it can read contacts and send email. Safe only because it runs on one laptop. |
| Work runs in threads inside the web server | A restart stops it; two copies of the server would do the work twice |
| Database and backend on a laptop | Off when the laptop is off |
| No version control, no automatic tests on change | No way back from a bad change |
| No cost or failure alerts | Failures are found by looking |

## 3. Architecture

```text
 Growth Lead ──► Next.js on Vercel ──(login)──► API service (FastAPI)
                                                   │ reads, approvals; no long work
                                                   ▼
                        ┌──────────── PostgreSQL ─────────────┐
                        │ business data · job queue · outbox   │
                        │ lessons + vectors · evals · audit    │
                        └───▲──────────────▲──────────────▲───┘
                            │              │              │
                     Pipeline worker   Reply worker   Scheduler
                     find, read, score, inbox, agent,  weekly intake,
                     contact, draft     meetings       weekly learning
                            │              │
        Hunter · company websites · Gemini · Gmail · Google Calendar · Zoho
```

**On free plans**, the same code runs in a smaller shape:

- **Weekly run:** a GitHub Actions schedule starts the pipeline worker every Monday, like the Growth Lead's Monday list. It
  can now reach the database, because the database is online.
- **Replies:** Resend calls the API when an email arrives, which wakes it up. No process has to stay on all day. A scheduled
  sweep catches anything a sleeping server missed.
- **API:** a free host that sleeps when idle, so the first page load is slow. Which host, and its limits, is confirmed in
  phase 1; until then the laptop can run it against the online database.
- **Backups:** the free database has none, so the weekly run also saves an encrypted export.
- **Moving to paid** changes settings and where the workers run, not the code.

Four choices, and why:

1. **The queue is a table in PostgreSQL.** Workers take jobs with `FOR UPDATE SKIP LOCKED`. At hundreds of companies a
   week there is no need for Kafka, Redis or Temporal, and a job and its result commit together.
2. **The pipeline stays a pipeline; only two places are agents.** The evidence loop and the reply agent choose their next
   step. Everything else follows a known order (Session 4: "build the simpler thing").
3. **Every email goes through an outbox.** It is recorded before it is sent. If a send times out and we cannot tell whether
   it left, it is **not** retried automatically: a missed email is cheaper than a duplicate.
4. **One client, no multi-tenancy.** Built for Sprinto. Adding clients later is a separate decision.

## 4. The five loops

| Loop | Runs | What it does | Limit |
|---|---|---|---|
| 1. Evidence | per company | A named fact is missing → fetch the page that usually has it | 4 extra pages, then flag |
| 2. Edit | per draft | Your edits become lessons; the 5 closest go into the next draft | Nothing below the relevance floor |
| 3. Reply | per reply | Understand, choose one action, check it, do it | 3 answers, 3 retries, then hand off |
| 4. Outcome | weekly | Compares what was sent with what happened, and **proposes** changes to the rubric, hooks and roles | You approve each change |
| 5. Eval gate | on every change | A new prompt, model or rubric must pass the eval set before it goes live | Automatic block |

```text
 find → score → draft → review → send → reply → meeting → held → deal
   ▲       ▲       ▲                       │        │        │      │
   │       │       └── loop 2: edits       └────────┴────────┴──────┘
   └───────┴────────── loop 4: outcomes, once a week ◄──────┘
```

**What makes loop 4 possible is attribution.** Every sent email keeps the versions behind it: rubric, prompt, model, hook
type, contact rung, lessons used and segment. Outcomes attach to that record.

**What loop 4 must not do is overreact.** At a 7.5% reply rate, 100 emails give about 7 replies. That is too few to say one
hook beats another. The system shows the sample size, stays silent below a minimum, and never changes itself.

## 5. Earning less review (Session 3)

Decided per segment, for example "Series B SaaS, CTO, no certification":

| Level | Review | Move up when | Fall back when |
|---|---|---|---|
| 0 | Every draft | 50+ reviewed, low disagreement for 3 weeks, no serious error | – |
| 1 | 1 in 3 | 100+ more, still low | Disagreement climbs, or one serious error |
| 2 | 1 in 10, for ever | – | Same |

Moving up always needs your click. High-stakes cases (large companies, new segments, low confidence) always stay at 0.

## 6. Fixed rules, checked by code before every send

- not an existing customer, not an open deal in Zoho, not opted out
- one person per company at a time; no second first-email to the same person
- every claim about the company has a stored source; no invented customers, numbers or links
- daily cap, business hours in the recipient's time zone
- a working way to opt out, honoured at once
- a global stop switch

## 7. Data

Keep the current tables. Add:

| Table | For |
|---|---|
| `jobs` | Queue: type, payload, status, attempts, run after, lease, unique key |
| `outbox` | Every outgoing email and its delivery state |
| `suppressions` | Customers, opt-outs, bounces, competitors |
| `outcomes` | reply, meeting booked, held, deal; linked to the send |
| `rubric_versions`, `prompt_versions` | What was live when |
| `lesson_embeddings` | pgvector, beside each lesson |
| `segment_autonomy` | Review level per segment and its history |
| `eval_cases`, `eval_runs` | The eval set and every result |
| `llm_calls` | Tokens, cost, latency, failures per step |
| `users` | Login and roles |

**Neon or Supabase: one, not both. Recommended: Supabase.** Both are PostgreSQL, so the current code and migrations work on
either. The reply worker checks the inbox every 30 seconds, which would keep a Neon database awake all month: roughly 180
compute hours at the smallest size against about 100 in the free plan. Supabase also includes login, which we need. Its free
plan has no backups and pauses after a week without use, so real prospect data needs the paid plan.

## 8. Build order

Each phase ends with something working, and can stop there.

| Phase | Builds | Done when |
|---|---|---|
| **0. Protect** | Git, a tagged demo version, automatic tests, separate development copy | The demo can be restored with one command |
| **1. Foundation** | Hosted database, login, API and worker split, job queue, outbox, suppressions, stop switch | Killing a worker mid-run loses nothing and sends nothing twice |
| **2. Sprinto's rules** | Six-signal rubric, certification stop, evidence loop, ladder, page cleaning and caching | Agrees with your verdict on a labelled set of companies |
| **3. Continuous run** | Weekly intake, review queue, caps, retries, alerts, cost per company | Two scheduled runs finish without anyone starting them |
| **4. Learning** | Meaning + word search for lessons, eval gate, your evals | A worse prompt is blocked automatically |
| **5. Outcomes** | Attribution, meeting-held and deal status from Zoho, weekly proposals, outcome dashboard | The dashboard shows meetings per 100 companies by segment |
| **6. Trust** | Review levels, sampling, tripwire | A segment moves up on evidence, and falls back in a test |

Reused as it is: scraper safety, scoring engine, drafting, review loop, reply agent, Google Calendar, Zoho and the website design.

Phases 5 and 6 are built and tested with simulated replies. Their numbers say nothing about real buyers until real sending
starts, and need weeks of it.

## 9. Limits to know about

- **Hunter** free plan is 50 credits a month. One run of 20 companies used several per shortlisted company, so the weekly run
  gets a credit budget and stops at it. Searching for companies costs no credits.
- **Gemini** refused calls during the rehearsal (busy, then rate-limited). On the free key the run is
  slower: calls are spaced out and retried.
- **Websites:** 11 of the first 20 could not be read. They are recorded and replaced, never forced (Session 2).
- **Gmail:** published limits are about 500 emails a day for a personal account. Keep well below, from a warmed-up work domain.
- **Privacy:** contacts are personal data (GDPR, India's DPDP). Needs a deletion route and a retention period.

## 10. Needed from you

1. A Supabase project (you create it; the connection string goes in `backend/.env`, never in the chat) and a private GitHub
   repository
2. The list of existing Sprinto customers, or confirmation that Zoho holds it (made-up ones are fine while sending is test-only)
3. Your evals, plus about 30 companies you would mark fit / not fit
4. Confirmation of the six-signal weights
5. Who needs to log in
