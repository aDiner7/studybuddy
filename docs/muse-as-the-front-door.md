# Muse as the front door: leveraging the student's agent for every student

Proposal, 2026-09-16. Not a decision: nothing here is built or settled.
Answers trial item C6 in `tasks/trial-bugs-2026-09-15.md` ("Muse more
fundamental to the product; needs a sentence on what that means").
Reads with `decisions/2026-09-12-muse-is-the-students-agent-for-college-and-coast-is-what-it-knows-about-school.md`,
`tasks/muse-trial.md`, and `docs/hosted-behavior.md` §5.

## 1. The sentence

Coast is the system of record for a student's term; the student's agent
is the interface to it. Today the dashboard is the interface and the
agent is a night worker that fills a queue. The proposal flips that:
the student talks to their agent in the morning, on the bus, before an
exam, and the agent answers, nudges, quizzes and acts from what Coast
knows, while the dashboard becomes the place to review and approve.
"Personal AGI built in" means every student, on a free Muse account,
gets an agent that knows their courses, deadlines, grades, notes,
inbox and calendar, and does the errands around school for them, with
the student approving each send, payment or registration in Muse.

Everything below is judged the same way as everything else in Coast:
hours returned per week at an unchanged grade. An errand the student
would not otherwise do is a regression, and the standing instructions
say so to the agent.

## 2. What is already true, and what the trial still owes

Working on master and deployed: the connector with thirteen tools, the
Muse OAuth flow, a Muse cron drafting the whole queue and closing with
`report_run`, homework briefs carrying the readings, the mail report
the agent writes and Today shows, instructor addresses for email.

Still open in the trial table, and each gates something below:

- whether the 02:00 cron actually fires unattended (no per-agent run
  record exists, so it cannot be proven from Coast's side);
- the free plan's message cap against a cron run;
- registration at the one-time passcode;
- the two email rows (a matched address; a null address).

## 3. The proposals, ranked by hours returned against cost

### 3.1 A reference client, so every student's connector is the same one

Muse builds a connector from the pasted prompt, and each student gets a
different hand-rolled client. Ari's ("Jarvis") kept using a dead access
token after a successful refresh (2026-09-14) and asked for a re-link.
A second student's will fail differently. Two changes, both on Coast:

- Ship a single-file `coast` CLI (Python, stdlib only) served from the
  server at a stable URL. The Muse prompt says "install this CLI and use
  it for every call". Muse's own text says it builds connectors around
  APIs or CLIs, so this is the path Meta documents. The CLI owns OAuth,
  token storage and refresh, and is tested in Coast's suite. Claude and
  ChatGPT keep the raw MCP path; they do not need the CLI.
- Grace on refresh: keep the old access token valid for sixty seconds
  after a refresh instead of killing it the instant the new one is
  issued. The replay rule on the refresh token stays. This alone would
  have kept Jarvis alive.

Hours: zero returned directly, but every night lost to a broken client
is a night's queue lost. Cost: one afternoon, one migration for the
overlap.

### 3.2 An agent identity on every run

`initialize` already carries the client's name. Record it on the run
row and on each submission, and show it on Today: "Muse ran at 02:04,
19 items". This closes the trial's open cron row and lets a student
with two agents see who did what. Cost: small; a column and a line.

### 3.3 `get_attention`: what needs the student, so the agent can nudge

Step 4 of the Muse decision, pulled forward, because the trial already
showed Muse calling `list_work` unprompted. One read tool returning the
banners the dashboard already computes: a deadline within three days
with no draft, a run that failed, a token expiring, a syllabus missing,
a registration window, an item waiting for review, an unpaid account
after the first run. Each line carries the task the agent could take
and whether it needs the student.

With it, the standard Muse setup gets a second cron, the morning brief:
at 07:30 read `get_attention`, `get_calendar` for today and the night's
`report_run`, and send one message: what is ready, what is due, what
the professor said, what it proposes to do. That message is the
product a student sees every day, and it costs Coast one read tool.

Hours: the deadline caught three days out instead of the night before;
the student who never opens the dashboard still gets the notes. Cost:
the tool is a day; the cron text is a paragraph in the prompt.

### 3.4 Review in chat: `get_review` and `submit_review_result`

Coast already writes a quiz per chapter and points to a weekend review.
Expose the questions through a read tool (course, chapter, count,
unseen first) and take results back through a submit tool (question
id, correct or not, seconds). The agent quizzes the student wherever
they are, five questions at a time, from the notes Coast wrote, and
Coast's Review tab shows mastery per chapter and picks the next set.
The mock exam a week out leans on the chapters the student got wrong.

Hours: review moves from a sit-down to dead time, and the exam prep
narrows to what is weak. This is the one proposal that should be
measured before believing: if students review more in total, the
grade rises and the hours do not fall, which the objective function
does not want. Measure minutes reviewed per week against the Review
tab today. Cost: two tools, a mastery column, one job step.

### 3.5 The student's real calendar, through the agent: `submit_busy`

Study blocks today avoid classes, closed days and Shabbat, and nothing
else. A student's own calendar (practice, work shifts, a wedding) is
in the agent's hands, not Coast's. A submit tool taking busy windows
for the next fourteen days, called by the nightly cron before Coast
plans, lets the planner route around life. Coast never reads the
personal calendar and holds no scope on it; the agent reports free and
busy, never titles. Hours: study blocks that survive contact with the
week, so the plan is followed rather than rebuilt by hand on Sunday.
Cost: one tool, one planner input, the feed regenerates as today.

### 3.6 The standing instructions live on the server, not in the paste

The `initialize` instructions already carry the policy paragraph. Move
the rest of the behaviour there too: the order of calls, the private
draft rule, the email rule, the "never fetch from Canvas" rule, the
regression rule about errands. The pasted prompt shrinks to the URL,
the OAuth hint, and the two cron times. Every change to Coast's
expectations then reaches every student's agent on its next session
with no re-paste, which is the only way to run a cohort. Cost: moving
text; a test that `initialize` carries each rule.

### 3.7 Onboarding: the agent is offered on the morning it has something to say

Already decided on 2026-09-16 (offered when the first item is staged).
Add: the offer is the morning brief, not the drafting. "Muse can tell
you every morning what is due and what was written overnight, free"
is a better first ask than "Muse will draft your homework". The
drafting cron rides along in the same paste.

### 3.8 Claude students get the same product

Trial item C1: a student on Claude gets no mail report. Recommend the
option already on the table: the Claude task text says to add the
Gmail connector and write the report if it holds the inbox. Every tool
above is plain MCP and works on Claude and ChatGPT unchanged; the CLI
of 3.1 is the only Muse-specific piece, and it is optional.

## 4. What stays out, and why

- The agent never receives the Canvas token, never submits to Canvas,
  and Coast never holds a mail, payment or portal credential. All three
  are in the decisions and none of the above touches them. Letting
  Muse mint the Canvas token in its browser on the student's behalf
  would cut the one hard onboarding step to zero and would put the
  token through the agent's context; it would reverse a stated rule
  and needs its own decision if it is ever wanted.
- Coast never calls Muse. There is no API to call; the handshake runs
  from the agent to Coast. Nothing here needs push.
- Course selection stays on the out list. Registration is decided in,
  and waits on the trial's passcode row.
- No Muse-only surface. Muse is eight days old with no developer docs.
  Every proposal is a tool any agent can call, so a Meta roadmap change
  costs a prompt, not a rewrite.

## 5. Build order, each gated on the one before

1. 3.2 (agent on the run row) and the refresh grace from 3.1. Gate:
   the trial's cron row turns green from Coast's own record.
2. 3.6 (instructions on the server). Gate: a fresh Muse account with
   the short paste drafts a queue and closes with `report_run`.
3. 3.3 `get_attention` and the morning-brief cron. Gate: a week of
   briefs on Ari's account, each one read against the dashboard.
4. 3.1 the CLI, only if a second student's Muse client breaks. If
   Ari's is the only failure, the grace window may be enough.
5. 3.5 `submit_busy`. Gate: one week where the plan was not rebuilt.
6. 3.4 review in chat, last, behind its measurement.

## 6. What to measure

Students on a free Muse account who, in their first two weeks, receive
a morning brief on five or more days and report at least one action
taken from it (a draft reviewed, an email sent, a deadline moved up),
against the hours they report saved. If briefs are read and hours do
not move, 3.3 is a notification, not a feature, and it comes out.
