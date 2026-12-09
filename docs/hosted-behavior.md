# Coast hosted — how the program behaves

**Written:** 2026-09-07 · **Status:** draft for Ari's approval
**Reads with:** `docs/hosted-prd.md` (what and why), `docs/hosted-roadmap.md` (when)

This is the behaviour spec: what happens, in what order, on each surface,
and what the student sees when something fails. Each numbered rule is
meant to become a test.

## 1. Actors and surfaces

| Actor | Where it runs | What it does |
|---|---|---|
| **Coast server** | Ari's host | Sign-in, storage, Canvas ingest, extraction cache, calendar feed, nightly staging, dashboard, connector, billing |
| **Student's Claude** | the student's Claude app on their plan | Onboarding session (registrar read), the night an hour after Coast's own run (03:00 by default, the student's zone), a cloud routine since 2026-09-17 (notes, quizzes, mock exams, drafts) |
| **Recordings helper** | student's machine, optional | Transcribes lecture audio locally, posts the transcript |
| **Google** | external | Sign-in identity; opt-in Docs and Calendar mirror |
| **Canvas** | the university's instance | Source of courses, assignments, files, scores |
| **Stripe** | external | Payment Link, webhook |

Nothing else runs on the student's side. There is no repo, no `.env`, no
launchd or Task Scheduler job.

## 2. Accounts and sign-in

1. Sign-in is Google with the basic profile scope only. One Coast account
   per Google identity. No password exists anywhere.
2. A session is a signed, HttpOnly, SameSite cookie, 30 days, revoked on
   sign-out and on account deletion.
3. An account has one of four states: `waitlist` (signed in, not paid),
   `active`, `expired` (read-only), `deleted`. Transitions: Stripe webhook
   or Ari's comp command `waitlist → active` and `expired → active`; expiry date passing
   `active → expired`; 30 days in `expired`, or an explicit request,
   `→ deleted`. State and expiry move only through a billing door; the
   student's own connection cannot write them. A deleted identity that
   signs in again starts over as `waitlist`. The explicit request is the
   Settings form (2026-09-14): the student types their sign-in email;
   Coast revokes the Google grant, every connector and helper token,
   sends Canvas a DELETE for the token by its hint, then removes the
   student row through a definer door and every private table cascades.
   The export beside it (`/settings/export`) is one zip: a JSON file per
   private table that holds no secret, and each submission's text.
4. Every student-scoped query runs under Postgres row-level security with
   the session's `student_id` set on the connection. There is no code path
   that queries a private table without it. The isolation suite signs in as
   two students and proves each attempt to read the other's rows returns
   nothing.
5. Ari has an admin role that can see job status, run logs and counts, and
   nothing a student wrote. Reading a student's coursework requires their
   consent recorded on the account.

## 3. Onboarding: one paste to a dashboard with courses on it

Decision 2026-09-16 (`docs/onboarding-in-ninety-seconds.md`): the number
that matters is time to first value, from the site's button to a
dashboard showing the student's own courses, under ninety seconds for a
student with no technical background. The setup page asks for one
thing. Everything else is offered later, one tap, from the dashboard, on
the day it first matters. The funnel is measured: one `milestones` row
per (student, moment), written once, at sign-in, Canvas linked, first
run finished, feed added, paid, agent connected. Between them `onboarding_events` (G1, migration 0135) keeps each
setup step's first and latest view or press and a count.

**The three screens.**

1. **Sign in with Google.** `/signup` is one button and the price in a
   sentence. Check: an account row exists; milestone `signed_in`.
2. **The Canvas paste.** The setup page shows the paste step and nothing
   else (since 2026-09-28 every step is its own page, and the signed-in
   row is gone): a button that opens the university's
   Canvas settings page, the three presses numbered (Approved
   Integrations, New Access Token with the purpose "Coast" and no expiry,
   Generate Token), a note to use a browser because the Canvas Student
   app cannot make a token, and one field. Pasting into the field
   submits it (`coast.js`); typing still needs the button. The paste is
   cleaned before it is checked: one token anywhere in it (a label,
   quotes, a newline around it) is the token. Coast calls `/users/self`
   before storing anything; a doubled paste, two different tokens, or a
   token for a different instance is refused with the reason. The token
   is encrypted with envelope encryption before the row is written.
   Check: milestone `canvas_linked`.
3. **Your courses, now.** On the proved token Coast makes one more call,
   `GET /courses` with the ingest's term selection, and renders the
   class names on the same response, before the first run has started.
   The paste also queues a job of kind `now` (2026-09-15), reported on
   the page (queued, going, finished, failed) while it refreshes itself,
   and "Open your dashboard" is live from this moment. A failure of the
   course call is logged and shows no list; the link stands and the run
   fills in. Check: the classes are on the page within a second of the
   paste; the Due tab has Canvas due dates on it minutes later; milestone
   `first_run_finished`.

**After the dashboard, one tap each, on Today.**

- *Calendar.* Until a feed exists Today offers "Add to iPhone calendar"
  and "Add to Google Calendar". Each press (`POST /feed/add`) rotates
  the feed secret and redirects the browser straight to the app: a
  `webcal://` link for Apple Calendar, Google Calendar's add-by-URL page
  with the feed in `cid`. No URL is displayed; only the hash is stored.
  A press for the other app rotates again and the first subscription
  stops; the button says so. Another calendar app gets the address shown
  once from the setup page, as before. Milestone `feed_added`.
- *Pay.* Once the first run has finished and while the account is still
  `waitlist`, Today carries the student's own subscribe link (the account
  id and referral code in `client_reference_id`, 2026-09-15). The setup
  page sells nothing; the plan row on it still shows the state and the
  link. Not a free tier (2026-09-13): nothing is staged or drafted for an
  unpaid account. Milestone `paid`.
- *Agent.* Today asks for an agent only once work is staged, with the
  count ("3 items waiting for your agent"), linking the setup page's
  agent step: a menu of the three (Muse, marked free, by default; Claude;
  ChatGPT), the same preference the dashboard's draft links use. For
  Muse one button copies the whole prompt; for Claude a button opens the
  add-custom-connector dialog with the name and URL prefilled (G1,
  2026-10-22), then Add, Connect and the approve page; for ChatGPT the Developer-mode switch, then Create.
  The step is not done when the connector is authorised (decision
  2026-09-17): it stays open, titled "Schedule your agent's night", until
  the agent has really called Coast, turns green by itself when it does
  (the page reloads while it waits), and reopens after three quiet nights.
  The routine text and the three rules for any agent sit beside
  it. Milestone `agent_connected` on the first `whoami`.
- *Timetable.* Canvas meeting times are usually absent. The agent's
  `submit_timetable` and `submit_prior_gpa` tools take them from the
  registrar's Schedule Details and View Grades pages when the student
  asks it to; there is no prompt for this on the page yet, and no pooled
  prefill from another student's section.
- *Preferences.* Shabbat, study window, theme, text size, target grade
  per course, on Settings. Defaults if never touched.
- *Connect Google (optional)* and *Recordings (optional)* on the setup
  page's Optional rows, unchanged: the Drive mirror and calendar
  write-back behind `drive.file` and `calendar.events` (no
  `drive.readonly` since 2026-10-01), the unverified-app screen described first; the helper
  for recordings that must stay on the student's machine.

**Syllabus extraction** is unchanged and runs inside the first `now` job:
a syllabus the student uploaded first, then a file ranked by name hints
(locked files excluded, OCR for scanned PDFs, "Sylllabus" counts), then
modules, then the stored course material that reads most like a syllabus
(five of the words a syllabus uses about itself, the current academic
year in its name breaking ties, then the newest on Canvas; decision
2026-09-16); the Canvas syllabus page is not read. A course in the same
section with an extract of the same content hash reuses it. One course
that fails to read is recorded and the next is still read. A course with
no syllabus shows an upload on Settings, and the student can say a class
has none (2026-09-16).

## 4. The nightly server job

One job per linked student per campus date, a row in the `jobs` table
(decision 2026-09-13). Beside the nightly row a student may have one job
of kind `now` per campus date (2026-09-15): the first ingest on the token
paste, and the Refresh from Canvas button on the setup page and under Settings
(named Run now until 2026-09-17; a Claude routine has a Run now of its own,
which writes the waiting work, and one name for both sent people to the
wrong button). It is
the same work, claimed by the same worker under the same lease; a second
press the same day lands on the same row, and a student with no Canvas
token queues nothing. Settings shows what the day's press did (queued,
going, ran or failed, with the campus time), greys the button once it is
spent, and says that the run refreshes Canvas, deadlines and the calendar
and does not write notes, which is the agent's (2026-09-17: a press that
worked and a press that was dropped both looked like nothing). The worker queues a student's row the
minute their own clock passes their hour (Settings: zone, hour, weekdays;
default 02:00 in the university's zone, every night; decision 2026-09-17),
once: the row is unique on student and local date. It claims the oldest due one under a two-hour lease, runs that
student's night, and records the outcome. A failed night waits fifteen
minutes and is tried again, three attempts in all, then is marked failed
for the date; a night whose worker died is claimable again when its lease
runs out; a worker restarted at any hour claims whatever is still open,
so no night is skipped by a deploy or a crash. One student's failure never
stalls another. The night runs before the student's own Claude task on
purpose so the task finds fresh staging. The backup runs at 04:00 and the
on-call check at 07:00 by the clock; the check reports a queue whose
oldest due job has waited three hours.

In order:

1. **Token health.** If the Canvas token expires within seven days, mint a
   successor (89-day ask), prove it with `/users/self`, swap it, and delete
   the old one at Canvas. If minting fails, the dashboard shows a banner
   with the days left and the token page.
2. **Ingest.** Refetch everything cheap: courses, groups, assignments,
   files, modules, pages, quiz metadata, scores, announcements. Store the
   raw Canvas payloads keyed by `(student, endpoint, id, updated_at)`.
3. **Diff.** Compare with last night. Produce the "what changed" report:
   new assignment, due date moved, new file, new announcement, score
   posted, enrolment change. Only actual changes count; a refetch that
   returns identical data is silent.
4. **Extraction.** Any new or changed syllabus-class file goes through
   extraction on its `(file_id, content_hash)`; a hit in the shared cache
   costs nothing. Grade weights are recomputed only on an enrolment or
   group change.
5. **Assessments.** Merge syllabus dates with Canvas assignments using the
   grouped same-day claim semantics that exist today; campus timezone for
   date conversion.
6. **Calendar.** Regenerate the student's feed: class blocks from the
   registrar timetable the agent submitted, or from the extract's meeting
   times where no timetable covers the course (2026-09-16; term bounds for
   a course with no extract come from the university's calendar file, the
   UTS last class day for a Zman term), honouring closed days and swaps, deadlines, study blocks
   planned backwards from each assessment and sized by weight, never over a
   class or a closed day, in the student's study window, off Shabbat if set.
   Blocks Coast created earlier that no longer apply are removed; anything
   it did not create is never touched. If Google is connected, write the
   same set to Google Calendar idempotently.
7. **Staging for the student's Claude.** Build the work queue:
   - one **notes item** per new chapter of material (slides, readings,
     pages, transcripts), one chapter per item, never two;
   - one **homework item** per new assignment, with the brief: the AI
     policy sentence quoted first, the prompt, attached files, rubric, due
     date, the format decision (document, LaTeX, or a source file of the
     accepted extension), and any instructor template;
   - one **mock exam item** per assessment seven days out, listing the
     lectures it leans on;
   - the **weekend review** pointer on Saturday and Sunday: one row per
     course with the week's chapters and their question count, linking
     into the Review tab filtered to that course; the questions live there.
   Items are idempotent on their source hashes; a re-run stages nothing
   twice. A homework item nobody has written is removed when Canvas shows
   the assignment handed in (2026-09-15); a written draft stays with its
   item. Every homework brief carries `due_local`, the deadline in campus
   time with the zone named, beside Canvas's UTC `due_at`. Nothing is
   staged for an assignment the local build's `undraftable_reason` names
   (a tool-only item with no prompt, an ungraded one), and an item the
   agent parks through `report_run` is not staged again (2026-09-16).
8. **Status.** Recompute current grade per course with `grading.py`, the
   GPA card (Banner prior plus the term's max), and attendance allowance.
9. **Dashboard.** Render the student's dashboard HTML from the same
   templates as today and store it; serving is a read.
10. **Run record.** Write the job's summary and the change report. Failures
    at any step are recorded with the step name; the student's dashboard
    shows "last night's run: partial, Canvas file listing failed for
    COM-1320" rather than nothing.

## 5. The connector

A remote MCP server at a stable URL, OAuth 2.1 with dynamic client
registration and PKCE, which is what Claude's remote connectors require.
Each access token is bound to one student; every tool call is executed
under that student's row-level security context. There is no tool that
takes a `student_id`.

Tools, deliberately few:

| Tool | Input | Returns | Side effect |
|---|---|---|---|
| `whoami` | — | student name, plan hints, counts of staged items | records connector health |
| `list_work` | optional kind | the staged items, oldest first, each with an id, kind, course, and size; a homework item also carries its course's AI policy sentence, notes and mock exams never do (2026-10-01) | none |
| `get_item` | id | the full material for one item: brief text, file contents as text (PDF and docx already extracted), transcript, rubric | marks the item claimed for 6 hours |
| `submit_notes` | id, chapter title, notes markdown, quiz (validated schema), optional Mermaid sources | stored version id | stores, renders Mermaid to images, builds PDF and Word; mirrors to Docs if connected; clears the item |
| `submit_draft` | id, kind (`doc`, `tex`, `source`), content, notes-to-student | stored version id, and for `tex` the compile result | stores; compiles LaTeX with Tectonic in the worker (no shell escape, timeout); mirrors to Docs if connected; clears the item |
| `submit_mock_exam` | id, paper markdown, answer key | version id | stores; clears the item |
| `submit_timetable` | list of meetings per course | which courses changed | onboarding only; recorded as a registrar snapshot |
| `submit_prior_gpa` | Banner's figure and credits | ok | onboarding only |
| `report_run` | summary text, items completed, items skipped with reasons (item id as the key) | run id, how many items were parked | closes the run record for that night; a skipped item named by id with no submission moves to `needs_you` with the reason, leaves `list_work` and `whoami`'s counts for good, and the Due tab reads "Waiting on you: <reason>" (decision 2026-09-16); a key that is not an item id stays in the record only |
| `get_courses` | — | each course: code, name, instructors (address only when the syllabus gives exactly one for that Canvas teacher at the university's own domain; every other address in any response is removed), AI policy sentence, meeting times, term dates, grading components, attendance and late policies | none (decision 2026-09-12) |
| `get_calendar` | days, default 14 | classes, deadlines, study blocks and review sessions from today, timestamps with the campus offset, plus closed days in the range | none |
| `get_grades` | — | the Status card: term GPA, cumulative pace and ceiling, per-course score, what the next grade needs, attendance | none |
| `get_today` | — | what needs the student this week (due time, Canvas link, whether a draft is written) and what the agent wrote in the last day; for a page in the student's own Claude, and not counted as a call for work (plan 2026-10-02) | none |
| `notes_brief` | course, chapter, from_lecture (optional) | how to write notes for a file or transcript the student handed to their own Claude: the notes format, the one-note rule, the private note | none; nothing is stored and the source never reaches Coast |
| `submit_handed_notes` | course, chapter, notes markdown, quiz, diagrams, from_lecture (optional) | version id | makes the notes item already done and files the note, by `submit_notes`' own rules; the same class and chapter again is a new version of the same note |
| `get_cards` | course (optional), limit (default 20) | the flashcards due today, oldest first: question, choices, answer, class, lecture; and how many are due | none |
| `grade_card` | card_id, grade (`bad`, `hard`, `good`, `easy`) | `graded` and how many are still due | moves the card by `/review`'s own rule; only on the student's word |
| `coast_read` | what, args | whatever the named read behind that `what` returns (`today`, `calendar`, `grades`, `courses`, `cards`, `notes_brief`); `index` lists them all | none; logged as the tool that did it |
| `coast_write` | what, args | whatever the named write behind that `what` returns (`grade_card`) | small, undoable writes only; logged as the tool that did it |

Behind the doors with no named tool: `syllabus_extract` (write: the agent's reading of a `syllabus` item, kept as that student's alone, refused if its policy sentence is not in the syllabus) and `syllabus_undo` (write: the course goes back to the reading before).

No tool is added to this table after 2026-10-02 (decision, a tool list that never has to change): a student's Claude keeps its own copy of the list. What is new is a new `what` behind a door, and `whoami` lists them in `can`.

Rules:

1. Every string that comes back from a tool is untrusted to the student's
   Claude and every string that comes in is untrusted to Coast. Inputs are
   validated into pydantic models and size-capped (notes 200 KB, drafts
   1 MB, sources 200 KB); anything else is refused with the reason.
2. `submit_*` is idempotent on `(item id, content hash)`: a retried call
   stores nothing twice.
3. A claimed item that is not submitted within six hours returns to the
   queue.
4. Rate limit per student: 600 calls an hour. The nightly task uses under
   a hundred.
5. Nothing a tool returns includes another student's text. The pooled
   objects a tool can return are the shared course extract and, from the
   pooled syllabus text, one instructor's address matched to a Canvas
   teacher of that course; neither carries a student field. Every other
   address in any read-tool response is removed before it leaves.
6. Token revocation from the dashboard invalidates the connector at once.
7. Every run record and submission carries the OAuth client behind the
   bearer that made it (`changes.client`, `meta.client`), decision
   2026-09-16. A refreshed access token keeps sixty seconds of life; a
   replayed refresh token still kills the family.

## 6. The student's scheduled task

Where it runs (decision 2026-09-17): Muse schedules its own night; a Claude
user creates a routine at claude.ai/code/routines, which runs in Anthropic's
cloud with the student's laptop shut, holding the coast connector and no
other it does not need. The desktop app's scheduled task is not used: it
runs only while the app is open on a computer, and two trial students'
nights never fired.

The task text Coast hands the student says, in effect: call `whoami`, then
`list_work`; for each item in order, `get_item`, write the work according
to its kind, `submit_*`; stop when the queue is
empty or the plan's window is close; finish with `report_run`. It is pinned
to Sonnet on Pro and told to prefer finishing an item over starting one, so
a run that dies mid-way leaves no half-written note in the queue: an
unsubmitted item simply comes back tomorrow.

The course AI policy is quoted in every brief and travels with a note that
it governs what the student submits, not what the agent drafts (decision
2026-09-15): a draft is private to Coast and the student rewrites it before
anything is handed in, so the server's `initialize` instructions say to
write every item and repeat the policy sentence in `notes_to_student`. An
agent skips an item only when Coast itself refuses it. Since 2026-09-17 the
whole routine is served that way, on every connect; the Muse paste and the
Claude/ChatGPT task text carry only the address, the OAuth hint, the run
time and "never submit to Canvas", so a change to the routine reaches every
agent on its next session without a re-paste.

What the student sees the next morning: the Written overnight note names
the agent and its run ("Claude ran at 02:04 · 19 done") from the latest
`report_run` and the client that made it; the Now tab lists what was written
overnight with a link to each, and what is still waiting with the reason
from `report_run`.

If no run lands for three nights the dashboard says so, with what is
waiting, whether the agent has ever run, and the fix for the student's own
agent: for Claude, the routine steps of onboarding; for Muse, its schedule
(2026-09-17, after two trial students sat behind a line that said only
that no run had landed). Coast never writes notes or drafts itself.

Coast keeps one row per call the agent makes: the tool, whether Coast took
it, Coast's own refusal text, the item and the client; never an argument,
the work or a result. A tool name Coast does not know is kept as `unknown`
and a refusal keeps the field it names, never a key the agent made up. About
500 rows a day (the cap is per server process), deleted after 30 days by the
07:00 check (decision 2026-09-17, `calls.py`). An agent that asked for work
since work was waiting and wrote nothing in 36 hours is said so on Today
("Your agent connected Tue at 02:04 and wrote nothing"); a `whoami` from
setup and a run under half an hour old do not count. Work written without
`report_run` counts as a
run, and the 07:00 alert carries the counts; the refusals are read on the
server with `python -m coast_server.calls`.

## 7. The dashboard

Served at the student's sign-in, rendered from the stored HTML of the last
run plus live edits to preferences. Same tabs and behaviour as the local
build:

- **Now.** Next class, next deadline, overnight results, run status,
  banners (token expiring, no run for three nights, Google grant expired),
  and a quiet line naming the classes with no syllabus, linking to the
  upload under Settings (2026-09-16). A class whose upload is waiting to be
  read is named as being read instead; a class the student marks "This
  class has no syllabus" is left out, a choice stored on their own
  enrolment and undone from the same place. The line goes when nothing is
  left.
- **Week** is not a tab (2026-09-14): the day's schedule on Now links to
  Google Calendar's week view, where the feed or the mirror already puts
  every class, deadline and study block.
- **Due.** Upcoming assessments with tiers and countdowns, each with its
  draft status: not staged, staged, drafted (its Doc), needs a choice from
  the student and why; the Canvas page; and "start with" the student's
  agent (Muse, Claude or ChatGPT, a Settings preference).
- **School mail.** On Today: the student's agent's report of the school
  inbox (decision 2026-09-13), submitted through `submit_mail_report`:
  the messages that concern a class with the agent's one line and an
  "Ask Muse" control that opens the ask box with the proposed action in
  it; the rest behind a fold. Coast never reads a mailbox.
- **The ask box.** On every page: an "Ask Muse" button in the nav (named
  for the agent the student chose) opens a popover with one field. What
  the student types goes to that agent (decision 2026-09-16: a Claude or
  ChatGPT chat opened with the text, or the text copied and muse.ai
  opened); the task buttons on School mail and Assignments open the same
  box with their task filled in. Coast sends and stores nothing; until an
  agent holds a grant the box is one line to the setup step. It replaced
  the chat box under Today's band the same day.
- **Review.** Three folders (decision 2026-09-17): Exams, the mock
  papers dated; Quizzes, every chapter's quiz by week, this week's first
  and nothing cleared on Monday; Flashcards, every lecture's deck with how many of its cards
  are due, and the Anki export; a deck with nothing due stays listed and
  can be gone through again, card by card with no grades; the schedule
  is left alone. A card opens as one sheet: the answer shows under
  the question, each grade names when the card returns, and "Can't answer
  this" retires a card that leans on something it does not carry
  (decision 2026-09-30). One class rail filters the open folder. Quizzes
  opens unless a paper's exam is within seven days.
- **Classes.** Two folders (decision 2026-09-17). Lecture notes: every
  chapter written, newest first,
  with its Doc, its quiz Doc, and the notes readable in place (diagram,
  prose, self-test); a course's tab offers all its chapters as one Doc
  once the mirror has made it. Week summaries: the lectures of each week
  as one document per course (they sat on Review before). PDF and DOCX
  stay as routes, not links.
  The notes follow the format in the brief (decision 2026-09-13: notes
  are written for revision). The syllabus facts live under Settings.
- **Status.** Current grade per course, GPA card with the max the term can
  reach, attendance allowance, the professor with the address the
  connector would give (the same gate).
- **Settings.** Theme, text size, Shabbat, study window, target grade per
  course, calendar feed URL, Connect Google, connector status and revoke,
  Canvas token, billing, export everything, delete account.

Rules: every size in rem off the Dynamic Type multiplier; theme choice
persisted on the account, not only in localStorage; the page never scrolls
horizontally on a phone; no page loads a script from anywhere but Coast.

What the page tells Coast (decision 2026-09-17, `pulse.py`). The footer
carries "Something off? Tell me.": a closed form, a verdict (works well,
could be better) and a word, posted to `/feedback` and thanked once on the
page that follows. A script error in the browser is posted to
`/client-error` with the browser's message, the file path, line, column
and tab, and nothing from the page; five a page load, thirty a student a
day. Both are private rows, exported and deleted with the account. The
07:00 alert counts them (an error's class and place, never a message or a
word, because the alert goes to a third party); Ari reads them on the
server with `python -m coast_server.pulse [days]`.

Session replay (same decision, `static/replay.js`), off until
`COAST_POSTHOG_KEY` is set (`COAST_POSTHOG_HOST` for the EU cloud). On,
the dashboard alone carries posthog-js, served from Coast's own
`/static/posthog.js` so the rule above holds, and the
Content-Security-Policy gains `connect-src 'self' https://*.posthog.com`
and `worker-src 'self' blob:`. All text is masked in the browser except
the nav's own buttons (`.pgbtn`, the tab names), every input is masked, the Settings
tab is blocked (`ph-no-capture`), the setup pages carry no recorder, and
the student is their id, never their email. Replay only: no autocapture,
pageviews, heatmaps or cookie. Known and disclosed in the policy: course
codes sit in the page's links and classes, which text masking does not
reach.

## 8. Calendar

1. The feed is an ICS at a URL containing a 32-byte secret. Only the
   secret's hash is stored, so the URL is shown once, at creation and at
   each rotation from Settings; rotating invalidates the old one. It carries classes, deadlines and
   study blocks with stable UIDs so subscribed calendars update in place.
2. Google write-back, when connected, uses the same UIDs as extended
   properties, creates and updates only events it owns, and never deletes
   an event it did not create. Pruning removes only orphans Coast created.
3. If the Google grant expires (seven days while the app is unverified),
   the mirror pauses, the feed keeps working, and the Now tab shows a
   reconnect banner. Nothing is lost.
4. Today also reads the student's own primary calendar back (decision
   2026-09-16): timed events in the coming nine days, never Coast's own
   blocks and never all-day ones, shown in the day's rows with a Join link
   and never as the next-class headline. Read only, cached ten minutes,
   empty on any Google failure; the events never reach the feed or the
   mirror, so nothing read is written back.

## 9. Notes, drafts and downloads

1. Every submission is a version; the student's edits on a downloaded
   file are not seen unless the Docs mirror is connected, in which case the
   mirrored Doc is read back nightly and the diff is stored as an edit on
   the version.
2. Edits feed learning as aggregate patterns per course (what kind of
   change, how large, which section), never as the student's text, and the
   pattern is what the next brief in that course carries.
3. PDF is built server-side from the markdown or the compiled LaTeX; Word
   from the same source. Mermaid diagrams are rendered to images at
   submission.
4. A submission is editable on the site in a plain text box; a save is a
   new version marked as edited on the site, mirrored at once when Google
   is connected (decision 2026-09-07, superseding the downloads-only rule).
5. The mirror files everything under `Coast / <term> / <course> /
   Lectures|Homework|Mock exams` in the student's own Drive and remembers
   those folders' ids (`drive_folders`, refreshed every mirror). The Coast
   folder is found by name wherever the student moved it; a term or course
   folder renamed or moved out of the tree is rebuilt empty on the next
   mirror, as it always was, and the link follows the rebuilt one. The Notes
   tab links this term's folder ("Open in Drive") and each course's beside
   its course Doc; Settings links the Coast folder. No link before the
   mirror has first resolved the folders (2026-09-17).

## 10. Recordings helper

A small signed binary or script the student runs on their own machine,
authenticated by a device code from Settings. It watches one folder,
transcribes each new audio file locally with whisper.cpp, matches it to a
class by time as today, posts the transcript and the match through the
connector-style API, and deletes nothing. Coast stores the transcript, not
the audio. If the helper is not installed nothing else changes.

The helper no longer pulls from Drive (decision 2026-10-01, superseding
2026-09-15): `--drive` and `GET /helper/drive` are gone, and the hosted
product asks Google for no restricted scope.

**The page does not record** (decision 2026-10-02, superseding 2026-09-17):
the Record button, `/record/*` and the Groq transcription are deleted. It
was never switched on in production. A lecture reaches Coast as text: Send
to Coast from a phone, the Upload page's paste box, or the helper.

## 11. Billing

1. Coast is $15 a month, a Stripe subscription on one Payment Link
   (decision 2026-09-14). The subscribe button carries
   `client_reference_id=<account id>.<referral code>`, and on
   `checkout.session.completed` Coast matches that account first and the
   email only as a fallback (2026-09-15: a student paid from a personal
   address after signing in with the school one, and the money reached no
   account). A link shared with a friend carries the bare code, as every
   link already issued does, and is matched by email as before. Coast
   sets `active` with an expiry a month plus three days of grace out,
   records the referral code, and writes down the Stripe customer id
   (`stripe_customers`, the first match only, never rewritten). A
   renewal invoice carries no reference and the card's own email, so it
   is matched by that customer id first, the email second.
   A referred opening month that clears credits $10 to the referrer's
   ledger for Ari to pay; a renewal never does. Each later `invoice.paid`
   for a `subscription_cycle` moves the expiry to the paid period's end
   plus the grace; the subscription's first invoice is the checkout's
   own charge and is not counted twice. Cancelling happens in Stripe's
   customer portal, linked from Settings: Coast hears nothing and needs
   nothing, because no renewal arrives and the account expires on its
   own. A failed card gets the grace days of Stripe's retries first.
2. If the email does not match an account, the payment is held on a list
   Ari sees, and the student is told to sign in with that address. A
   held opening payment buys a month from the day it is claimed; a held
   renewal keeps the period it paid for, and either links its customer
   at the claim. When the addresses will never match, Ari hands the
   payment over himself:
   `python -m coast_server.claim <email on the card> <sign-in email>`
   is the claim sign-in would have made, and links the customer so the
   renewals need nobody. A payment held before the customer was kept
   gains it when Stripe resends the event. An expired account still links
   the portal, because expired is not cancelled: Stripe may be retrying
   the card.
3. Ari can activate an account without a payment:
   `python -m coast_server.comp <email> [--until YYYY-MM-DD]` on a machine,
   or the same from `/admin/comp` on the site (decision 2026-09-18),
   a $0 entry with product `comp` through the same door, expiring a
   month out unless a date is given; an existing later expiry stands,
   and a date not in the future is refused. A comp is never held: an
   email nobody has signed in with is an error.
4. At expiry: `expired`. Read-only dashboard and downloads for 30 days;
   the nightly job, the feed and the connector stop, and the Now tab says
   why with the Payment Link.
5. At deletion: private tables purged, tokens destroyed at Canvas where the
   API allows and locally otherwise, Google grants revoked, feed secret
   invalidated. Pooled course data stays. An export of everything is
   offered first.

## 12. Failure behaviour the student sees

| Failure | What happens | What the student sees |
|---|---|---|
| Canvas token invalid | ingest skipped, other steps run on last data | Now banner: reconnect Canvas |
| Canvas 403 on files | fall back to modules with items; note it | "file listing restricted in X; using modules" in the run record |
| Syllabus is a scanned image | OCR; if still under the text floor, mark unread | Classes tab: "no readable syllabus, upload one" |
| No run from the student's Claude | nothing staged is lost | after three nights, Now banner with the task step |
| Connector call oversized or malformed | refused with reason, item stays queued | reason in the run record |
| LaTeX fails to compile | draft stored as `.tex`, compile log stored | Due tab: "compile failed, open log" |
| Google grant expired | mirror paused | Now banner: reconnect Google |
| Stripe webhook email mismatch | payment held; `coast_server.claim` hands it over | email from Ari |
| Server job crashes at step N | steps before N stand, retried up to three times | "partial run" on Now with the step name |

## 13. Migration from the local build

For each cohort student, a one-time import of their `data/` folder:
extracts, notes and drafts with their Docs links, registrar snapshot,
preferences, grades. Tokens are not imported; the student pastes the Canvas
token and grants Google again on the hosted consent screen. The local
launchd jobs are uninstalled by the same script that packages the folder.
After import the local build is no longer updated for that student.

## 14. What is deliberately not specified

An editor on the site, server transcription, the code test loop, a second
university's registrar reader, and any ranking or grade prediction. Each
needs its own decision before it appears here.
