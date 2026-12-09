---
title: "The agent reads the registrar page; nobody retypes a timetable"
date: 2026-09-05
status: accepted
owner: Ari
---

**Extends** the 2026-08-28 decision that the registrar, not Canvas or the
syllabus, is the authoritative schedule. That decision named the source;
this one automates reading it.

**What was wrong.** ONBOARD step 2 asked the student to log into Banner,
find View My Detail Schedule, and paste it or screenshot it into the
conversation; the agent then hand-wrote meeting times, term dates, rooms,
credits and instructors into one extract per course and two JSON files.
The Codex onboarding run on 2026-09-05 stopped dead at that step. Ari's
verdict: the whole point is that the student does not do this.

**Decision.** The registrar page is read by the agent, in the student's
browser session, and parsed by code.

1. Banner 9 Student Self-Service, `banner.oci.yu.edu/StudentRegistrationSsb`,
   reached from InsideTrack -> Students -> View My Schedule, has a term
   selector and a "Schedule Details" tab whose text carries, per registration:
   title, section, class begin and end, every meeting block (days, clock
   times, building, room, date range), instructors, CRN. The table above it
   carries the course code, credit hours and status. Both are needed; they
   join on CRN.
2. The onboarding agent opens that page with its browser tool. The student
   signs in through the university's CAS single sign-on. The agent selects
   each current term (the general term and its Zman twin), opens Schedule
   Details, and saves the page text to `data/cache/registrar/<term>.txt`.
   No Coast code ever logs in, stores a session, or sees a password: the
   session lives in the browser, and locked decision 1 (no scraping, no
   institutional approval) is not touched because nothing runs unattended.
3. `scripts/registrar_import.py` parses those files (`src/coast/registrar.py`),
   reports, and with `--apply` writes `data/registrar-schedule.json` and seeds
   `data/extracts/<CODE>.json` (meeting times, term dates, course name),
   `data/course-credits.json` (credit hours, and `groups.morning` from the
   Zman term) and `data/course-instructors.json` (primary instructor, email
   unknown). Syllabus-owned fields (components, key dates, policies,
   syllabus-listed class dates on an agreeing block) are never touched, and
   term dates only fill a blank: Banner's "Class End" is the end of the
   term with its exam period, 2027-01-05 for every Fall 2026 course, while
   the syllabus says when classes stop. Found on the first dry run against
   the author's data, where it would have added a fortnight of phantom
   classes to four courses.
4. A waitlisted section is recorded and never seeded; a registration with no
   published meeting times is seeded with none and named in the report.
5. Fallback when there is no browser tool: the student selects all on that
   page, copies, and pastes into the file. Same parser, same result.

**What the parser refuses.** A page without the term header, without table
rows, without a Schedule Details block, or with a details block whose CRN is
not in the table. A partial import trusted for a semester is worse than a
loud stop.

**What it found on the author's own data, first run (dry).** Five of nine
extracts differ from the registrar. JTH-1101 in particular: the extract
carries a 10:00 block the registrar does not list, and the registrar lists a
Tue/Thu 11:00 block the extract does not. That is exactly the drift this
decision exists to catch; whether the registrar or the extract is right is
Ari's to confirm before `--apply` runs on the live clone.

**Not decided here.** Reading Banner's JSON endpoints directly
(`registrationHistory/reset?term=` then `classRegistration/getRegistrationEvents`)
would be tidier than page text, but they answered 503 and bounced to CAS from
a script context while the page itself worked. Page text is what the browser
tool reliably has. Revisit if the text format changes.
