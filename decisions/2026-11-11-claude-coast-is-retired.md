---
title: Claude's Coast is retired, and Muse alone runs Coast
date: 2026-11-11
status: accepted
owner: Ari
---

# Claude's Coast is retired, and Muse alone runs Coast

`2026-11-09-claude-coast-runs-until-ari-retires-it` held `2026-11-09-muse-alone-runs-coast-and-there-is-no-dashboard`
until Ari's word that Claude's Coast is retired, recorded as a new decision. Ari gave it on 2026-11-10, "the old
claude artifact which has been retired", and confirmed the move on 2026-11-11, "we are now in muse not claude".

## Decision

1. **`2026-11-09-muse-alone-runs-coast-and-there-is-no-dashboard` is in effect from today.** Muse is the only agent
   that runs Coast, the student meets Coast in a chat with Muse, and their work lives in their own Google Drive.
2. **The hold is lifted.** This supersedes items 1 and 2 of `2026-11-09-claude-coast-runs-until-ari-retires-it`.
   Item 1 of `2026-11-08-coast-is-built-for-muse-first` (Claude and ChatGPT stay supported) no longer holds.
3. **Nothing is built, filmed or demoed for the page in Claude or the site dashboard.** A change is judged by what Muse
   can do in chat.
4. **PR 501** (`CLAUDE.md` and `verify-coast` prove changes through Muse's connector and Drive) is no longer held by
   the hold. It lands by the usual rule: the tests it touches and a Codex "safe to ship".

## Not decided here

Still open from 2026-11-09: removing the dashboard and Claude/ChatGPT code (nothing is deleted or switched off by this
decision; `src/coast/` and the connector stay because Muse uses them), what happens to students connected through
Claude or ChatGPT today, how work reaches Drive on the Muse path, and how a student saves their LinkedIn profile link without the Connections tab.

## What it costs

Until PR 501 lands, `CLAUDE.md` still names the dashboard in "Current phase" and `verify-coast` still proves changes on
the page in Claude; both are out of date against this decision.
