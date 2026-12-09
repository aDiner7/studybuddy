---
title: A lecture pasted into the chat is placed like one from Drive
date: 2026-10-07
status: accepted
owner: Ari
---

## Decision

A lecture transcript shared into the student's conversation (PR 60, live
2026-10-03) is no longer placed by "the class that ended last before it was
shared", read by the agent off get_calendar. The agent reads coast_read
`lecture_class` with no time, which Coast takes as now, and treats its course as
a suggestion to check against the lecture's subject, as the Drive lecture step
does (`2026-10-07-the-agent-checks-coasts-class-suggestion.md`). It still asks
the student when the subject leaves two classes or none, since the student is
there.

## Why

Ari asked for it the evening the Drive path was fixed: the same rule placed a
politics lecture saved after Physics under Physics. Coast taking the time
itself also spares the agent knowing the clock, which it often does not.
