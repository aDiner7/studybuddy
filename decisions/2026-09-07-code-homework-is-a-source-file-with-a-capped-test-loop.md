---
title: "Code homework is a source file beside the brief, checked by a runner capped at three test runs"
date: 2026-09-07
status: accepted
owner: Ari
---

Follows the LaTeX decision of the same day. Ari asked what Coast does for a
CS student and the answer was: the code lands inside a Google Doc, in a
monospace box, and the student copies it out into a file by hand. The same
gap maths had that morning.

**Decision.** When Canvas lists a source extension among the accepted
uploads (`py`, `java`, `c`, `cpp`, `js`, `ts`, `go`, `rs`, `rb`, `cs`,
`kt`, `swift`), the brief asks the drafter for `<stem>.<ext>` beside it,
the way it asks for `.xlsx` and `.tex`. `upload_drafts.py` syntax-checks
the file, uploads it as-is beside the Doc under the name the prompt asks
for when it names one, and the dashboard lists that file first. A
spreadsheet extension wins over a source one when Canvas lists both,
because the instructor who lists `xlsx` is grading a workbook.

**Tests, capped.** `homework_prep.py` already downloads an attached
spreadsheet template beside the brief; it now downloads an attached test
file the same way (`test_*.py`, `*_test.py`, `*Test.java`, `*.test.js`,
`*_test.go`), as `<stem>.tests<suffix>`. `scripts/check_source.py <stem>`
syntax-checks the draft and, when a Python test file is beside it, runs
it in a scratch directory with the draft copied in under the expected
name. **At most three runs per assignment.** The count is kept on disk
beside the brief, so the cap holds across sessions and across nightly
re-drafts of the same assignment: on the fourth call the runner refuses
and says so. It is a refusal by the script, not a wall; a drafter that
calls pytest directly is outside the brief's instructions. The
brief tells the drafter to stop there and put the last failing output
under "Check these before submitting".

**Why a cap, and why three.** The file itself costs about what an essay
draft costs. The only way code homework gets expensive is a fix loop that
re-reads the file and the test output on every round, and the 02:00 task
spends from the student's own plan, whose five-hour window has to last
until they sit down in the morning. Three rounds catches the typo and the
off-by-one; a bug that survives three rounds is one the student should
see, and a run that never converges is exactly the run that must not be
allowed to keep going. Only Python tests are run; a Java or C test file
is downloaded but not executed, because the toolchain is not something
ONBOARD installs. When the brief carries no Source name the runner takes
the module the tests import; when it cannot tell, it does not run and
does not spend a run.

**Trust, stated.** Running the tests executes the instructor's file and
the draft as programs with the student's own privileges, in a scratch
directory that is a namespace, not a sandbox. The file is trusted because
of where it came from: the course's own Canvas page, behind the student's
login, the same place the starter code they would run by hand comes from.
That is a deliberate step past the syllabus pipeline, which only reads
PDFs. It is not extended to anything else: only a file whose name marks
it as tests is downloaded, only a `.py` one is run, and the handed-in
filename taken from the brief is checked to be a bare filename before it
reaches a copy or an upload, because the brief embeds the prompt. The run
count is reserved on disk under a lock before pytest starts, so an
interrupted run counts, and a counter file that cannot be read counts as
the cap reached.

**What this does not change.** The AI-policy quote at the top of the brief.
COM-1300 and COM-1320 run code-similarity detection with committee
referral; AI-written code tends to resemble other AI-written code, and in
a CHECK course the tool should be a reviewer, which is the student's call
to make and the brief's job to keep in front of them.

**Not built.** Running tests for other languages; reading an autograder's
hidden tests (not visible to anyone); a preference switch for test
running (the cap is the safety, and nobody has asked for a switch).

**Addendum, 2026-09-11, from the security review.** "The student's own
privileges" is exact and worth spelling out. The test file runs under
the student's user with the inherited environment, no network limit and
no filesystem limit, and pytest imports it, so code at module level runs
before any test does. From the repo root that reaches `.env` (the Canvas
token, which carries the student's full Canvas permissions, and the
Anthropic key) and `token*.json` (the Google OAuth refresh tokens for
Drive, Calendar and Gmail). One run is enough; the three-run cap bounds
cost, not exposure. Anyone who can attach a file to an assignment can
put code there: the instructor, a TA, or whoever holds a compromised
instructor account. Scrubbing the child's environment would not close
this, because the secrets are on disk under the same user; only a real
sandbox (`sandbox-exec` on macOS, `bwrap` on Linux, or a container with
no network and only the scratch directory mounted) would, and that is
the hardening this decision priced and declined. The decision stands
with that cost named. If it is ever revisited, the cheap step short of a
sandbox is to show the test file's contents in the brief so the drafter
reads it before the first run, since today the filename pattern is the
only gate.
