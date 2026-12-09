---
title: Notes and drafts are editable on the site; a save is a new version
date: 2026-09-07
status: accepted
owner: Ari
---

Ari, late on 2026-09-07: build the on-site editor. Supersedes the "out
until a later decision" line for it in `docs/hosted-prd.md` §6 and the
"downloads and the Docs mirror are the only ways to edit" rule in
`docs/hosted-behavior.md` §9.

**The shape.** One plain text box per submission holding its latest
Markdown, LaTeX or source, with a preview. Save stores a new version
marked as edited on the site, the same way a Doc edit read back does;
downloads build from it, and a connected Google account gets it mirrored
at once. No rich text, no autosave, no concurrent-edit handling: a
student edits their own draft on one screen.

**Why now.** The cohort will not all connect Google, and a draft you can
only download is a draft you edit elsewhere and lose track of.

**Cost.** A second place edits can come from beside Docs; the version
list is the record of which.
