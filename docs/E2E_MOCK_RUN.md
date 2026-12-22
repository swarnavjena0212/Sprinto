# Reply agent: mock end-to-end run

Run 2026-12-22 10:53 UTC. Dummy companies, prospects, replies, mail, inbox and Calendly (Mon–Fri 10:00–18:00 IST open). Replies read by: **gemini-3.5-flash-lite**. Nothing was sent or booked.

Regenerate: `E2E_MOCK=1 pytest tests/test_e2e_mock.py -s -p no:warnings`

## 1 · Interested → offered times → picks one → booked

**Priya Raman** at **Northwind Pay** (priya@northwindpay.example)  
Expected: times offered, then option B booked in Calendly, CRM = meeting booked

**→ Agent emails** — Cold email sent to priya@northwindpay.example

> Hi Dana,
>
> Saw that Ledgerline is hiring a GRC analyst to own SOC 2 readiness. Teams at your stage often lose weeks to evidence collection before the first audit.
>
> Sprinto automates evidence collection and control monitoring, so audits take weeks instead of months.
>
> Would a 20-minute call next week be useful to compare notes on your audit plan?
>
> Best,
> Sam

**← Prospect replies**

> Hi Sam, thanks for this. Timing is good, we're kicking off SOC 2 next quarter. Happy to have a quick call, what does your week look like?

- 🧠 Decision: reply is **interested** → asks for `check_calendar` — _The prospect is interested and asked for our availability, so we need to check the calendar for free slots._
- `calendar_checked` check_calendar(next free slots) → slots
- 🧠 Decision: reply is **interested** → asks for `propose_time` — _Since the calendar check returned free slots and the prospect is interested, we now propose these times._
**→ Agent emails** — Sent the times email to priya@northwindpay.example

> Hi Priya,
>
> Thanks for getting back to me. Here are a few times that work on my side:
>
>   A)  Wed 23 Dec, 16:30–17:00 IST
>   B)  Thu 24 Dec, 17:30–18:00 IST
>   C)  Fri 25 Dec, 13:30–14:00 IST
>
> Just reply with the letter or the time that suits you, or suggest another time and I'll find something close.
>
> Best,
> Growth Lead

- 🧠 Decision: reply is **interested** → asks for `done` — _The proposed times have already been sent to the prospect._
- `crm_updated` CRM: Northwind Pay → interested
**← Prospect replies**

> Option B works for me. See you then.

- 🧠 Decision: reply is **interested** → asks for `book_meeting` (option B) — _The prospect accepted Option B, so we are booking the meeting for that time._
**→ Agent emails** — Sent the booking confirmation to priya@northwindpay.example

> Hi Priya,
>
> Booked: Thu 24 Dec, 17:30–18:00 IST. Calendly has sent you the calendar invite.
>
> Join link: https://meet.google.com/demo-abcd-efg
> Need a different time? https://calendly.com/reschedulings/demo
>
> Looking forward to it.
>
> Best,
> Growth Lead

- `meeting_booked` Booked Thu 24 Dec, 17:30–18:00 IST
- 🧠 Decision: reply is **interested** → asks for `update_crm` — _The meeting is booked, so the CRM needs to be updated with the meeting details._
- `crm_updated` CRM: Northwind Pay → meeting booked
- 🧠 Decision: reply is **interested** → asks for `done` — _The meeting is booked and logged, so the turn is complete._

**Outcome**

| conversation | CRM stage | meeting | reply_status | meeting_status | reply_round | crm_logged |
|---|---|---|---|---|---|---|
| booked | meeting_booked | Thu 24 Dec, 17:30–18:00 IST | interested | confirmed | 0 | True |

## 2 · Not interested → lead closed

**Marcus Lee** at **Quarry Health** (marcus@quarryhealth.example)  
Expected: no email back, conversation closed, CRM = not interested

**→ Agent emails** — Cold email sent to marcus@quarryhealth.example

> Hi Dana,
>
> Saw that Ledgerline is hiring a GRC analyst to own SOC 2 readiness. Teams at your stage often lose weeks to evidence collection before the first audit.
>
> Sprinto automates evidence collection and control monitoring, so audits take weeks instead of months.
>
> Would a 20-minute call next week be useful to compare notes on your audit plan?
>
> Best,
> Sam

**← Prospect replies**

> Thanks, but we already went with Vanta last year and we're happy. Please take me off your list.

- 🧠 Decision: reply is **not_interested** → asks for `update_crm` — _The prospect stated they are happy with a competitor and asked to be removed, so the CRM must be updated._
- `crm_updated` CRM: Quarry Health → not interested
- 🧠 Decision: reply is **not_interested** → asks for `done` — _The CRM is already updated for the not-interested response, so the conversation is done._
- `ended` Marcus Lee is not interested.

**Outcome**

| conversation | CRM stage | meeting | reply_status | meeting_status | reply_round | crm_logged |
|---|---|---|---|---|---|---|
| not_interested | not_interested | — | not_interested | unscheduled | 0 | True |

## 3 · Interested → counter-proposes → new times → booked

**Elena Varga** at **Brightline Data** (elena@brightlinedata.example)  
Expected: Friday ~15:00 checked; booked directly if open, else nearest times offered and one booked

**→ Agent emails** — Cold email sent to elena@brightlinedata.example

> Hi Dana,
>
> Saw that Ledgerline is hiring a GRC analyst to own SOC 2 readiness. Teams at your stage often lose weeks to evidence collection before the first audit.
>
> Sprinto automates evidence collection and control monitoring, so audits take weeks instead of months.
>
> Would a 20-minute call next week be useful to compare notes on your audit plan?
>
> Best,
> Sam

**← Prospect replies**

> Sounds interesting. When could we talk?

- 🧠 Decision: reply is **interested** → asks for `check_calendar` — _The prospect is interested in talking, so I need to check the calendar for available slots._
- `calendar_checked` check_calendar(next free slots) → slots
- 🧠 Decision: reply is **interested** → asks for `propose_time` — _The calendar has been checked and I am proposing the available slots to the prospect._
**→ Agent emails** — Sent the times email to elena@brightlinedata.example

> Hi Elena,
>
> Thanks for getting back to me. Here are a few times that work on my side:
>
>   A)  Wed 23 Dec, 16:30–17:00 IST
>   B)  Thu 24 Dec, 17:30–18:00 IST
>   C)  Fri 25 Dec, 13:30–14:00 IST
>
> Just reply with the letter or the time that suits you, or suggest another time and I'll find something close.
>
> Best,
> Growth Lead

- 🧠 Decision: reply is **interested** → asks for `done` — _The times have already been proposed, so the turn is complete._
- `crm_updated` CRM: Brightline Data → interested
**← Prospect replies**

> None of those slots work for me unfortunately, I'm travelling. Could we do Friday afternoon instead, say around 3pm?

- 🧠 Decision: reply is **counter_proposed** → asks for `check_calendar` (2026-12-25T15:00) — _Checking if the prospect's requested counter-proposal time is free._
- `calendar_checked` check_calendar(Fri 25 Dec, 15:00–15:30 IST) → free
- 🧠 Decision: reply is **counter_proposed** → asks for `book_meeting` (2026-12-25T15:00) — _The prospect proposed a specific time that check_calendar just reported free, so we are booking the meeting._
**→ Agent emails** — Sent the booking confirmation to elena@brightlinedata.example

> Hi Elena,
>
> Booked: Fri 25 Dec, 15:00–15:30 IST. Calendly has sent you the calendar invite.
>
> Join link: https://meet.google.com/demo-abcd-efg
> Need a different time? https://calendly.com/reschedulings/demo
>
> Looking forward to it.
>
> Best,
> Growth Lead

- `meeting_booked` Booked Fri 25 Dec, 15:00–15:30 IST
- 🧠 Decision: reply is **counter_proposed** → asks for `update_crm` — _The meeting has been successfully moved on the calendar, so the CRM now needs to be updated with this new time._
- `crm_updated` CRM: Brightline Data → meeting booked
- 🧠 Decision: reply is **counter_proposed** → asks for `done` (2026-12-25T15:00) — _The meeting has been successfully moved and updated in the CRM._

**Outcome**

| conversation | CRM stage | meeting | reply_status | meeting_status | reply_round | crm_logged |
|---|---|---|---|---|---|---|
| booked | meeting_booked | Fri 25 Dec, 15:00–15:30 IST | counter_proposed | confirmed | 1 | True |

## 4 · Interested → times offered → goes silent → handed to the Growth Lead

**Tom Becker** at **Fennel Logistics** (tom@fennellogistics.example)  
Expected: after the 72 h window with no answer, handed off; CRM = needs follow-up

**→ Agent emails** — Cold email sent to tom@fennellogistics.example

> Hi Dana,
>
> Saw that Ledgerline is hiring a GRC analyst to own SOC 2 readiness. Teams at your stage often lose weeks to evidence collection before the first audit.
>
> Sprinto automates evidence collection and control monitoring, so audits take weeks instead of months.
>
> Would a 20-minute call next week be useful to compare notes on your audit plan?
>
> Best,
> Sam

**← Prospect replies**

> Could be useful. Send me a few times?

- 🧠 Decision: reply is **interested** → asks for `check_calendar` — _The prospect is interested and asked for meeting times, so I need to check the calendar for available slots._
- `calendar_checked` check_calendar(next free slots) → slots
- 🧠 Decision: reply is **interested** → asks for `propose_time` — _The calendar has been checked and free slots are available to propose to the prospect._
**→ Agent emails** — Sent the times email to tom@fennellogistics.example

> Hi Tom,
>
> Thanks for getting back to me. Here are a few times that work on my side:
>
>   A)  Wed 23 Dec, 16:30–17:00 IST
>   B)  Thu 24 Dec, 17:30–18:00 IST
>   C)  Fri 25 Dec, 13:30–14:00 IST
>
> Just reply with the letter or the time that suits you, or suggest another time and I'll find something close.
>
> Best,
> Growth Lead

- 🧠 Decision: reply is **interested** → asks for `done` — _Times have already been successfully proposed to the prospect._
- `crm_updated` CRM: Fennel Logistics → interested
- `timed_out` Follow-up window passed with no reply
- `handed_off` Handed off to the Growth Lead: Tom Becker went silent after being offered times.
- `crm_updated` CRM: Fennel Logistics → needs follow up

**Outcome**

| conversation | CRM stage | meeting | reply_status | meeting_status | reply_round | crm_logged |
|---|---|---|---|---|---|---|
| handed_off | needs_follow_up | — | interested | pending_confirmation | 0 | True |

## 5 · Booked → asks to move it → moved (new event booked, old one cancelled)

**Sara Okafor** at **Atlas Freight** (sara@atlasfreight.example)  
Expected: the meeting moves a day later; Calendly books the new time and cancels the old event

**→ Agent emails** — Cold email sent to sara@atlasfreight.example

> Hi Dana,
>
> Saw that Ledgerline is hiring a GRC analyst to own SOC 2 readiness. Teams at your stage often lose weeks to evidence collection before the first audit.
>
> Sprinto automates evidence collection and control monitoring, so audits take weeks instead of months.
>
> Would a 20-minute call next week be useful to compare notes on your audit plan?
>
> Best,
> Sam

**← Prospect replies**

> Yes, let's talk. Send over some times.

- 🧠 Decision: reply is **interested** → asks for `check_calendar` — _The prospect is interested and asked for times, so I need to check the calendar for available slots._
- `calendar_checked` check_calendar(next free slots) → slots
- 🧠 Decision: reply is **interested** → asks for `propose_time` — _The calendar has been checked and free slots are available to send to the prospect._
**→ Agent emails** — Sent the times email to sara@atlasfreight.example

> Hi Sara,
>
> Thanks for getting back to me. Here are a few times that work on my side:
>
>   A)  Wed 23 Dec, 16:30–17:00 IST
>   B)  Thu 24 Dec, 17:30–18:00 IST
>   C)  Fri 25 Dec, 13:30–14:00 IST
>
> Just reply with the letter or the time that suits you, or suggest another time and I'll find something close.
>
> Best,
> Growth Lead

- 🧠 Decision: reply is **interested** → asks for `done` — _The times have been successfully sent to the prospect, waiting for their choice._
- `crm_updated` CRM: Atlas Freight → interested
**← Prospect replies**

> A is perfect.

- 🧠 Decision: reply is **interested** → asks for `book_meeting` (option A) — _The prospect accepted the proposed time slot A, so we are booking the meeting._
**→ Agent emails** — Sent the booking confirmation to sara@atlasfreight.example

> Hi Sara,
>
> Booked: Wed 23 Dec, 16:30–17:00 IST. Calendly has sent you the calendar invite.
>
> Join link: https://meet.google.com/demo-abcd-efg
> Need a different time? https://calendly.com/reschedulings/demo
>
> Looking forward to it.
>
> Best,
> Growth Lead

- `meeting_booked` Booked Wed 23 Dec, 16:30–17:00 IST
- 🧠 Decision: reply is **interested** → asks for `update_crm` — _The meeting is booked and now we must log the outcome in the CRM._
- `crm_updated` CRM: Atlas Freight → meeting booked
- 🧠 Decision: reply is **interested** → asks for `done` — _The meeting is booked and logged, so the turn is complete._
**← Prospect replies**

> Something came up, sorry. Could we move it to the same time the next day, Thursday 24 December at 16:30?

- 🧠 Decision: reply is **counter_proposed** → asks for `check_calendar` (2026-12-24T16:30) — _The prospect asked to reschedule the meeting to a new time, so we must check if that slot is free._
- `calendar_checked` check_calendar(Thu 24 Dec, 16:30–17:00 IST) → free
- 🧠 Decision: reply is **counter_proposed** → asks for `book_meeting` (2026-12-24T16:30) — _The prospect asked to move the meeting to a new time that is confirmed free on the calendar._
**→ Agent emails** — Sent the booking confirmation to sara@atlasfreight.example

> Hi Sara,
>
> Moved to: Thu 24 Dec, 16:30–17:00 IST. Calendly has sent you the calendar invite.
>
> Join link: https://meet.google.com/demo-abcd-efg
> Need a different time? https://calendly.com/reschedulings/demo
>
> Looking forward to it.
>
> Best,
> Growth Lead

- `meeting_booked` Moved to Thu 24 Dec, 16:30–17:00 IST
- 🧠 Decision: reply is **counter_proposed** → asks for `update_crm` (2026-12-24T16:30) — _The meeting has been successfully moved on the calendar, so the CRM now needs to be updated with the new time._
- `crm_updated` CRM: Atlas Freight → meeting booked
- 🧠 Decision: reply is **counter_proposed** → asks for `done` — _The meeting has been successfully moved and logged in the CRM._

**Outcome**

| conversation | CRM stage | meeting | reply_status | meeting_status | reply_round | crm_logged |
|---|---|---|---|---|---|---|
| booked | meeting_booked | Thu 24 Dec, 16:30–17:00 IST | counter_proposed | confirmed | 1 | True |

## 6 · Out-of-office auto-reply → handed to the Growth Lead

**Ravi Shah** at **Kestrel Labs** (ravi@kestrellabs.example)  
Expected: not treated as interest or a no; handed off for a person to decide

**→ Agent emails** — Cold email sent to ravi@kestrellabs.example

> Hi Dana,
>
> Saw that Ledgerline is hiring a GRC analyst to own SOC 2 readiness. Teams at your stage often lose weeks to evidence collection before the first audit.
>
> Sprinto automates evidence collection and control monitoring, so audits take weeks instead of months.
>
> Would a 20-minute call next week be useful to compare notes on your audit plan?
>
> Best,
> Sam

**← Prospect replies**

> I am out of the office until 5 January with limited access to email. For urgent matters please contact ops@kestrellabs.example.

- 🧠 Decision: reply is **unclear** → asks for `hand_off` — _The prospect is out of the office, so the conversation requires human intervention._
- `handed_off` Handed off to the Growth Lead: The prospect is out of the office, so the conversation requires human intervention.
- `crm_updated` CRM: Kestrel Labs → needs follow up

**Outcome**

| conversation | CRM stage | meeting | reply_status | meeting_status | reply_round | crm_logged |
|---|---|---|---|---|---|---|
| handed_off | needs_follow_up | — | no_reply | unscheduled | 0 | True |
