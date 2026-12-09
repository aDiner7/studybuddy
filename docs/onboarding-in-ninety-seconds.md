# Onboarding in ninety seconds

Proposal, 2026-09-16. Not a decision: nothing here is built or settled.
Read with `docs/hosted-behavior.md` §3 (what the setup page does today)
and `tasks/trial-bugs-2026-09-15.md` D3 (the roommate's verdict:
"onboarding needs a lot of work").

## 1. The target, stated precisely

"Sixty to ninety seconds" cannot mean everything connected. It means
**time to first value**: from the site's button to a dashboard that
shows the student's own courses and deadlines. Everything else (payment,
calendar, agent, timetable, Google) is done later, one tap at a time,
from a dashboard that already has something on it.

That is how the products people cite as fast actually do it:

| Product | What they do | What it buys |
|---|---|---|
| Duolingo | a whole lesson before the signup form | +20% daily actives from delaying signup alone |
| Linear | about seven steps, sixty seconds, no tour, no tooltips | the benchmark everyone quotes |
| Notion | one question ("what for?") that changes the workspace | 55% completion against a 20-30% industry norm |
| Calendly | onboarding ends with a real shareable link | the artifact is the proof it worked |
| Cursor, Comet | one-click import of what the user already has | the product is full on first open |
| Productboard | first checklist item pre-ticked | momentum (endowed progress) |
| Superhuman | concierge cut from 90 to 30 minutes, kept | the hard step stays, everything around it goes |

Benchmarks: top-quartile products activate 40%+ of signups with time to
value under five minutes; each extra form field costs completion; the
30-day full-onboarding completion rate across apps is about 8%. The
lesson is not "make it shorter" but "put the value before the asks".

## 2. What the student does today, timed

The hosted setup page, counted as a first-timer on a laptop:

| # | Step | Time | Why it is there |
|---|---|---|---|
| 1 | Continue with Google | 10 s | needed |
| 2 | Subscribe, $15, Stripe checkout | 60-90 s | listed as step 2, before any value |
| 3 | Canvas token: open settings, scroll, New Access Token, purpose, Generate, copy, back, paste, Connect | 60-120 s | the irreducible step |
| 4 | Wait for the first run, refresh | 2-5 min | the aha, delayed |
| 5 | Create the feed, copy the URL, open a calendar app, find "subscribe by URL", paste | 90-180 s | value only visible tomorrow |
| 6 | Connect an agent: Muse account, paste a 400-word prompt, approve; or Claude's connector dialog on a paid plan | 2-5 min | nothing to draft yet on day one |
| 7 | Timetable: paste a prompt into Claude, sign in to the registrar, let it read the page | 3-5 min | Classes tab is empty without it |

Ten to twenty minutes before anything looks like a product, with the
credit card asked for at minute one. The spec's "under fifteen minutes"
is the wrong number to be proud of. The signup page also still says "the
first run lands the next morning", which decision 2026-09-15 made false.

## 3. The proposed flow

Three screens, no form fields, one paste.

**Screen 1: Continue with Google.** As today. Nothing else on the page.

**Screen 2: the Canvas paste.** One button, "Open Canvas settings",
opens the university's token page in a new tab. Under it, not a numbered
list but a ten-second looping screen recording of the three presses
(scroll, New Access Token, Generate). One big field that says "Paste the
token here". Pasting submits: no Connect button, the page reacts to the
paste event (the cleaner already accepts a label, quotes, a newline).
Everything else on the page goes. Time: 45-60 s. This is the Superhuman
move: keep the hard step, strip everything around it.

**Screen 3: your courses, now.** The token check already calls
`/users/self`; add one `GET /courses` in the same request and render the
course list on the reply, before the `now` job has started. The student
sees their own classes within a second of pasting. Under the list a
progress line fills as the job lands each piece (deadlines, syllabi,
calendar), the way a fresh Cursor shows the imported extensions. The
"Open your dashboard" button is live from this moment. Time: 5 s.

Total: about 60-80 s from the site to a dashboard with courses on it,
deadlines within the next few minutes.

**After the dashboard, one tap each, in order of value, on the day it
matters:**

1. *Calendar.* The feed is created on first run without asking. The Today
   tab offers "Add to iPhone calendar" (a `webcal://` link, one tap and a
   confirm on iOS and macOS) and "Add to Google Calendar" (the
   `calendar.google.com/calendar/r?cid=<feed url>` link, one tap and
   a confirm). No copying, no "shown once" URL. Rotate stays in Settings.
2. *Pay.* Superseded 2026-09-25 (*A free week, card first*): the free
   week is step 3 of setup, straight after Canvas, the card taken at
   Stripe and nothing charged for seven days. Nothing is drafted for an
   account that has not started it; the dashboard shows what Canvas
   already knew. (Was: the subscribe button after the first run.)
3. *Agent.* Offered the first time the night stages an item: "6 items are
   waiting for your agent" is a better prompt than a menu on day one.
   The Muse path stays one paste; the Claude path stays the connector
   dialog until the Anthropic directory listing (launch to-do 9) makes it
   one press. Submission has moved to `claude.com/docs/connectors`; the
   listing is what turns three presses into one and it costs no code.
4. *Timetable.* Prefilled from the section's pooled meeting times where
   any earlier student in the section supplied them (spec §3.5 already
   says so); the registrar read is offered as "confirm your times" only
   when nothing is pooled.
5. *Profile.* No questions at signup. Target grade defaults; the one
   Notion-style question worth asking ("what would you do with five
   hours a week?") lives on Settings, not in the way.

## 4. What this changes in code

Small, and nothing in the night:

- `onboarding.py`: `signup()` becomes one button; `render()` shows only
  the current step until Canvas is linked; the calendar and agent steps
  move under the dashboard's own prompts.
- `app.py` `/onboarding/canvas`: fetch courses on the successful proof and
  render them; `coast.js`: submit on paste.
- Feed: created by the first `now` run (or on link), not by a button;
  two links on Today built from the feed URL. The URL is still shown once
  in Settings for other calendar apps.
- Billing: the checkout link moves from setup step 2 to a dashboard
  banner shown once the first run has finished.
- Site: the signup copy loses "under fifteen minutes; the first run
  lands the next morning".
- A screen recording of the Canvas presses (author's own account, token
  blurred), served as a looping video on screen 2.
- Funnel timestamps on the student row: signed in, token linked, first run
  finished, feed added, paid, agent connected. Without these the ninety
  seconds is a claim, not a measurement, and the trial protocol's stopwatch
  is the only instrument.

## 5. What cannot be shortened, and one risk

The Canvas token is the floor. Canvas OAuth needs a developer key, which
only the institution's admin can create and enable (locked decision 1
stands; YU will not do it for a student's tool). Every non-technical
student therefore does the three presses once. The recording and the
auto-submit make that under a minute; nothing makes it zero.

The risk: universities have started removing the student's ability to
make a token at all (UW-Madison did, November 2025; students there file
a request). If YU follows, the hosted product has no way in without a
developer key, and decision 1 has to be reopened. Worth a line in the
launch to-do, not action now.

## 6. What to measure before believing it

Run the trial protocol from `docs/onboarding.md` §4 unchanged: a timer,
no help, every question a bug. Success is three students, none of them
technical, from the site's button to a dashboard with courses in under
ninety seconds, and the calendar on their phone in two taps afterwards.

Sources read for §1: Appcues, "Best user onboarding examples (2026)";
Userpilot and Gatilab on time to value; Perspective AI's 2026 activation
benchmarks; Business of Apps on 30-day completion; Instructure's OAuth2
and developer-key docs; UW-Madison IT on the student token change;
Anthropic's connectors-directory FAQ.
