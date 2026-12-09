---
title: Every account is checked every three hours, and a cloud routine works the red ones
date: 2026-10-06
status: accepted
owner: Ari
---

# Every account is checked every three hours, and a cloud routine works the red ones

Ari, 2026-10-06, after a new sign-up's first run stopped partway with 19 notes
left and nothing told him. The 07:00 alert reports the night, once a day; it
cannot see an afternoon first run cut short.

- `health.py` judges every living account green, amber or red with fixed rules
  over `admin_health` (migration 0121): SETUP_STUCK, FIRST_RUN_CUT, RUN_CUT,
  QUIET, QUEUE_AGING, CLAIM_STUCK, REFUSING, NIGHT_FAILED. No model; the same
  rows give the same verdict. Amber is a rule inside its grace window.
- The admin sees it at /admin/health. The loop reads `GET /admin/health.json`
  with a bearer token (`COAST_HEALTH_TOKEN`), which opens that route alone and
  never takes the admin's cookie. The cloud routine holds no Fly credential.
- What leaves the server is an account's id's first eight characters, counts,
  times and tool names; never an email, the work, or a refusal's words, which
  can quote the agent's own (a policy sentence it claims the syllabus holds).
- A cloud routine, `coast-health`, every three hours, keeps one Plane card per
  account and reason (label `health`) and closes it after two green passes.
  A cause in Coast's code becomes a failing test and a fix on its own branch
  and a pull request owing a Codex pass. It never merges, deploys, writes to
  production, changes an account or messages a student.

Plan: `00-inbox/2026-10-06-account-health-loop-plan.md`.
