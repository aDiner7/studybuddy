---
title: "The decision log is one file per decision"
date: 2026-09-02
status: accepted
owner: Ari
---

`docs/DECISIONS.md` had grown to 86,575 bytes across 55 entries in one flat
file. `gbrain sync` began warning that it exceeds the content-sanity threshold,
which is a retrieval problem, not a tidiness one: the brain chunks per page, so
a single 86 KB page makes every decision compete with every other decision for
the same retrieval slots. A query about calendar uids was pulling chunks about
syllabus extraction.

**The 55 entries are now one file each under `decisions/`**, named
`YYYY-MM-DD-<slug>.md` with `title` / `date` / `status` / `owner` frontmatter.
`docs/DECISIONS.md` becomes the chronological index — still the entry point,
still what `CLAUDE.md` tells both sessions to read first, now 8 KB instead of 86.

**Why this axis and not another.** Two alternatives were available: split by date
(three files, but 2026-08-27 and 2026-08-28 hold 24 and 29 entries, so the
retrieval problem barely moves), or split by subsystem (calendar, leverage,
extraction, mail, dashboard — better, but it invents a taxonomy the repo does not
already have, and entries that span two subsystems have no obvious home).
One-per-file needed no invention: `RESOLVER.md` rule 2 already said decisions
belong in `decisions/` "with evidence, date, and status", and
`decisions/2026-08-31-canvas-agent-gets-its-own-brain.md` already established the
filename and frontmatter convention. The monolith was the thing out of step with
the repo's own documented rule, not the other way round.

**Content is unchanged, and that was verified rather than assumed.** The split
was mechanical: every entry body was copied verbatim, and a round-trip assertion
compared each written file back against its source. Non-whitespace character
count went from 68,395 to 68,233 — a delta of exactly 162, which is precisely the
54 inter-entry `---` separators (3 characters each) that are structural markup
rather than content. No entry was reworded.

**Four relative cross-references had to become explicit links.** Phrases like
"see the next entry" and "the entry above" are meaningful only in a single
ordered file and are silently wrong once entries are separate documents. They now
name their target and link to it. This is the one class of edit that touched
existing entries' text, and it was unavoidable: leaving them would have left four
false statements in the log.

**Cost.** `decisions/` goes from 1 file to 57. Adding a decision is now two steps
rather than one — write the file, add the index line — and an index line can be
forgotten, which a single append could not. That is the price of the retrieval
win, and it is why `CLAUDE.md` and `RESOLVER.md` were both updated in the same
change to state the two-step rule.

**Not done:** no entry was assigned `status: superseded`, even though several are
explicitly reversed by later ones (the REVERSAL, RETRACTION, REVISION and
CORRECTION entries). Inferring which earlier entry each one supersedes is a
judgement call per entry, and guessing wrong would put a false status on a
decision record. Every file is `status: accepted`; the supersession is stated in
the prose where it always was.
