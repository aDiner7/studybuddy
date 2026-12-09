---
title: Syllabus extraction runs on the server on Ari's API key; it is the one inference Coast pays for
date: 2026-09-07
status: accepted
owner: Ari
---

Ari, 2026-09-07. The hosted decision says the server does everything
except inference. This is the one exception: the syllabus extract (dates,
weights, drop rules, attendance, AI policy with its sentence) is produced
on the server with the Anthropic API on Ari's key, validated into the
existing pydantic model, and cached on `(file_id, content_hash)` per
course, so a second student in the same section pays nothing and waits for
nothing.

Why. It is pooled data, so it belongs to Coast and not to any one
student's Claude session. It was the longest onboarding step. It costs
cents per syllabus, once per section per term. Grade weights already ran
on the API for the same reason (`extract/weights.py`).

What stays on the student's plan: notes, quizzes, mock exams, homework
drafts, and the registrar read, which needs the student's browser.

Supersedes the `syllabus.py` line of 2026-08-27 that routed extraction
through the agent session, for the hosted product only; the local build
is unchanged.
