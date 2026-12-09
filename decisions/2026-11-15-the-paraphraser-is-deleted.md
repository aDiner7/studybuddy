---
title: The paraphraser is deleted
date: 2026-11-15
status: accepted
owner: Ari
---

# The paraphraser is deleted

## Context

Ari shelved the paraphraser on 2026-11-14 ("lets shelve the paraphraser for now"). That change
(`chore/shelve-paraphraser`, 444b70a) kept every file and never reached master, so on 2026-11-15
master still declared the `paraphraser` process, the image still installed torch and fetched the
T5 model, and Fly still held two 2 GB paraphraser machines. An audit of dead weight the same day
found that nothing in production called the library either: `submit_draft` stopped paraphrasing
on 2026-10-22 and `tools._paraphrase_submitted_doc` had no caller.

## Decision

Ari, 2026-11-15, asked to delete it all. This supersedes
[2026-10-27 the landing page has a rewriter](2026-10-27-the-landing-page-has-a-rewriter.md),
[2026-10-31 the landing page rewriter runs aggressive](2026-10-31-the-landing-page-rewriter-runs-aggressive.md)
and the unmerged 2026-11-14 shelve, whose branch is not to be merged.

Gone:

- `coast.paraphraser` (both engines), `coast_server.paraphrase`, `coast_server.paraphrase_worker`,
  `POST /paraphrase` and `GET /paraphrase/{id}`, `paraphrase.css` and `paraphrase.js`.
- The `paraphraser` process and its shared-cpu-2x / 2 GB VM in `fly.toml`.
- The image's torch layer, T5 model, spaCy model and WordNet corpus; `requirements-paraphraser.*`;
  spaCy and what only it pulled in, from the server lock (no other pin moved).
- The rewriter's line on the admin Health page and the `rewriter` key in `/admin/health.json`.
  `HEALTH_JSON_QUERIES` falls from 2 to 1.
- `tools._paraphrase_submitted_doc`, the paraphrase step of `scripts/upload_drafts.py`, the WordNet
  fetch in the two server-test workflows, and the paraphraser's tests.

Stays: the `paraphrase_jobs` and `paraphraser_beat` tables (Ari: nothing dropped), and
`coast.rewrite` with its `nltk` pin, which is a separate hand-run tool.

## What it costs

Bringing the rewriter back is a revert of this commit plus a deploy, not a switch. The deploy that
ships this must check `fly status` afterwards: a paraphraser machine left behind is removed with
`fly scale count paraphraser=0 -a coast-school`.

The worker was also what emptied `paraphrase_jobs` (rows older than an hour). With it gone, rows left at the
deploy would have stayed for ever: they are signed-out visitors' pasted paragraphs (Codex, 2026-11-15). Migration
0174 takes INSERT on the table from the app's role and then empties it (Ari's yes, 2026-11-15), so an old web
machine still serving `/paraphrase` while the deploy rolls can queue nothing more: its request fails instead.
