---
title: "Task rehearsed end to end on a second real deck"
date: 2026-08-28
status: accepted
owner: Ari
---


Ran every step of the 07:09 task by hand, since the scheduled trigger cannot be
invoked from a session.

    STEP 1 homework_prep    -> no new assignments      (exit 0)
    STEP 2 weekly_prep      -> no new lecture material (exit 0, step 3 skipped)

Both correctly reported nothing, which is the right answer for the live term but
exercises none of the new code. So step 3 was rehearsed against a real deck:
COM-1320's `03-Arrays` → extracted text → notes and a six-question quiz written
in-session → two Google Docs → **both read back and verified clean** →
`add_note.py` index entry → dashboard rebuilt and republished.

The dashboard now lists two weeks, newest first, each with a summary and
`Notes →` / `Quiz →` buttons. Page is 15.8 KB with two weeks — the summary-plus-
link design costs about 0.7 KB per week, so a full semester stays trivial.

**The verification step earned its place immediately.** Both docs came back
clean this time, but the check is what caught the malformed first document an
hour earlier. It stays in the task prompt.

**What this run did NOT test:** the scheduled trigger itself, and step 2 actually
finding new material — both need the live term to have content. The logic of
every step is now proven; the wiring fires for the first time at 07:08.
