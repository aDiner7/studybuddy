---
title: "Syllabus extraction runs in-session, not through the API"
date: 2026-08-27
status: accepted
owner: Ari
---


**Decision:** Claude Code reads each syllabus and writes
`data/extracts/<COURSE_CODE>.json`, validated against `SyllabusExtract`. No
Anthropic API key, no `client.messages.parse()` call, no console credits.

**Why:** a Max subscription covers the Claude apps and Claude Code but grants no
API credits — the API is separately metered. The job is ~8 documents a semester,
run once each. Standing up and paying for a metered integration to automate a
twice-a-semester task is precisely the failure mode `CLAUDE.md` warns about:
making the tool smarter while costing more than it returns. Cost of the API path
would have been ~$0.10 per run plus a card on file plus the integration.

**Cost, stated plainly:** extraction is no longer automatic. When a professor
posts a syllabus mid-semester, that is a request to Claude Code, not a pipeline
event. Roughly twice a semester.

**The real consequence:** nothing machine-checks the extractor. `review_flags()`
is therefore the safety net and is deliberately non-repairing — it reports that
weights sum to 85 and refuses to normalize them, because silently normalizing is
how the engine ends up confidently ranking the wrong assignment. Every extract
records `source_file` and `extracted_by`. `ai_policy_mode` is a `Literal`, not a
`str`, because decision #4 gates submittable work on that field and a typo must
not become a mode.

**Revisit if:** the manual step becomes annoying. The API version is one function
against the same model with `review_flags()` unchanged as the gate.
