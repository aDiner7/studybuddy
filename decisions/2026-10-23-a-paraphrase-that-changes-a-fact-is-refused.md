---
title: A paraphrase that changes a fact is refused, and the draft is not overwritten
date: 2026-10-23
status: accepted
owner: Ari
---

COAST-208. The paraphraser stays, and `upload_drafts` still paraphrases unless
`--no-paraphrase` is passed. `_paraphrase_submitted_doc` is unchanged; whether
it comes out is still open.

A rewritten sentence is kept only when its numbers, dates, names, negation
words, quotes, citations and code are the original's, in the same order.
The length gates stay 0.5–1.8 in the pipeline and 0.5–1.6 in the fast engine.
Clause reordering and active-to-passive are not applied: swapping the sides
of "X, and Y" reverses the order of events, and a voice flip can swap who did
what without those facts changing.

`upload_drafts` no longer rewrites the draft file. It writes `<name>.paraphrased`
and `<name>.diff` beside it. Neither name ends in `.md`, so the next sweep does
not upload them as drafts. Paragraph breaks in the paraphrase are the breaks
in the draft. The Doc still receives the paraphrase.
