# data/

One student's semester, as the retired local build left it. Everything here
except `yu-no-class-days.json` and `recordings/README.md` is untracked; a fresh
clone starts empty and nothing refills it (the local build and its onboarding
guide were retired on 2026-10-01,
`decisions/2026-10-01-the-local-build-is-retired.md`). Do not commit anything
from this folder.

- `profile.md` -- who the student is, read by `CLAUDE.md`
- `extracts/<CODE>.json` -- one syllabus extract per course; the schedule,
  weights, key dates, and AI policy everything else reads
- `course-credits.json`, `course-instructors.json`, `gpa.json`,
  `study-preferences.json` -- hand-edited inputs
- `roster.json` -- provenance of what Canvas has served, for drop detection
- `notes/`, `exams/`, `drafts/` -- generated coursework
- `*-docs.json`, `notebooks.json` -- indexes of the Google Docs and notebooks
  created for the student
- `cache/` -- downloads, logs, the built dashboard, and job state
- `recordings/` -- lecture audio drop point; stays on this machine
- `yu-no-class-days.json` -- Yeshiva's academic calendar, tracked because it
  is about the university, not the student
