# Project Overview — Sprinto AI Lead Discovery & Outreach Intelligence Platform

> **How to read this document.** Every statement is tagged with where it comes from:
>
> - **[Case]** — stated in the case study *"The Monday List"* (Masters' Union, PGP AIAS).
> - **[Map]** — shown in the *Components Map — Lead Discovery & Outreach Automation* slide.
> - **[Rec]** — our own technical recommendation or interpretation. Not a source requirement; open to change.

---

## 1. Sprinto's business

- **[Case]** Sprinto sells software that automates compliance certification — **SOC 2, ISO 27001 and GDPR** — to SaaS companies.
- **[Case]** For its customers, a certificate is not a nice-to-have: it is what a large customer's security team asks for before signing, and the thing that stalls a deal until it arrives.

## 2. Target customer (Ideal Customer Profile)

- **[Case]** A **SaaS company, roughly Series A to Series C**, that is either:
  - getting ready for a compliance audit, **or**
  - under pressure from its enterprise customers to get certified.
- **[Case]** Nobody at Sprinto has written down what this looks like *on a public page* (website, careers page, trust page). The Growth Lead must define fit in **publicly checkable terms** and be able to **defend** why any company made the list.
- **[Map]** The Components Map splits fit into two rubrics:
  - **Stage 1 rubric:** Series A–C, B2B software / SaaS.
  - **Stage 2 ICP rubric:** security, compliance, enterprise and hiring signals.
- **[Map]** **POC (point of contact) rubric:** Chief Compliance Officer / Head of Compliance / Security Officer / Head of Security → else CTO → else CEO.

## 3. The current manual process

**[Case]** Every Monday a list of company websites arrives. For each company the Growth Lead:

1. Reads enough of the site to decide whether it is a Sprinto fit.
2. Works out **who would care** — not always the person with the nearest title.
3. Finds that person's email.
4. Learns enough about them to write something that could not have been sent to anyone else.
5. Writes the first email, then re-reads and edits it before sending.

After sending **[Case]**:

6. Triages replies: interested, polite/impolite no, no answer (follow up? when? when to stop?), and deceptive replies (out-of-office, one-word answers, questions about products Sprinto does not sell).
7. For interested prospects, schedules a 30-minute intro call — weekdays, 10:00–18:00 IST, never back to back — handles counter-proposals and silence.
8. Adds the call to the calendar, sends the invite, and updates the company's status in Sprinto's CRM.

## 4. Problems and inefficiencies

| Problem | Evidence | Source |
|---|---|---|
| Time cost | 15–20 min per company × 8–15 companies/week ≈ 2–5 hours of research and drafting | [Case] |
| Quality decay | Monday's emails are sharp; Friday's are tired. Lower-list companies get a worse version of the Growth Lead, not because they are worse fits | [Case] |
| Undefined, undefendable ICP | Fit criteria are not written down in checkable terms | [Case] |
| Post-send busywork | Reply triage, scheduling, calendar, invites and CRM updates "eat the hours" meant for calls | [Case] |
| Lost corrections | The same edits recur (generic opener, pitch too early, ask too long) and every fix "disappears the moment you hit send" | [Case] |

## 5. What the Growth Lead wants

**[Case]** In her words (paraphrased): hand it a list of websites and have it

1. decide which companies are worth her time,
2. find the right person at each,
3. write an email she'd put her name on — **she reads every email before it goes**,
4. handle the replies and get calls onto her calendar,
5. learn from her edits so she stops fixing the same things.

## 6. Expected role of AI agents

- **[Case]** Do the legwork (research, qualification, person-finding, drafting) consistently across the whole list, so company #15 gets the same quality as company #1.
- **[Case]** The human stays the final gate on every outbound email.
- **[Map]** AI (Gemini) is used at the **qualification decision** ("is there enough evidence?") inside a bounded scraping loop. Everything else on the map — scheduling, scraping, de-duplication, contact lookup, storage — is a system/deterministic step.
- **[Rec]** AI should also be used for evidence summarisation, buying-signal reasoning and draft writing (case-driven), but never for sending.

## 7. The workflow in the Components Map

**[Map]** A daily automation, laid out as `ACTOR → TRIGGER → INPUT → CONTEXT → PROCESSING → AI → OUTPUT`:

1. **Trigger:** daily cron at 8 AM on weekdays.
2. **Discovery:** read TechCrunch, Dealroom and Google News RSS → apply the Stage 1 rubric → shortlist 10 companies and remove duplicates.
3. **Research loop (per company):** scrape homepage (request, parse, clean) → extract data → **AI: "Is there enough evidence?"**
   - *not a fit* → **Drop**
   - *needs_more_info* → fetch another page (careers, trust, pricing) → extract again
   - *limit reached* (max 4 extra pages per company) → **Flag for human**
   - *enough evidence* → continue
   - "Enough", the limit and the fallback are set by the Growth Lead in an **Evidence Map**.
   - Stage 2 inputs: G2, Indeed, Wellfound, Greenhouse and the company website.
4. **Contacts:** find contacts via the **Hunter.io API** using the POC role hierarchy.
5. **Store:** save all relevant data for ICP-fit companies in the database.
6. **Output:** a **daily record** on the dashboard — ICP-fit companies with POC email, evidence and status.

## 8. Scope of the source material vs this project

| Capability | In case study | In Components Map | In our roadmap |
|---|---|---|---|
| Company discovery | Implied (list arrives Mondays) | Yes (RSS, daily) | Phase 2 |
| ICP qualification with evidence | Yes | Yes | Phase 3–4 |
| Buying signals | Yes ("getting ready for audit", "enterprise pressure") | Yes (Stage 2 signals) | Phase 5 |
| Decision-maker + email | Yes | Yes (Hunter.io) | Phase 6 |
| Personalised first email | Yes | **No** | Phase 7 |
| Human review before send | Yes | No | Phase 8 |
| Learning from edits | Yes | No | Phase 9 |
| Reply handling, follow-ups | Yes | No | **Not yet planned** — see open questions |
| Call scheduling, calendar, CRM update | Yes | No | **Not yet planned** — see open questions |

## 9. Known tensions in the source material

- **Input source.** **[Case]** says a list of websites *arrives* each Monday and is handed to the system. **[Map]** says a *daily cron* discovers companies from RSS feeds. **[Rec]** Support both: an RSS discovery job *and* a manual "submit a list of websites" entry point feeding the same pipeline.
- **Cadence.** Weekly list (Case) vs daily run (Map). **[Rec]** Make the schedule configurable; default to the Map's weekday 8 AM.
- **Volume.** Case: 8–15 companies/week. Map: shortlist 10 companies/day. **[Rec]** Make the shortlist size configurable.
