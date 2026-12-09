---
title: "Mock exams are staged a week out, start at moderate, and lean on the lectures"
date: 2026-09-04
status: accepted
owner: Ari
---

**Requested:** one week before a midterm or final, three mock exams --
moderate, hard, extra-hard. Where notes exist that were written from a
transcribed lecture, the papers should be about those lectures, because
lecturers examine what they said in class more than what the slides say.

**Supersedes three parts of
[mock exams are staged from stated coverage](2026-09-02-mock-exams-are-staged-from-stated-coverage.md):**
the fourteen-day lead, the easy / moderate / hard tiers, and the brief's
silence on where the material came from. Coverage, the chapter filter, the
conservative window, the re-stage on a changed source set and the enforced
solutions all stand.

**Seven days, not fourteen.** `LEAD_DAYS` is 7. The papers are for the final
run-up, and a week out the lectures the exam draws on have mostly been given,
so the source set is closer to final and the papers are redone less often.
Cost: the study planner's furthest revision session (fourteen days out) no
longer has papers waiting; it has the notes and quizzes. Applies to every
kind in `EXAM_KINDS` -- a syllabus calls a midterm "Exam 1" as often as
"Midterm", so the kinds are not told apart.

**Moderate, hard, extra-hard.** An easy paper is recall, and the weekly
quizzes already ask that. The third paper goes past the real exam: edge
cases, unstated assumptions, the questions that separate the top of the
class. `LEVELS` drives `add_exam.py`'s flags (`--extra-hard-url`,
`--extra-hard-file`), the registry keys and the board's links, so the tier
names live in one place. The brief's frontmatter now records the tiers
(`levels:`), because the staging script rewrites a brief only when its
frontmatter changes: without that line a brief staged under the old tiers
would compare equal and its easy / moderate / hard papers would stand
forever (Codex review, 2026-09-04). A paper registered under the old tiers
keeps its links on the board until the exam comes inside the window; the
brief is then rewritten, the entry marked stale, and the session rewrites
the papers at the new tiers.

**Lectures over slides, said in the brief.** A note written from a recording
is already detectable (`notes.from_recording`, the `.m4a` in its source
line). The brief now marks each such note "from a recorded lecture" and,
when any lecture material is on the paper -- a marked note or a raw
transcript -- adds a Weighting section telling the session to draw most
questions from the lectures, phrased the way the lecturer framed them, with
the slides filling in what the lectures did not reach. For a slides-only
course the brief is unchanged: an instruction to weight material that is not
there would be noise.

**Provenance is part of the fingerprint.** The same note file rewritten
from a recording instead of the deck changes `sources_hash`, so the brief is
rewritten and the papers marked stale. Before this the source set was a list
of filenames and the rewrite went unnoticed.

**What is not done.** The scheduled session's own instructions (step 3b of
`canvas-homework-draft`, outside this repo) still name the old tiers and
flags until Ari updates them; the brief it reads carries the new ones, and
`add_exam.py` refuses the old flags, so the mismatch is loud rather than
silent.

**Update, later on 2026-09-04.** The scheduled task's instructions are
updated: step 3b of `canvas-homework-draft` now names the one-week lead,
the moderate / hard / extra-hard tiers, the `--extra-hard-*` flags, and the
brief's Weighting section. Dry runs against a scratch copy of the real data
staged ECO-1010 Exam 1 and the POL-1301 midterm with the new tiers, and a
synthetic POL-1101 exam produced the Weighting section from the two notes
written from recordings. The "not done" item above is done.
