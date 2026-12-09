# Coast hosted — roadmap

**Written:** 2026-09-07 · **Status:** draft for Ari's approval
**Reads with:** `docs/hosted-prd.md`, `docs/hosted-behavior.md`

Three weeks of daily sessions to a private beta with Ari on it, the cohort
in week four, public launch behind the waitlist when the cohort's first
week is clean. Google's verification runs beside all of it and holds
nothing up except the public "Connect Google" button. Every item carries
its own done-when; nothing moves to the next week on a promise.

Working rules that hold throughout: build in thin vertical slices; failing
test first for anything in `grading.py` and for every isolation rule; a
Codex adversarial pass and a green suite before each commit; one suite at
a time; the decision log appended whenever a choice is made.

## Week 0 — decisions, one sitting (Ari)

Done 2026-09-07: Fly.io, extraction on Ari's key, helper-only recordings,
retention wording, each a decision file in the index. Left for launch:
the waitlist destination, support address and domain.

## Week 1 — the hosted core on staging

Progress 2026-09-07, day 1: the package is `src/coast_server/` (one
pythonpath, one suite) rather than a top-level `server/`. Landed and green
in `tests/server/`: schema and RLS with the isolation suite migrating as a
non-superuser owner; envelope encryption; Google sign-in, sessions and
account states; the Canvas token step; ingest with snapshots, pooled course
rows and the change report; syllabus extraction on Ari's key with the
per-course cache; the calendar feed with classes, deadlines and study
blocks behind a hashed, shown-once secret; token renewal; the nightly
runner with per-step run records and student isolation; preferences; the
Docker image, Fly config, scheduler process and a CI job for the server
tests. Reviewed by four Codex passes and one in-house security audit, all
findings closed. Not yet: the deploy itself (needs the Fly account),
Sentry wiring beyond the DSN hook, the staging steps 7 to 9 of the night.

| Slice | Done when |
|---|---|
| Repo layout: `coast/` library unchanged, new `server/` package (FastAPI, SQLAlchemy, Alembic, Procrastinate on Postgres), Docker image with Tectonic and whisper.cpp | image builds in CI; `pytest` runs the existing suite plus `server/tests` |
| Schema, first migration, written for the moat: universities, terms, courses, course_materials, course_extracts; students, enrolments, tokens, private tables under RLS | migration applies clean; the isolation suite (two students, every private table) passes |
| Google sign-in, sessions, account states | a browser test signs in, is `waitlist`, signs out |
| Envelope encryption for tokens with the key in the host's secret store | a test proves a database dump contains no plaintext token; key rotation re-encrypts |
| Canvas token step: `/users/self` proof, doubled-paste refusal, instance check | onboarding step 2 passes against Ari's account on staging |
| Ingest and diff ported: the existing `canvas_client`, `paginate()`, dropped-course exclusion, raw payload storage | first ingest of Ari's account lands; a second run reports no changes |
| Syllabus extraction ported with the shared cache; OCR path | Ari's courses show extracts; a second account in the same section reuses them |
| Calendar feed: ICS with stable UIDs, secret URL, rotation | Ari subscribes on the phone; classes, deadlines and study blocks appear; a rotate invalidates the old URL |
| Nightly job steps 1 to 6 and 8 to 10 (everything except staging), retried, isolated | two staging accounts run; one forced failure does not touch the other |
| Deploy to staging with Sentry, structured logs, a health endpoint | a deploy from `main` is one command; an error appears in Sentry |

Ari supplies: the hosting account, his Canvas token on staging.

## Week 2 — the connector, the dashboard, the written work

Progress 2026-09-07, evening: the connector landed the same day as Week 1.
OAuth 2.1 with dynamic registration, PKCE (S256 only), a consent page, a
one-hour access token and a rotating ninety-day refresh token stored as
hashes, disconnect from Settings; the MCP endpoint (streamable HTTP, JSON
replies, protocol 2025-06-18) with the nine tools, size caps, idempotent
submits, six-hour claims and a 600-an-hour limit; the homework stager in
the night with the policy sentence quoted first; the task template on the
onboarding page. Later the same evening: notes staging, one item per
chapter with unnumbered files grouped by week, material text fetched once
and pooled per course, module resolution when Files is denied; then
mock-exam staging, three papers per exam inside the seven-day lead from the
written notes and the pooled material in the window, lecture weighting when
there is lecture material, a changed source set retiring unwritten papers.
Then the dashboard behind sign-in: six tabs rendered from the database
with the library's decisions, recurring blocks expanded through the closed
days and timetable swaps, draft status and markdown downloads on Due, the
weekend review on Saturday and Sunday, preferences saved on the account.
Then the GPA card and attendance on Status: the university's points table
and default bands pooled, each course's Canvas grading standard pooled by
ingest, credits on the registrar tool's timetable, term GPA, the
cumulative at this pace and the ceiling, the next-letter threshold per
class, absences from Roll Call against the syllabus allowance. Then the
downloads: PDF through PyMuPDF's HTML layout (no browser, no Cairo in the
image), Word through python-docx, LaTeX compiled by Tectonic on first
download with its log kept, every build cached per submission under the
student's scope. Then Connect Google: the drive.file and calendar.events
scopes only, the refresh token encrypted under its own context, disconnect
revokes at Google; each night the latest submissions become Docs under
Coast/<term>/<course>/<kind> through the library's upload, edited Docs
are read back as new versions, the calendar gets the feed's events through
the library's idempotent sync and only Coast's own families are pruned; a
refused refresh marks the grant broken and the Now tab says reconnect.
Then Mermaid: fences become pictures in the PDF, the Word file and the
Doc through the library's mermaid-cli renderer, cached per student by
source; the image carries Node, Chromium and mermaid-cli with a no-sandbox
puppeteer config, and Tectonic. Then mirroring at submit time: a stored
submission goes to its Doc at once for a connected student and the tool
returns the Doc's URL; a Google failure never fails the submit, and the
night retries what was missed. Then the recordings helper: a device token
from Settings, shown once and stored hashed; a standalone script served by
Coast that transcribes with whisper.cpp on the student's machine and posts
the transcript; Coast places it by time with the library's matcher against
that day's expanded sessions, asks for the course when it cannot, refuses
audio whisper barely heard, pools the transcript as course material, and
the night stages a "Lecture of" notes item marked from a lecture, which
submit_notes carries into the note so the mock exams lean on it. Week 2 is
complete but for the privacy policy text and the Google verification
submission, which are Ari's. The deploy is prepared, not done: the Fly CLI
is installed, `scripts/hosted_deploy.sh` creates the app and Postgres,
generates the secrets, derives both database URLs and deploys, the release
command creates the app's login role, and `docs/hosted-deploy.md` lists the
four things only Ari can supply: the Fly login, a Google web OAuth client
with the two callback URIs, the Anthropic key, and `.env.hosted`. From
Week 3's rows, done early: encrypted backups (an AES-GCM `pg_dump` under
its own key to R2 after every night, thirty days kept, a restore
rehearsed by the suite against a throwaway cluster) and the key rewrap
command, which re-wraps every stored secret under the current key without
decrypting and skips, counts and logs a key no longer configured; and
the on-call alert, a 07:00 check the worker runs over every linked
student's night, one push message to a phone through a webhook URL, plus
a heartbeat after each night for a dead-man's switch; and the custom
domain as one variable of the deploy script (certificate, DNS records,
base URL), waiting only on a domain being chosen; and the migration of a
local build's folder (`coast_server.import_local`), rehearsed over Ari's
own data into a throwaway database with nothing skipped; and billing:
the Stripe webhook with signature checking, activation through a door
with the expiry the link implies, held payments claimed at sign-in, the
referral code and $5 ledger on a first month only, and the nightly expiry
to read-only and purge after thirty days; and the payouts around it: a
payout handle per student, an admin ledger with CSV and Mark-paid, and a
first-of-the-month reminder of what is owed. The transfer itself stays a
hand action, by design. The privacy policy and terms are drafted and
served at `/privacy` and `/terms`, every line matched to what the code
does; they wait on Ari's approval and the support address. The
marketing site was rewritten for the hosted product the day before
(commit 0e31652 in the site repo); tonight its pooled-data line was
widened to match the policy and the two payout placeholders filled, the
page rebuilt and not published: the public pin moves only with Ari's
approval of the privacy text, and the six placeholders left are his
facts (prices, links, refund window, support address, terms URL). Two
after-launch items were pulled forward the same night, each with a
decision: the on-site editor, and spaced repetition (SM-2 cards from the
quizzes, a review page, a fifteen-minute block per day with cards due on
the feed and the Google mirror, an Anki export). Then the emphasis model:
per course, the headings of the student's notes counted across recorded
lectures, decks, homework prompts and syllabus dates, stored pooled and
carried into every notes and mock-exam brief as counts with one rule.
Then the rest of feature 10: practice and past-paper files are filed as
their own kind and carried into every mock-exam brief with a shape rule,
and the paper's page lets the student tick what they missed, each miss a
card due today with the answer key on its back.

Review, 2026-09-08: two Codex passes over the whole server (the security
core, then the pipeline with a re-check) found nine and thirteen items,
every one closed the same day: a billing role of its own, private
recordings and private emphasis, codes burnt and grant generations bumped
on disconnect, a token family that dies with a replay in any order,
bounded bodies and registrations, an allowlist of Coast's two payment
links, one referral per referred student under a row lock, read-only
expired accounts, idempotency over content and authored meta, LaTeX in a
real sandbox with a warmed cache and no network, a network-less diagram
renderer, backups that keep privileges and hide the password, a
compare-and-swap rewrap, alerts without emails or exception text, a
scheduler that sleeps in elapsed time, per-student synthetic course ids
that never replace a canonical extract, and a helper that retries.

| Slice | Done when |
|---|---|
| OAuth 2.1 server for the connector: dynamic client registration, PKCE, per-student tokens, revoke from Settings | Claude Desktop adds the connector and `whoami` returns Ari |
| The nine tools per behaviour §5, with validation, size caps, idempotency, claims, rate limit | a tool-by-tool test suite; an injected instruction in a brief is returned as text and changes nothing |
| Staging step 7: notes items one chapter each, homework briefs with the policy quoted and the format decision, mock exams a week out, weekend review | Ari's account stages the right items from a night's changes; a re-run stages nothing twice |
| Storage of notes, drafts, mock exams as versions; PDF and Word build; Mermaid to images; Tectonic compile with timeout and no shell escape | a submitted note downloads as PDF and Word; a bad `.tex` stores its log |
| The scheduled-task template text, and Ari's own task pointed at staging | one real 02:00 run completes and `report_run` closes it |
| Dashboard behind sign-in from the existing templates: six tabs, preferences on the account, banners | Ari uses it on the phone for a day; screenshots in the PR |
| Connect Google behind a flag: `drive.file` and `calendar.events`, Docs mirror, Calendar write-back with owned UIDs, nightly read-back of edits | Ari's notes appear in Drive; a moved deadline updates in place; an edit in the Doc is recorded as a version diff |
| Privacy policy and homepage copy for the Google submission | Ari approves the text; the verification request is submitted |

Ari supplies: approval of the privacy policy, the Google submission.

## Week 3 — hardening and Ari's semester

| Slice | Done when |
|---|---|
| Security review pass: `agent-skills:security-auditor` on the server, then a Codex pass; fixes landed | no open high finding |
| Backups: nightly encrypted Postgres dump to R2, restore rehearsed | a restore on a fresh database serves Ari's dashboard |
| Stripe: Payment Link webhook, activation, expiry, read-only mode, referral ledger, mismatch hold | a test purchase on Stripe's test mode activates a staging account; expiry flips it read-only |
| Account export and deletion | an export downloads; a deletion leaves no private rows and revokes grants |
| Migration script for a local `data/` folder | Ari's own folder imports; the dashboard matches the local one |
| Ari's semester moved to production; local launchd jobs off | seven consecutive clean nightly runs and 02:00 tasks on production |
| On-call: alert on a failed nightly job or a run not closed by 07:00 | the alert fires on a forced failure and reaches Ari's phone |
| The site rewritten for the hosted product: privacy, pricing, what you need, no "never leaves your machine", no "read every line"; waitlist button wired to the decided destination; public pin moved | Ari approves; the public share shows the new version |

Ari supplies: daily use and bug reports, the Payment Link.

## Week 4 — the cohort

| Slice | Done when |
|---|---|
| Cohort accounts as Google test users; their `data/` folders migrated; local builds retired | each cohort student signs in and sees their own semester, nothing else |
| Timed onboarding with each, no help | each under fifteen minutes; every question logged as a bug |
| Two universities in the schema, even if the second is a fixture | the isolation and pooling tests pass with a second university present |
| Success measures reported on an admin view | the PRD §7 table has numbers |

Public launch follows the first clean cohort week; there is no waitlist
(decision 2026-09-14). Launch means: the Payment Link live, the site's
buttons landing on `/signup`, support address answering.

## Weeks 4 to 8 — while Google reviews

- Fixes from the cohort, in order of hours returned.
- Google verification clears: the "Connect Google" button goes public and
  the unverified warning and seven-day expiry disappear. If it does not
  clear, the feed and downloads carry everyone; nothing else waits.
- The semester price is set from the first month's data.

## After launch, each behind its own decision

In rough order of hours returned per week:

1. **Code test loop on the server** in a sandbox (no network, CPU and
   memory limits, three runs) so code homework is checked as it is locally.
2. **Recordings as a server add-on**, priced, if the cohort actually uses
   the helper.
3. **A second university**, driven by the first outside buyer: registrar
   reader, closed days, Canvas edge cases.
4. **An on-site editor** for notes and drafts, only if the Docs mirror
   proves insufficient.
5. **Spaced repetition** from the quizzes, exported to Anki.
6. The rest of the 2026-08-29 leverage roadmap, unchanged in order.

Not on any list: Windows for the hosted product (nothing local to port),
school mail (Gmail scope), ranking, skip verdicts, grade prediction.

## What makes it slip

- A decision left open in week 0. Each one waits a day.
- Verification. Half the time is checking, as it was on the local build.
- The Max plan's five-hour window: two sessions a day, one at a time, no
  second Claude session on the machine while a suite runs.
- A second university's Canvas, which is why one is in the schema in week
  four even as a fixture.
