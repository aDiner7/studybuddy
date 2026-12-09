# Coast hosted — product requirements

**Owner:** Ari · **Written:** 2026-09-07 · **Status:** draft for Ari's approval
**Implements:** `decisions/2026-09-07-coast-is-hosted-and-the-student-keeps-only-the-connector.md`
**Companions:** `docs/hosted-behavior.md` (how the program behaves), `docs/hosted-roadmap.md` (when)

## 1. One paragraph

Coast is a web service that connects to a student's Canvas account and does
the schoolwork that does not need a brain: it reads every syllabus, extracts
every deadline, fills the calendar, plans study backwards from each
assessment, stages lecture material and homework briefs each night, and
keeps one dashboard current. The writing that needs a model (notes, quizzes,
mock exams, homework drafts) is done by the student's own Claude, which
talks to Coast through a remote connector. The student installs nothing.
They sign in, paste a Canvas token, add the connector, and set one
scheduled task in their Claude app.

## 2. Objective function

Unchanged from the local build: **minimize `hours_spent_on_school` subject
to `grade >= target + buffer`.** Every feature is judged on hours returned
per week at an unchanged grade. A feature that is smarter but costs the
student time is a regression. This is the acceptance test for anything
proposed for the hosted product too.

## 3. Why hosted, and what it changes

Two wants drove the decision, both impossible on a laptop:

1. **The source never ships.** Any code on the student's Mac can be read.
2. **Users' data is the moat.** A syllabus extracted once serves every
   student in the section; the edits one student makes to a draft teach the
   drafter for the next. That compounds only if it lands in one database.

What it costs: Coast now holds other people's Canvas tokens and Google
grants, so encryption, tenant isolation, a privacy policy, backups and
someone on call are launch requirements, not later work. The site's "never
leaves your machine" promise is withdrawn and rewritten.

What it does **not** change: inference stays on the student's Claude plan,
so per-student cost stays near zero and the $10 month and $59 semester
survive. The local build stays for the trial cohort until the hosted core is
live, then stops being developed.

## 4. Users

**Launch cohort.** Yeshiva University undergraduates on Canvas with a Claude
Pro or Max plan. The trial cohort (roommate and teammates) are the named
test users; Ari is the first user.

**Next.** Any student at a Canvas university. A second university is the
first real test of the schema and the ingest edge cases; nothing in the
design may assume YU except the closed-days calendar and registrar reader,
which are per-university data.

**Prerequisite the student must already have.** A Claude Pro or Max plan.
The Free plan has no scheduled tasks and no Code tab. Without a plan the
student gets everything except the written work (see §6, "Coast without
Claude").

## 5. Jobs the product does, ranked by hours returned

These are the six groups the site sells today, restated for a server.

| # | Job | What the student stops doing |
|---|---|---|
| 1 | **Deadlines and calendar.** Every syllabus and Canvas date on a calendar feed, class blocks at real meeting times, study blocks planned backwards (14/7/3/1 days), Shabbat and study-window preferences honoured, changes detected nightly. | Reading syllabi, retyping dates, noticing a moved deadline |
| 2 | **Lecture notes and quizzes.** New slides, readings and transcripts staged each night; the student's Claude writes one note and one quiz per chapter; weekend review surfaces the week's quizzes. | Making notes, building a study guide before finals |
| 3 | **Homework drafts.** A brief per new assignment with the course AI policy quoted at the top; the student's Claude drafts a document, a LaTeX file for maths, or a source file for code; the student edits and submits themselves. | The blank-page hour on every assignment |
| 4 | **Mock exams.** Staged a week out, leaning on the lectures, at moderate difficulty. | Guessing what the exam covers |
| 5 | **The dashboard.** Now, Week, Due, Classes, Status, Settings. Phone-friendly, behind sign-in. | Checking five Canvas courses |
| 6 | **Status.** Current grade per course from Canvas's own algorithm with drop rules, GPA card with the max the term can reach, attendance allowance. | Working out where they stand |

**Dropped from the hosted launch, deliberately.** School mail triage (needs
a Gmail scope Coast will not ask for), iCloud folder watchers (Mac-only),
the phone-decision watcher (replaced by the Settings card), NotebookLM
feeding (author's workflow, not a product feature). Recordings survive only
as a local helper, see §6.

## 6. Scope of the launch

**In.**

- Google sign-in with the basic profile scope. One account per Google
  identity; a Canvas token bound to it.
- Canvas ingest for every course the student is enrolled in, nightly, with
  the "what changed" diff. Registrar timetable read by the student's Claude
  in the student's browser at onboarding, as today.
- Syllabus extraction into the per-course policy: dates, weights, drop
  rules, attendance, AI policy with the sentence it came from.
- A per-student calendar feed (ICS subscription URL) carrying classes,
  deadlines and study blocks. Idempotent, never deletes what it did not
  create.
- The remote connector: OAuth-protected, a small set of tools, scoped to
  one student per token.
- The nightly staging job on the server, and a scheduled task template for
  the student's Claude that calls the connector at 02:00.
- Notes, quizzes, mock exams and drafts stored on Coast; PDF and Word
  download; LaTeX compiled on the server; code homework produced as a
  source file.
- Dashboard behind sign-in, same five tabs plus Settings, same theme and
  text-size preferences.
- **Connect Google** as an opt-in: Docs mirror of notes and drafts, and
  Calendar write-back, behind the file and calendar-events scopes only.
  Ships unverified with the warning screen for the cohort; public after
  Google's review.
- Stripe: the $10 first month via Payment Link, account activation on the
  webhook, referral code on `client_reference_id`, read-only mode at
  expiry.
- The security floor in §9.
- Migration of the trial cohort's `data/` folders into their hosted
  accounts.

**Coast without Claude.** A student who signs in but never adds the
connector still gets jobs 1, 5 and 6 in full, and the staged briefs and
material as downloads. The dashboard tells them what the connector would
add. This is the fallback, not a tier.

**Out, until a later decision.**

- The code-homework test loop on the server. Running a student's tests is
  running untrusted code; it needs a sandbox that is not in the three
  weeks. At launch the source file is drafted and downloadable and the
  tests are not run.
- Lecture recordings beyond the local helper. The helper transcribes on
  the student's machine and posts the transcript; Coast files it. Server
  transcription is an add-on decision with its own price.
- ~~An on-site editor for notes. Downloads and the Docs mirror cover editing.~~
  Reversed the same night: decision
  `2026-09-07-notes-and-drafts-are-editable-on-the-site.md`.
- Windows. The hosted product needs nothing local except the optional
  recordings helper, so the Windows port of the local build is not on this
  path.
- Spaced repetition, professor-emphasis model, email drafting, course
  selection. Unchanged from the 2026-09-02 resequencing.
  Email drafting reversed 2026-09-12: decision
  `2026-09-12-email-to-instructors-goes-through-the-students-own-agent.md`,
  through the student's own agent, never through Coast.
- Anything that ranks assignments, labels work skip or satisfice, or
  predicts a grade. Removed 2026-09-02 and stays removed.

## 7. Success measures

Measured on the cohort during weeks 4 to 8, reported on the Status tab for
the student and in an admin view for Ari.

| Measure | Target | How measured |
|---|---|---|
| Onboarding time, sign-in to first dashboard | under 15 minutes, no help | timed with each cohort student |
| Nightly server job success | 99% of student-nights complete | job table |
| Connector runs that complete | 90% of scheduled runs submit at least what was staged | run log per student |
| Deadline coverage | every syllabus date and Canvas due date on the feed within one night of appearing | diff against Canvas |
| Hours returned | the student says it is worth the semester price; cohort answers the FEEDBACK.md questions | debrief |
| Grade | no cohort student's current grade falls in a course they used Coast in | Canvas scores, self-reported |
| Zero cross-tenant reads | none | isolation tests in CI, every deploy |

## 8. Pricing and billing

As decided 2026-09-06 and 2026-09-07: the launch offer is a $10 first
month, then one purchase per semester at a price set after the first
month's data ($59 working figure). Referral pays $10 when a referred first
month clears (decision 2026-09-07, superseding the $5 figure), via the Payment Link's `client_reference_id`. One Stripe
product at launch.

What hosting changes: expiry is now enforced on the server, so the
Ed25519 licence line in `.env` is a local-build mechanism only and is not
carried over. An expired account goes read-only (dashboard and downloads
stay, nightly staging and the connector stop) for 30 days, then is deleted
with its coursework per §9.

## 9. Constraints carried into the hosted product

From the decision log, all still binding:

- Canvas personal access token, pasted by the student, never OAuth, never
  scraping. Coast renews it itself a week before expiry (89-day ask at YU).
- The extracted AI policy is quoted at the top of every brief. Coast drafts
  in any course; the student submits.
- Ingest and extraction are separate passes with separate storage; the
  extraction cache is keyed on `(file_id, content_hash)` and is now shared
  per course.
- Grading maths per `grading.py`: subset-optimised drops, zero-point items
  count, weights above 100 not renormalised, weighted grading periods
  refused.
- Every chapter is its own note and quiz; nothing is folded into a
  neighbour.
- Every Canvas response that paginates goes through `paginate()`.
- LLM output is validated into pydantic models, never raw dicts.

Security obligations, from the hosted decision:

- Tokens and grants encrypted at rest with envelope encryption; the key
  lives in the host's secret store, never in the database or logs.
- Tenant isolation enforced in Postgres with row-level security, and a
  test suite that tries to cross it, run on every deploy.
- Least data: extracts, notes, drafts, grades. No raw audio. A stated
  retention period and deletion on cancel.
- Every syllabus, prompt, page and file treated as untrusted text; every
  connector call scoped to one student so an injection cannot reach another.
- Encrypted backups, restore tested before the cohort joins.
- A privacy policy that says plainly what is stored and what is pooled.
- Someone on call for the nightly run.

## 10. The moat, as a schema rule

Two kinds of data, two promises.

**Pooled per course and university, consented to in the sign-up terms:**
the syllabus extract (dates, weights, drop rules, attendance, AI policy),
meeting patterns, the instructor, the material list, chapter boundaries,
and aggregate drafting lessons learned from edits (the pattern, never the
text). A second student in the same section inherits all of it on day one.

**Private to the student, never pooled:** the Canvas token and Google
grants, grades and GPA, drafts and edited drafts, notes and quiz answers,
attendance, preferences, calendar feed.

The schema is written for this from the first migration: `universities`,
`terms`, `courses` (a section in a term), `course_materials`,
`course_extracts`, then `students`, `enrolments`, and every private table
keyed by `student_id` under row-level security.

## 11. Decisions Ari has made, and the one left

Ruled 2026-09-07, each with its own decision file: Fly.io with Fly
Postgres and R2; syllabus extraction on the server on Ari's key, cached per
course; recordings as a local helper only; retention as written in §9 and
§10, pooled course data consented to in the terms.

Still open, and blocking launch but not the build: the domain. The
support address is set (2026-09-14) and there is no waitlist: the site's
buttons land on `/signup` (decision 2026-09-14).
