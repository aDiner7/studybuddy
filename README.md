# StudyBuddy (Canvas MCP)

*Formerly Coast. The decision log and `docs/` keep the old name, because they are the record of what was decided when.*

StudyBuddy lives in a student's Canvas and in the chat they already use (Muse,
ChatGPT or Claude). It keeps every deadline in view, and when the student
asks, their own chat agent writes lecture notes, quizzes, mock exams and
homework drafts from the course material. The student reads and rewrites
anything before it is handed in; StudyBuddy never submits work.

It ran as a hosted service from September 2026 and is shutting down in
December 2026 ([decision](decisions/2026-12-09-coast-shuts-down-and-is-published-as-studybuddy.md)).
This repository is its source, published so anyone can read exactly what it
did with a student's Canvas account, read its design decisions whole, or run
it themselves. `app.studybuddy.example` throughout stands for your own host:
set `STUDYBUDDY_BASE_URL` to it, run
`python scripts/set_extension_host.py https://your.host` for the Chrome
extension, and rebuild the phone shortcut as `tools/README.md` says.

**Objective: minimise `hours_spent_on_school` subject to `grade >= target + buffer`.**
Not maximise grade, and *not* maximise `grade / hours` — that ratio prefers 50%
in one hour to 90% in twenty.

## What StudyBuddy does with your Canvas

Every claim here points at the code that makes it true.

- **It connects through the StudyBuddy for Canvas extension** ([`extensions/`](extensions/)).
  Students who connected earlier with a Canvas access token keep it until they
  add the extension; that token is stored encrypted with a key that is not in
  the database ([`src/studybuddy_server/crypto.py`](src/studybuddy_server/crypto.py)).
- **It reads; it does not hand in.** Drafts go to the student, who submits
  them. StudyBuddy does not read or enforce a course's AI policy; knowing it is the
  student's job ([decision](decisions/2026-10-13-coast-no-longer-reads-the-ai-policy.md)).
- **Your coursework is yours.** What the extension sends (files and their
  text, grades, the course's reading) is kept on your account alone
  ([`src/studybuddy_server/ingest.py`](src/studybuddy_server/ingest.py)); only a
  course's code, name and term are shared, so classmates see the same class.
  Only for a student still connected with a Canvas token are more facts
  about the course section (syllabus, meeting times, posted material) shared
  with other StudyBuddy students in it. Grades, drafts, notes and preferences are never pooled. The
  full policy is [`src/studybuddy_server/legal.py`](src/studybuddy_server/legal.py),
  served at `/privacy` on the host it runs on.
- **Deleting your account revokes, then deletes.** StudyBuddy asks Canvas and
  Google to cancel its access, then removes your rows, and tells you which
  revocation the other side did not confirm
  ([`src/studybuddy_server/account.py`](src/studybuddy_server/account.py), `delete_account`).

## How it is built

| | |
|---|---|
| `src/studybuddy_server/` | the hosted service: a FastAPI app and a worker, with Postgres, and the MCP connector the student's chat agent calls |
| `src/studybuddy/` | the library it imports: the Canvas client, the grading maths, syllabus extraction |
| `extensions/` | StudyBuddy for Canvas, the Chrome extension that connects Canvas |
| [`docs/DECISIONS.md`](docs/DECISIONS.md) | every design decision since August 2026, and why |
| [`docs/hosted-behavior.md`](docs/hosted-behavior.md) | what the service does on each surface, rule by rule |

Tests: `python -m pytest`. The server tests start their own Postgres cluster
and need `postgresql@16`; without it they are skipped, not failed. A few
tests read a real semester under `data/`, which is not published, and skip
or fail without it.

## What it learned the hard way

Each of these is recorded in [`docs/DECISIONS.md`](docs/DECISIONS.md):

- **Canvas is not the schedule.** Canvas showed 3 courses; the registrar
  showed 9 registrations. The authoritative source is the registrar.
- **`due_at` is UTC, and reading its date is a day-late bug.** A deadline of
  23:59 Eastern arrives as `03:59Z` the next day.
- **Canvas does not drop assignments by individual score ratio.** It keeps
  the *subset* that maximises the aggregate; the divergence can approach 100
  group percentage points ([`src/studybuddy/grading.py`](src/studybuddy/grading.py)).
- **Quoting a course's AI policy to an agent made it refuse homework.** StudyBuddy
  stopped reading the policy and left it to the student.

## About this repository

It is a snapshot of a private repository, made by `scripts/export_public.py`,
with real people's names and addresses replaced by placeholders. Outside
contributions are not being taken yet. Questions: arielddiner7@gmail.com. Security
reports: see [SECURITY.md](SECURITY.md).

Licence: [MIT](LICENSE). One dependency, PyMuPDF (`pymupdf`, used to read
PDFs), is itself licensed under the AGPL: if you ship or host StudyBuddy with
it, that obligation comes with it, unless you replace it or hold PyMuPDF's
commercial licence.
