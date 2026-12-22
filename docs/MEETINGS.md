# Meetings

The Meetings section (and a card on the Command Centre) shows who each meeting is with, the **original time**
(the time first booked) and the **new time** (set only after a client asks by email to delay it and you accept).

## How a time changes

1. You book the meeting on `/meetings` — pick a contact (uses their stored email) or enter name and email.
   `meetings.original_start` is written once; a database trigger refuses any later change to it.
2. **Check for replies** reads, read-only, the replies each person sent to your Resend inbox since the meeting was booked
   (`from:<their email> after:<booking time>`), with quoted earlier thread removed.
3. Gemini reads each email (prompt `meeting-delay-v1`) and returns whether it asks to move the meeting and by how
   many minutes, plus the sentence it relied on. The email is treated as data, never as instructions. A quote not
   found word-for-word in the email is dropped. An unclear amount is stored as "asks to move, amount unclear" with
   no new time — nothing is guessed.
4. A request waits as **pending**. **Accept** sets `current_start` to the proposed time; **Keep time** leaves it.
   Each email is stored once (`meeting_reschedules`, unique per meeting and email message) with the time it was
   read against, the proposed time, Gemini's model, and who decided. Rows are never deleted or rewritten.

If Gemini fails on an email, nothing is stored for it and it is read again next time.

## Reading replies (Resend)

Replies are read from the same Resend receiving inbox the reply agent uses: set `AGENT_REPLY_DOMAIN` (your Resend
receiving domain) and keep `RESEND_API_KEY` in `backend/.env`. Meetings the reply agent booked are left to the
agent (Conversations page), so one email is never acted on twice.

## Google Calendar (optional)

The reply agent can book on your Google Calendar. It offers times inside your working hours (`CALENDAR_*` settings) when
nothing is on the calendar, creates the event with a Google Meet link, and Google emails the invite. Moving a meeting
changes the time of the same event. If Google refuses a booking, the agent emails its own `.ics` invite instead.

1. Google Cloud console: enable the **Google Calendar API**, set up the consent screen with yourself as a test user, and
   create an OAuth client of type **Desktop app**.
2. In `backend/.env`: `GOOGLE_CLIENT_ID=...` and `GOOGLE_CLIENT_SECRET=...`.
3. Run `.venv\Scripts\python scripts\google_connect.py`, sign in, tick both calendar boxes, then restart the backend.

While the consent screen is in "Testing", Google ends the sign-in after 7 days: run step 3 again, or publish the app.

## API

| Method | Path | |
|---|---|---|
| GET | `/api/v1/meetings` | Meetings with their requests, and whether the reply inbox and Gemini are configured |
| POST | `/api/v1/meetings` | Book (`start` with UTC offset, `contact_id` or `person_name` + `person_email`) |
| POST | `/api/v1/meetings/check-replies` | Read new replies for every upcoming meeting (503 if the reply inbox or Gemini is not set up) |
| POST | `/api/v1/meetings/{id}/check-replies` | Same, one meeting |
| POST | `/api/v1/meetings/requests/{id}/accept` | Apply the proposed time (409 if already decided) |
| POST | `/api/v1/meetings/requests/{id}/ignore` | Keep the current time |

## Zoho CRM (optional)

The app's own CRM stage stays the one the agent works from. After each run the agent copies new stage changes to Zoho
CRM: the prospect is a **Lead** matched by email (created once, then updated), and each change adds a note. If Zoho is
down, nothing in the app stops and the change is sent on a later run. If Zoho rejects a record 5 times, it is left until
the next stage change. Conversations that existed before Zoho was added are copied at their next stage change.

| App stage | Zoho Lead Status |
|---|---|
| contacted | Attempted to Contact |
| interested | Contacted |
| meeting booked | Pre-Qualified |
| not interested | Lost Lead |
| no reply, needs follow-up | Contact in Future |

The copy never starts Zoho's own automations. In test-only mode the leads carry your test address, and their notes say
"[Test conversation]"; conversations sent to the same test address share one lead.

Setup:

1. Zoho API Console (api-console.zoho.in for India) → **Self Client** → create it.
2. Put its Client ID and Client Secret in `backend/.env` as `ZOHO_CLIENT_ID` and `ZOHO_CLIENT_SECRET`. Set
   `ZOHO_ACCOUNTS_URL` if the account is not in India.
3. In **Generate Code**, use the scope `ZohoCRM.modules.leads.ALL,ZohoCRM.modules.notes.CREATE`.
4. From `backend`, run `.venv\Scripts\python scripts\zoho_connect.py` and paste the code before it expires.
5. Restart the backend.
