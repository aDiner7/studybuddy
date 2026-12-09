---
title: "The daily task creates the Google Docs itself"
date: 2026-08-28
status: accepted
owner: Ari
---


The 07:09 Claude task now does the whole loop: stage assignments → fetch new
slides → **write notes and a quiz as Google Docs** → draft the homework →
rebuild and republish the dashboard.

**Step 3 only runs when there is new material.** `weekly_prep.py --fetch` exits 0
when nothing is new and the task skips straight past, so a quiet week costs
nothing and produces no spurious notes.

**`scripts/add_note.py` exists so the task never hand-writes frontmatter.** It
validates the week format and the URL scheme, writes the file, then **parses its
own output back** and fails if the result is unreadable. Frontmatter is
`key: value` split on the first colon and a URL contains `https:` — exactly the
kind of thing a hand-written entry gets subtly wrong, producing a dead link or a
silent empty card on the dashboard. Round-trip verified.

**The task is told to read every Doc back after creating it.** This is the
lesson from today's own failure: `create_file` reported success with
`fileSize: "1"` on a document that had a stray tool-call fragment appended.
The response told me nothing; reading the document is the only real check. The
prompt says so explicitly, and says to trash and recreate on a bad result.

**Notes are written for revision, not as a slide dump** — what the week was
about, the mistake the lecture warns about, and anything required before the next
class. Plain text, because it becomes a Doc and markdown syntax would render
literally.

**Still gated on other people:** zero slides and zero assignments exist for the
current term, so the task will report "nothing new" until professors post. The
whole chain is built and idle.
