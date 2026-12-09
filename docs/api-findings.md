# Canvas API findings — verified 2026-08-27

Audited against the official Instructure docs. Everything in `docs/build-spec.md`
that contradicts this file is superseded.

## Corrections that change the code

**1. Throttling is HTTP 403, not 429.** Canvas returns `403` with the body
`403 Forbidden (Rate Limit Exceeded)`. The throttling doc says "429 Forbidden
(Rate Limit Exceeded)", which is self-contradictory and does not match observed
behavior. Retry predicate must be `status == 429 or (status == 403 and "Rate
Limit Exceeded" in body)`. A bare 403 must NOT be retried — retrying a real
permission denial burns quota and cascades into genuine throttling. There is no
`Retry-After` header; back off exponentially with jitter.
Docs: https://canvas.instructure.com/doc/api/file.throttling.html

**2. Permission denials are 401 *or* 403 — Canvas uses both.** `GET
/courses/:id/files` for a student typically returns `401` with
`{"status":"unauthorized"}`. Treating 401 as "bad token" would trigger a
spurious re-auth every time a course hides its Files tab. Distinguish on the body.

**AMENDED 2026-08-28:** PHY-1021 returns **403** for the same denial, with body
`{"status":"unauthorized","errors":[{"message":"user not authorized to perform
that action"}]}`. So the original claim that denials are "401, not 403" was too
strong — both codes occur for the same condition, on the same endpoint, in the
same account. The client already handles this correctly *because* throttling is
detected by matching `"rate limit exceeded"` in the body rather than by status
alone: a bare 403 falls through to `CanvasPermissionError` and is not retried.
That was the right call for an unrelated reason, and this is what would have
broken had 403 been treated as throttling.

**Consequence:** a denied Files tab is not the end of the road. The same file is
often published as a `File` item inside a module, reachable via
`/api/v1/files/:content_id`, which is how PHY-1021's syllabus was read.

**3. `per_page` has no documented maximum.** Default is 10; 100 is convention
only, endpoint-dependent, and silently clamped. Never infer "last page" from a
short response. Terminate only on absence of a `next` link — `last` is
frequently omitted. Follow `next` verbatim; it is opaque, absolute, and already
carries every param.
Docs: https://canvas.instructure.com/doc/api/file.pagination.html

**4. `apply_assignment_group_weights` lives on the Course object.** `group_weight`
is populated even in courses that do not use weighting, so reading it without
checking the course flag is the most common way to compute a wrong grade. When
the flag is false, ignore weights and use raw total points.
Docs: https://canvas.instructure.com/doc/api/courses.html

**5. `computed_current_score` is not on the enrollments endpoint.** Two shapes:
`/users/self/enrollments` returns a nested `grades` hash (`current_score`,
`final_score`); `/courses?include[]=total_scores` returns flattened
`computed_current_score`. Normalize. `current_score` excludes ungraded work;
`final_score` treats ungraded as zero. That distinction is documented on the
gradebook side, not in the API reference — treat as established behavior, not
contract.

**6. Meeting times and locations are unavailable *from the API*.** The Section
object has no meeting day, time, room, or building — `start_at`/`end_at` are
enrollment date ranges. The course `calendar` field is only an ICS URL.
`calendar_events` carries `location_name` only when an instructor typed one
manually, which most do not. Do not build scraping for this.

**AMENDED 2026-08-27: check the syllabus before asking the user to type it.**
The API half of this finding stands, but the conclusion "enter the class blocks
by hand" was too strong. `MAT-1160`'s syllabus carries the whole thing:

    Days/Time : Tuesdays/3:00 PM- 4:15 PM; Thursdays/3:00 PM- 4:15 PM
    Room : Furst Hall, Room F215
    Duration : August 26th, 2025 - January 1st, 2026

That is days, clock times, room, and semester bounds — exactly the calendar-fill
input. It is **1 of 6** readable syllabi, so hand entry remains the fallback, not
the default. Syllabus first, then ask.

**7. `rules` keys are omitted, not zeroed.** `rules` is null when unset, and
`drop_lowest`/`drop_highest`/`never_drop` are absent rather than 0/[] when not
configured. `never_drop` is a list of assignment IDs.

## Endpoints the original plan was missing

| Endpoint | Why |
|---|---|
| `GET /api/v1/planner/items` | Everything due across ALL courses in one call. Replaces the N-courses fan-out and removes most rate-limit exposure. |
| `GET /api/v1/users/self/missing_submissions` | Server-computed past-due-with-no-submission. |
| `GET /api/v1/users/self/enrollments` | All grades in one call; also the least permission-fragile route. |
| `include[]=concluded` on `/courses` | Server-computed current-vs-past. **Useless at YU — see the retraction below.** |
| `bucket=upcoming\|overdue` on assignments | Server-side filtering. |
| `GET /courses/:id/settings` | Authoritative `hide_final_grades`, `grading_standard_id`. |

## Fields that silently corrupt grade math if ignored

`omit_from_final_grade`, `grading_type == "not_graded"`, `points_possible` null
or 0, `apply_assignment_group_weights`, `never_drop`.

## Two things to respect

`due_at` is already override-resolved for the requesting user — `all_dates` and
`overrides` are unnecessary and teacher-oriented.

`hide_final_grades`: when a course hides totals, `include[]=total_scores` is
ignored on `/courses`, but it is undocumented whether the enrollments `grades`
hash is likewise suppressed. Check the course flag and suppress locally rather
than trusting the API to have done it. Surfacing a total an instructor
deliberately hid is a trust problem, not just a bug.

## Grading standards

Do not assume a 90/80/70 letter scale. Read `grading_standard_id` from course
settings — institutions vary, and `floor_score` is meaningless against the
wrong scale.


## Retraction — `concluded` is not a usable term filter at YU

**Verified against the live API 2026-08-27, after the token was wired.**

The endpoints table above claimed `include[]=concluded` gives server-computed
current-vs-past from course AND term dates. That is true of the field's
definition and false in practice here: **every YU term returns
`start_at: null` and `end_at: null`, and every course returns `end_at: null`.**
With no dates, Canvas can never compute `concluded`, so it is `false` on
everything and filtering on it is a no-op.

Observed: `enrollment_state=active` plus the concluded filter returned **16
courses across 5 terms** — Fall 2025 (402), Zman Stav 2025 (403), Spring 2026
(506), Zman Aviv 2026 (507), Fall 2026 (511) — plus an SGC Career Hub sitting in
the Default Term (1), which is not a course at all.

**Replacement:** select the highest `term.id`, excluding term 1. Term ids
increment per term at this institution. This is an **observed convention, not a
documented contract**, so `current_term_id()` logs the term it picked, and
`CANVAS_TERM_ID` in `.env` pins it manually.

**Known failure mode:** a future term opens for registration before the current
one ends, outranking it with one or two courses. `select_current_courses()` warns
when the chosen term has fewer courses than the term below it — which it does
right now, correctly: Fall 2026 has 1 course, Zman Aviv 2026 has 4.

## Grading facts observed on the live account, 2026-08-27

- **`apply_assignment_group_weights` is `false` on 15 of 16 courses.** Only
  POL-2290 weights its groups. The unweighted raw-points path is the primary
  case for the leverage engine, not the fallback.
- **`hide_final_grades` is `true` on COM-1320 (Data Structures).** Suppress that
  course's total locally per the rule above.
- **`grading_standard_id` is `null` on every course**, so the letter scale comes
  from an account-level default not visible on these endpoints. `floor_score`
  remains blocked on establishing the real scale — do not assume 90/80/70.
- **`/grading_periods` returned `[]`** on every course probed. The weighted
  grading-periods refuse-gate is unlikely to fire here, but confirm across all
  courses before relying on that.

## The school record's routes, from the docs, 2026-11-10 (live check owed)

Step 0 of `tasks/school-record-plan.md`. Answered from Canvas's published API docs
(`submissions.html`, `courses.html`), not yet from a live token: the local `.env`
token returns 401 since the local build was retired, and the hosted token is read
only on Fly. `.claude/diag-school-record-probe.py` (read only, scrubbed output) is
the live check; its fixtures are owed to `tests/fixtures/`.

- **(a) Rubric and comments.** `GET /api/v1/courses/:id/students/submissions`
  with `include[]=rubric_assessment&include[]=submission_comments`. With
  `student_ids[]` omitted it returns the calling user's own submissions, one per
  assignment including unsubmitted ones, and a student may list only their own.
  `rubric_assessment` is `{criterion_id: {points, rating_id, comments}}`; a
  `SubmissionComment` carries `id, author_id, author_name, author, comment,
  created_at, edited_at, media_comment`. Coast stores `author_name`, `comment`
  and `created_at` only. `canvas_client.my_submissions()` makes this call.
- **(b) Courses no longer active.** Coast already sends `enrollment_state=active`
  to `/api/v1/courses`, and it works, although the docs list `enrollment_state`
  only on `GET /api/v1/users/:user_id/courses` (values `active`,
  `invited_or_pending`, `completed`). `state[]=completed` filters on the course's
  own `workflow_state` instead. Which of the two lists a past term's courses at
  YU is the probe's first question; unverified.
- **(c) A concluded course stays readable** unless the course object says
  `access_restricted_by_date: true` ("this user is currently prevented from
  viewing the course because of date restriction settings"). Whether YU sets
  that is unverified; the backfill (step 3) skips and counts a refusal either way.
