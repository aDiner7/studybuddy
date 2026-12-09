---
title: A draft is read and edited in Coast without Google
date: 2026-09-23
status: accepted
owner: Ari
---

Alejandro, a trial teammate, 2026-09-23: Muse had written his drafts, and
the Assignments row said "Draft ready" with nothing to open. The row carries
three links (Ari, 2026-09-13): the Doc, the Canvas page and the agent. With no
Google connected there is no Doc, so the draft had no way in. The editor and
the downloads still existed, but the only row that linked them, `_item_row`,
had stopped being called. Notes read in place on the Notes tab, but could not
be edited without a Doc.

**Decision.** A student without Google reads and edits every draft in Coast.

- `GET /work/<id>` is a read page. It shows the newest version of the item,
  rendered with the same `documents.to_html` the editor's preview and the Docs
  use. At the top is the agent's `notes_to_student`, where the course's AI
  policy is repeated (locked decision 4: the rule is visible when the work is
  read). Below that are an **Edit** button to the existing editor and the
  downloads. A LaTeX or source draft shows as its text, with the PDF link.
- The Assignments row's first link is **Read** when a draft has no Doc. It is
  still three links; the Doc keeps first place when the mirror made one.
- A chapter row on the Notes tab gets **Edit** in the Doc's place when there
  is no Doc.
- The editor links back to Read. Saving is unchanged: a new version, the
  downloads rebuild, and the Docs mirror follows for a connected student.

**Not done.** Editing stays a plain text box with a preview that updates on
Save, not a Docs-style rich editor and not a live preview. Rich text would
need an editor library under the page's CSP and can mangle LaTeX and
diagrams; it comes back as its own decision if plain text proves too
technical. Diagrams on the read page show as their source, as in the
editor's preview.

**Cost.** One route and two link changes; a student sees Markdown markup
when editing.
