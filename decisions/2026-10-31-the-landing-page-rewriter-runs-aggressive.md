---
title: The landing page's rewriter runs the aggressive mode
date: 2026-10-31
status: accepted
owner: Ari
---

## Decision

The box at `/` runs the paraphraser's `aggressive` mode, not `light`. This supersedes one point of
[the landing page has a rewriter](2026-10-27-the-landing-page-has-a-rewriter.md): "the box runs the
pipeline's `light` mode". Its limits, its fact check and the box's warning to read the result stand.

## Why

Ari, 2026-10-31, after seeing the live box barely change a paragraph: "put the full one (the most
aggressive one) onto the live site".

`light` keeps the candidate closest to the student's words. `aggressive` keeps the one furthest from
them and then swaps adjectives for synonyms, up to half of those eligible.

## Cost

Tried on one essay paragraph, `aggressive` changed more of the meaning than `light` did, and the fact
check caught none of it: "warm" became "hot", "my dorm" became "my room", "turns off Amsterdam"
became "stops in Amsterdam", "see it" became "see him". A paragraph cut off mid-sentence ("I was
wearing my") came back finished with a word the writer never wrote ("pants"). `light` also invented
one ("coat").

The synonym layer is back on, which 2026-10-27 turned off after it picked a wrong sense ("high
taxes" became "high-pitched taxes").

A trial middle setting (the middle candidate, no pronoun change, phrasal verbs and unfinished
sentences kept as written) gave a cleaner result on two paragraphs. It was not built.
