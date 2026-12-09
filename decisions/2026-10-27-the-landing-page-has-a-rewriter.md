---
title: The landing page has a rewriter, run by the neural paraphraser on a machine of its own
date: 2026-10-27
status: accepted
owner: Ari
---

## Decision

The marketing page at `/` carries a box where any visitor, signed in or not, pastes up to 600
characters and gets them back rewritten by coast.paraphraser's neural engine (T5
`prithivida/parrot_paraphraser_on_T5`, beam search plus the perturbation layer), with the fact
check of 2026-10-23: a sentence whose rewrite would change a number, date, name, negation, quote,
citation or code is kept as written.

- **Its own machine.** torch and the model (about 850 MB of weights) do not fit in the web
  machine's 512 MB. A third Fly process, `paraphraser` (`python -m coast_server.paraphrase_worker`),
  runs on a shared-cpu-2x machine with 2 GB. The image carries torch (CPU wheels only, its own
  hashed lock `requirements-paraphraser.lock`) and the model's files at a pinned revision, each
  checked against its hash.
- **Asynchronous.** The neural engine takes seconds a sentence, longer than the proxy waits. The
  web process only queues the paragraph (`POST /paraphrase`, table `paraphrase_jobs`, migration
  0154) and reads it back (`GET /paraphrase/{id}`); the box asks every two seconds. The web process
  never imports coast.paraphraser.
- **Limits.** 600 characters; 6 rewrites a visitor address an hour (Fly-Client-IP, an IPv6
  visitor's /64); 20 jobs waiting or running at once, past which the box says it is busy; the
  page's own Origin required.
- **Kept briefly.** No address or other mark of who asked is stored. A job is deleted an hour
  after it was asked; one left running five minutes by a machine that died is failed.

## What the check does not catch

The fact check protects what a pattern can name: numbers with their signs and units, dates,
weekdays and clock times, names, quotes, citations, code and negation words. It cannot tell
whether a rewrite kept the sentence's meaning. Four Codex passes on PR 379 closed every gap of
the first kind and then listed the second: increased for decreased, all for some, must for may,
roles reversed by a voice change, one currency for another, before for after. No list of words
closes that; any rewriter does it at times.

So, decided by Ari on 2026-10-27 after pass 4 (shipped without Codex's "safe to ship", which a
rewriter will not get):

- The box runs the pipeline's `light` mode: the neural rewrite alone. The synonym layer is what
  picked a wrong sense in practice ("high taxes" became "high-pitched taxes").
- The box says what it checks and that a rewrite can still change a sentence's meaning, so the
  visitor reads it before using it. It does not promise that the facts are kept.

## Why

Ari, 2026-10-27: put the paraphraser on the server and on the landing page, try it on
localhost first. Asked to choose, Ari picked a public box (capped), the fact-safe version, and
the neural engine over the fast one, accepting its own machine.

## Cost

- A second always-on machine: shared-cpu-2x with 2 GB, roughly $10–20 a month on Fly.
- An image larger by well over 1 GB (torch and the model), so every deploy builds and pushes
  more, for the web and worker machines too, which never load it.
- A rewrite takes about 3–4 s a sentence on a laptop CPU and more on shared Fly CPUs; a full
  600 characters may take a minute, and visitors wait in line behind each other.
- A public tool anyone can use costs CPU for people who never become members; the limits above
  bound it, they do not remove it.
