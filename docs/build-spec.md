# Canvas Agent — Build Spec v0.1

**Owner:** Ari · **Created:** 2026-08-27 · **Status:** pre-build

**Objective function:** maximize `grade / hours_spent_on_school`, not `grade`. Every feature is judged on hours returned per week, so time flows to QuickBill.

**Decisions locked (2026-08-27):**
- Canvas personal access token available -> direct REST API, no scraping, no OAuth.
- Personal tool first, hardcoded to ~5 courses. Productize only if it survives midterms.
- Homework automation is policy-aware per course (syllabus AI policy sets the mode).

### Objective

Maximize `grade / hours_spent_on_school`. Every feature is judged on hours returned per week.

### Architecture

```
┌─ ingest ──────────────────────────────────────┐
│ canvas_client.py   REST, token auth, ETag     │
│   /courses  /assignments  /files  /modules    │
│   /announcements  /submissions  /enrollments  │
└───────────────┬───────────────────────────────┘
                ↓
┌─ normalize ───────────────────────────────────┐
│ SQLite (single user) → Postgres if multi-user │
│ course, meeting, assessment, grade_event,     │
│ artifact(file/slide/recording), note, card    │
└───────────────┬───────────────────────────────┘
                ↓
┌─ extract (LLM) ───────────────────────────────┐
│ syllabus → weights, dates, policies, drops    │
│ slides   → notes, key claims, likely-exam     │
│ recording→ whisper → transcript → notes       │
└───────────────┬───────────────────────────────┘
                ↓
┌─ act ─────────────────────────────────────────┐
│ Google Calendar  · Google Docs  · Gmail draft │
│ weekly cron sweep  ·  daily deadline check    │
└───────────────────────────────────────────────┘
```

Design rule: ingest and extraction are separate passes with separate storage. Canvas data is cheap to refetch; LLM extraction is expensive. Cache extraction keyed on `(file_id, content_hash)` so a re-run costs nothing when nothing changed.

### Canvas endpoints assumed

| Need | Endpoint |
|---|---|
| Current courses | `GET /api/v1/courses?enrollment_state=active` |
| Meeting times/location | `GET /api/v1/courses/:id` → `calendar`, plus section `meeting_times` |
| Assignments + due dates | `GET /api/v1/courses/:id/assignments` |
| Weights | `GET /api/v1/courses/:id/assignment_groups?include[]=assignments` |
| Current grade | `GET /api/v1/courses/:id/enrollments?user_id=self` → `computed_current_score` |
| Files (syllabus, slides) | `GET /api/v1/courses/:id/files` |
| Weekly material | `GET /api/v1/courses/:id/modules?include[]=items` |
| Deadline changes | `GET /api/v1/courses/:id/announcements` + assignment `updated_at` diffing |

Pagination is Link-header based; one `paginate()` helper written first.

### Features, ranked by hours returned per week

**Tier 1 — build first**

1. **Grade-leverage engine.** For each upcoming assessment compute: `weight × (1 − current_score_in_group)` = points still at stake; `estimated_hours` from historical time or a per-type prior; `marginal_grade_per_hour` = points at stake ÷ estimated hours; `floor_score` = minimum score on this item that still holds the target letter grade. Output is a ranked list where bottom entries are labeled **skip** or **satisfice**.

2. **Drop-lowest and exemption detection.** Extract drop rules and final-exam exemptions from the syllabus into structured rules the leverage engine consumes.

3. **Attendance budget.** Parse attendance policy, track sessions elapsed, surface remaining allowable absences.

4. **Calendar inversion.** Business deep-work blocks and soccer are immovable. Class blocks (fixed) and study blocks (flexible, sized by the leverage engine) fill what remains.

5. **Deadline extraction + change detection.** Syllabus PDF → all exams/midterms/finals/milestones. Daily diff on `assignment.updated_at` and announcements; notify only on actual change.

**Tier 2 — exam protection**

6. **Weekly sweep → accumulating study notes.** Each week merges new material into a single structured doc per course — reorganize, dedupe, tighten — so finals week arrives with a finished study guide. `notes_version` history for diffing.

7. **Lecture recordings → Whisper → notes.** If Panopto/Zoom/Echo360 captures are posted to Canvas, transcribe and generate notes. Lets me skip lecture entirely.

8. **Spaced repetition, scheduled.** Quiz questions become SM-2 cards; due cards placed as 15-minute calendar blocks; export to Anki rather than building a review UI.

9. **Professor-emphasis model.** Track per-professor weighting signals (slide time per topic, repeated mentions, homework/lecture overlap, announcements) and weight notes and predicted questions accordingly.

10. **Predicted exam.** Emphasis model + past exams/practice problems in Canvas files + syllabus topic weighting → generated practice exam a week out. Misses feed back into the card deck as high priority.

**Tier 3 — communication and long-cycle**

11. **Announcement/email triage.** Canvas announcements + school email → daily digest, classified deadline-change / material-posted / logistics / ignorable. Only the first two surface.

12. **Drafted professor emails.** Extensions, clarifications, regrade requests, from a template library.

13. **Group project handling.** Detect group assignments, draft the opening plan-and-my-part message.

14. **Next-semester course selection optimizer.** Score candidate schedules on professor grade distributions, contiguous free blocks for business work, schedule shape, published workload signals.

15. **Weekly school-hours budget report.** Hours per course, grade trajectory, what was skipped and what it cost.

### Homework automation — policy layer

Each syllabus's AI policy is extracted into a per-course mode:

| Mode | Trigger | Agent produces |
|---|---|---|
| `FULL` | Syllabus permits AI on assignments | Draft + review packet: reasoning, sources, what to verify |
| `ASSIST` | AI permitted for learning, not submission | Worked example on a parallel problem, outline, source list |
| `CHECK` | AI prohibited | Review of what I wrote, errors flagged, nothing generated |
| `UNKNOWN` | No policy found | Defaults to `CHECK`, prompts me to confirm |

Store the mode alongside the exact syllabus sentence it came from, so classification is auditable and overridable.

Rationale: exams are proctored and carry most of the weight, so hours moved from homework-writing into the notes/SRS/predicted-exam pipeline buy more grade. And a tool that reads and enforces the professor's own stated policy is demoable and sellable; one that writes homework invites the institutional response that kills distribution.

### Scheduled jobs

| Job | Cadence | Does |
|---|---|---|
| `sync` | Daily 6am | Refetch Canvas, diff deadlines, update calendar, digest |
| `sweep` | Sunday 7pm | Pull week's materials, transcribe, rewrite notes, generate quiz + cards |
| `leverage` | Sunday 7pm after sweep | Recompute rankings, place study blocks |
| `exam_prep` | 7 days pre-exam | Predicted exam, card burst, blocks reserved |
| `retro` | Friday 5pm | Hours-spent report, grade trajectory |

### Known failure points already identified

- Meeting times frequently absent/wrong in the Canvas API; fallback is the registrar export or a one-time manual entry of five class blocks.
- Syllabus PDFs often scanned images → OCR needed (have Tesseract experience).
- Files endpoint 403s when a course restricts student file listing → fall back to `modules?include[]=items`.
- Personal access token carries full user permissions — `.env`, never committed, set expiry.
- Recordings may live outside Canvas with their own auth — verify before scoping feature 7.
- Estimated hours are guesses; log actual time for three weeks before trusting rankings.

### Weekend 1 scope

1. `paginate()` + `canvas_client.py` with token auth
2. Pull active courses, assignments, assignment groups, current scores → SQLite
3. Syllabus PDF → LLM → structured JSON: weights, dates, drop rules, attendance policy, AI policy
4. Grade-leverage ranking printed to terminal
5. Google Calendar write: class blocks + every extracted deadline

Nothing else. No notes, no quizzes, no homework, no UI.
