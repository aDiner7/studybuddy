---
title: Muse alone runs Coast, and there is no dashboard
date: 2026-11-09
status: accepted
owner: Ari
---

# Muse alone runs Coast, and there is no dashboard

## Context

`2026-11-08-coast-is-built-for-muse-first` made Muse Coast's first agent and kept Claude and ChatGPT supported. Muse
cannot hold a live dashboard. Ari, 2026-11-09: "we are retiring the dashbaord and cluade for now ... muse is now
going to exclsuievly run coast and cant produce live dahbaord so we not gonna have a dashbaord, users will interact
woith muse over the chat and thier work is accesible in thier google drive".

## Decision

1. **Muse is the only agent that runs Coast**, for school and Careers. Claude and ChatGPT are retired for now. This
   supersedes item 1 of `2026-11-08-coast-is-built-for-muse-first` ("Claude and ChatGPT stay supported and are not
   removed").
2. **There is no dashboard.** The student meets Coast only in a chat with Muse. The page in Claude
   (`2026-10-02` dashboard in Claude, `2026-11-04-today-in-claude-sits-on-glass-over-the-coast`) and the site
   dashboard are retired as student surfaces, and with them the Connections tab
   (`2026-11-03-the-students-accounts-have-their-own-connections-tab`).
3. **The student's work lives in their own Google Drive**: notes, quizzes, drafts and plans are reached there, not on a
   Coast page.
4. **New work is judged by what Muse can do in chat.** A feature that only shows on a page is not built. What a page
   used to tell the student (which accounts to connect, what was done last night, what is due) is said by Muse in
   chat, from what Coast hands it in whoami and the reads.

## Not decided here

- Removing the dashboard and Claude/ChatGPT code. Nothing is deleted by this decision; the code stays until a cleanup
  is planned, and `src/coast/` and the connector stay because Muse uses them.
- What happens to students connected through Claude or ChatGPT today.
- How the work reaches Drive on the Muse path. Coast runs no Google sign-in (2026-10-01); whether Muse files to the
  student's Drive itself has not been checked.
- How a student saves their LinkedIn profile link without the Connections tab.
- The rules that still name the dashboard: `CLAUDE.md`'s "Current phase" lists the dashboard, and `verify-coast`
  proves changes on the page in Claude.

## What it costs

Every page feature built so far (Today, Assignments, Inbox, Upload, Connections, the glass pill) stops reaching
students. A student has no place to look at the week except Muse's answer and their Drive, so what Muse says has to
be complete on its own.
