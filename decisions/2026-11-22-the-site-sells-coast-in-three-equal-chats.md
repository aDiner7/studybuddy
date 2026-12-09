---
title: The public site sells Coast in three equal chats, with no dashboard, and says it is free
date: 2026-11-22
status: accepted
owner: Ari
---

Supersedes, for the public pages, the line of [The landing page is the Muse-first redesign](2026-11-08-the-landing-page-is-the-muse-first-redesign.md)
that the page "sells Coast as running on Muse", the Muse-only chats of
[The landing page shows Coast through Muse chats](2026-11-08-the-landing-page-shows-muse-chats-with-a-black-and-white-hero.md),
and the words of item 7 of [Coast is free: 7 days, then three friends keep it free](2026-11-16-coast-is-free-and-three-friends-keep-it-free.md)
on the pages named below. The layout, the black-and-white hero, the stories and "Example" labels of 2026-11-08 stand.

**Context.** Ari, 2026-11-22: Coast is the pipeline that pulls a student's Canvas data in and turns it into
actionable insights, and an MCP connector that brings it into the student's own AI chat. Students use Coast by
chatting in Muse, ChatGPT or Claude, and the three are equal. There is no dashboard. On the price: "we removed the
referral block for now, just make it free". He picked headline C of the draft.

## Decision

1. **The headline** is "The AI that knows your Canvas and applies to 100s of internships in one prompt.", with a
   line under it: "Every night Coast pulls in your Canvas classes, deadlines and readings, and your AI turns them
   into what to do next. Ask about it in Muse, ChatGPT or Claude." (The draft Ari approved said "lectures and
   school email"; the Codex review corrected it, since Coast never reads mail itself.)
2. **The three chats are equal everywhere a chat is named.** Muse, ChatGPT and Claude are listed together; the
   sample chats are labelled with each in turn (the hero phone rotates its label per exchange); a line that named
   Muse as the doer now says "your AI" or "your chat". A new section, "Use the chat you already have.", names the
   three and the three setup steps (connect Canvas, add Coast to your chat, ask).
3. **No dashboard and no Coast screen.** The three story cards that showed a Coast screen (the flashcard review,
   the posting count, the watched companies) are labelled as what the student sees in the chat. "Message you
   first" became "Ready when you open the chat", since only Muse is known to message first.
4. **Who reads what is said exactly.** Coast itself reads Canvas (every night) and the job boards. The student's
   AI reads Drive, school mail and lecture transcripts, judges postings, and does its work on its nightly run or
   when asked; no page promises that work happens just because Coast is connected. The hero's Coast mark sits only
   on what Coast did. `/connector` lists "Coast reads" apart from "Your AI reads".
   `test_coast_is_credited_only_with_what_it_reads` guards it on every public page and the hero script.
   The phone films of the two story bands (`band-school.mp4`, `band-internships.mp4`, 2026-11-12) were recorded
   from the Muse-only copy, so a phone now shows the same timelines as a computer; the films' files stay in
   `static/` unused until they are re-recorded or deleted.
5. **The price is "Free".** No 7 days and no friends condition is stated on these pages. Muse is free to sign up
   for; adding a connector in ChatGPT or Claude depends on the student's plan, and the FAQ says so.
6. **`/connector` is public again**: no `noindex`, and listed in the sitemap and `/llms.txt`.
7. **Pages changed**: `/` (`site.html`, `landing.css`, `landing.js`), `/index.md` (`site.md`), `/how-it-works`,
   `/connector`, `/docs`, `/canvas-ai-for-students` and its Markdown twin, `/llms.txt` and the app's schema.org
   offer.

## Not changed here

- The referral welcome page (`welcome.html`), the terms, setup, the account page and the agent's paywall line
  still state the 7-day and three-friends rule. They belong to the sessions that own them. Ari, 2026-11-22: "yes the
  cutoff is off", so no student loses access after 7 days and the site's "Free" is true; those pages' words are owed
  by their owners.
- `/docs` lists `show_dashboard` while the tool exists; its row goes when the connector drops the tool
  (`TOOL_DOCS` must lose the line in the same change, or `test_docs` fails).
