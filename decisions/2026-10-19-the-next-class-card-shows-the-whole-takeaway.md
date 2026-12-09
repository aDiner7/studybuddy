---
title: The next class card shows the whole takeaway
date: 2026-10-19
status: accepted
owner: Ari
---

Today's next class card quoted what the last class covered in two lines: the
excerpt was cut at 360 characters with an ellipsis and the stylesheet clamped
`.tlast` to two lines. Ari, 2026-10-19: a two- or three-sentence takeaway was
cut off mid-sentence, so the card could not be read from Today.

The card now carries the note's whole `## Takeaway` section, every paragraph
up to the next heading, uncut, a paragraph to a line, and `.tlast` has no
clamp. A note without a Takeaway shows its first paragraph, also uncut; an
imported note still shows the local build's summary. The quiz-answer guard
(Codex passes P, Q) is unchanged: an excerpt carrying a stored quiz answer is
still not shown. This replaces "two lines to walk in with" from the
2026-09-30 Today-leads-with-what-to-do decision; the rest of it stands.
