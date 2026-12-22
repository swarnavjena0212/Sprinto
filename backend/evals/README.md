# Evals

An eval is a test for the AI. You give it a made-up situation, you say what a good result looks like, and code checks
what comes back. Nothing here sends an email, books a meeting, or touches the live database.

| Area | What it checks | Uses the AI | Cases |
|---|---|---|---|
| `replies` | How the agent reads a prospect's email and what it does next, including booking and moving meetings | yes | `cases.jsonl` |
| `icp` | Whether a company is a good fit | yes | `cases_icp.jsonl` |
| `email` | The first personalised email | yes | `cases_email.jsonl` |
| `research` | What is picked up from a company's website | no | `cases_research.jsonl` |
| `failures` | What happens when a tool or the AI breaks, and which step comes next | no | `cases_failures.jsonl` |

Two things are not covered: the "no reply for a while" timers, and real calls to Google Calendar, Resend, Gmail or Zoho.

## Run it

Open a terminal in the `backend` folder. In PowerShell, first type this once:

```powershell
$env:PYTHONPATH = "."
```

Then run everything:

```powershell
.venv/Scripts/python evals/run.py
```

Other ways to run it:

```powershell
.venv/Scripts/python evals/run.py --area replies
.venv/Scripts/python evals/run.py --category "asks the price"
.venv/Scripts/python evals/run.py --id move-15 --repeat 3
.venv/Scripts/python evals/run.py --today 2026-12-23
.venv/Scripts/python evals/run.py --check
```

`--repeat` asks the same thing several times to see if the answers are steady. `--today` pretends it is another day.
`--check` only looks for typing mistakes in the case files and makes no AI calls.

**Do not run the evals during the demo, or just before it.** They use the same AI key as the live reply agent. On 22
December 2026 a run used up the calls allowed per minute, and the live agent could not answer for about a minute.

There is also a limit per day: 500 calls on the free plan for this model, shared with the live agent. A full run makes at
least 64 calls, and every retry counts too. On 22 December 2026 the day's calls ran out. When that happens every case
gets "no answer" until the next day, so stop the run.

To leave room for the live agent, the evals make one AI call at a time with a short pause between calls, and stop for a
minute if the AI says "too many calls". Expect a full run to take 6 minutes or more.

## Read the results

Each run saves two files in `evals/results/`: a `.md` file to read and a `.json` file with every detail. Names ending
in `_part` are runs of only some cases.

- **No answer** means the AI was overloaded. It is not counted as right or wrong.
- **Your call** means people could disagree about the right result, so decide what you want first.
- The replies area checks the agent's first decision. The app has more safety checks after it: for example, it refuses
  to send an invented price and asks the AI again.
- Code cannot spot every made-up claim. Read "What it wrote" at the end of the report.

## Add a case

Copy a line in the right case file, change it, and give it a new `id`. Each case is one line with four parts:

1. **Input**: the situation, such as `email`.
2. **Expected output**: what should come back, such as `status` and `tool`. A list means any of them is fine.
3. **Assertion**: the exact check. It is worked out from the expected output and shown in the report.
4. **Severity**: `critical` (would harm a customer or the demo), `major` or `minor`.

`type` is `normal`, `edge` (unusual) or `failure` (something is broken or hostile).

```json
{"id": "move-10", "category": "moves a meeting by an amount", "severity": "critical", "type": "normal", "state": "booked +2 15:00", "email": "Can we start 10 minutes later?", "status": ["counter_proposed"], "tool": ["check_calendar"], "shift": 10}
```

For replies:

- `state` is where the conversation is: leave it out for a first reply, `offered` when options A, B and C were sent, or
  `booked +2 15:00` for a meeting at 15:00 on the 2nd working day from today.
- `when` is the time that should come out, such as `+2 15:15`, `tomorrow 11:30`, `+3 10:00 Europe/London`, or just `+3`
  for a day. `shift` is minutes to move (minus means earlier). `label` is the option they picked.
- In the email text, `{day+2}` becomes a weekday name and `{date+2}` a date, so cases never go out of date.
- `answer_must` and `answer_never` are words the answer has to have, or must not have.
- `debatable` marks a case as your call and says why.

## After a fix

Run only the cases that did not pass last time, not everything:

```powershell
.venv/Scripts/python evals/run.py --failed
```

That uses the newest saved run. To use another one, add its `.json` file after `--failed`.

Then run wording the fix was not made for, so you know it was not a lucky match:

```powershell
.venv/Scripts/python evals/run.py --area replies --cases evals/cases_fresh.jsonl
```

Once you have fixed something because of a fresh case, move that case into `cases.jsonl` and write a new fresh one.
