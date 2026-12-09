---
title: "The connector gains get_today, and notes for what a student hands their own Claude"
date: 2026-10-02
status: accepted
owner: Ari
---

# The connector gains get_today, and notes for what a student hands their own Claude

Ari, 2026-10-02. Two things said the same day. First, approving the probe
of a Coast page inside Claude: "start slice 1". Then, on where work is
done: "Why isn't it just going through Claude and the processed results
coming to coast?", and "as much work as possible needs to be done via the
MCP ... run on the user's own Claude subscription".

**Decision.**

- **`get_today`, read-only.** What needs the student this week and what
  their agent wrote in the last day, by the rules Today draws them with
  (`dashboard.load`, `dashboard._owed`). It exists because a page must call
  neither `whoami`, which stages work and records milestones, nor
  `list_work`, which the call log and the 07:00 alert read as an agent
  asking for work. `get_today` is not among the tools they read.
- **A file or a transcript handed to the student's own Claude is written
  up there, and only the note comes to Coast.** `notes_brief` says how:
  the notes format, the one-note rule and the private note a staged item
  carries, and stores nothing. `submit_handed_notes` files the note by
  `submit_notes`' own rules (a takeaway, a diagram, five questions that
  stand alone), making the item already done so nothing waits in the queue
  with no source behind it. The same class and chapter again is the same
  note, a version on.
- **Coast keeps no copy of that source.** Such a note cannot be rewritten
  later from its original, and `restage_notes` leaves it alone, as it does
  any item with no material text.
- **Both wait for the free week**, as the rest of the drafting does.
- **The server instructions say so in one sentence**, as the one case where
  a reading does not come from `get_item`.

**Not built: `submit_lecture`.** A first cut of this change stored a pasted
transcript for the server to stage later. It was removed before merging:
that is the pattern Ari turned down. Send to Coast, the phone shortcut,
still does exactly that, and stays, as a named exception for a phone with
no Claude open.

**Not changed.** The Upload page and `/helper/lecture`. They go in a later
change, once this path has been used for real.

**Cost.** `get_today` 69 queries, because it reuses Today's whole load;
`notes_brief` 9; `submit_handed_notes` 21. Pinned in
`tests/server/test_perf.py`.
