---
title: "REVISION: notes live in Google Docs; the dashboard summarises and links"
date: 2026-08-28
status: accepted
owner: Ari
---


**Revises the "embed notes in the dashboard" decision from earlier today.** Ari
asked for notes as Google Docs, with the dashboard showing what the week was
about and linking out to the notes and that week's quiz.

**That is the better shape for a phone.** A summary answers "what was this week
about" in five seconds; the full text is a tap away when actually studying. It
also keeps the page small — 15.1 KB with the summary against 17.8 KB with one
week's full text embedded, and the embedded version grows every week while the
summary version barely moves.

**Where each thing lives now:**

| | |
|---|---|
| Source of truth | `data/notes/<COURSE>/<week>-<slug>.md` — frontmatter index entry |
| Readable content | Google Docs in a Drive folder, "Canvas Agent — Course Notes" |
| Dashboard | course · title · week, a summary, and `Notes →` / `Quiz →` buttons |

The markdown file is now an **index entry**, not the content: `summary`,
`notes_url`, `quiz_url` in frontmatter. A note with no document yet still renders
its summary and says "no document yet" rather than showing a dead link.

**A parser trap worth naming:** frontmatter is `key: value` split on the first
colon, and a URL contains `https:`. `partition(":")` keeps the remainder intact,
so the scheme survives — pinned by a test, because a truncated link would be a
silent, plausible-looking failure.

**Proven end to end on real content.** COM-1320's actual `02.1-Intro-to-Git`
deck → extracted text → notes and a six-question quiz written in-session → two
Google Docs created in Drive → summary and links on the dashboard → published.

**One thing caught by verifying rather than assuming:** the first Doc was created
with a stray `</textContent></invoke>` at the end, from a malformed tool call.
The API reported success and `fileSize: "1"`, which told me nothing — reading the
document back is what found it. Trashed and recreated cleanly.

**Quiz format changed with the medium:** in a Doc, questions come first and all
answers sit at the bottom under a heading, rather than the per-question reveal
that suited HTML.
