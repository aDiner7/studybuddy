---
title: The agent says which Google apps it has, and Today names what is missing
date: 2026-10-10
status: accepted
owner: Ari
---

# The agent says which Google apps it has, and Today names what is missing

Ari set a friend up in ChatGPT on 2026-10-10 and none of Gmail, Google Calendar or Google Drive was
connected; nothing said so. Ari confirmed all three show up beside Coast in one ChatGPT chat.

- Coast still never connects anything for the student, and cannot see the chat app's connections.
- Meet Finn, on the agent path, asks for all three: in ChatGPT "open Plugins and connect each", in
  Claude a link to claude.ai/customize/connectors. whoami's ChatGPT setup step names Drive too.
- Every run, before the mail step, the agent answers coast_write what "apps" {gmail, calendar, drive};
  Coast keeps it (preferences.chat_apps, migration 0102).
- Today in the chat app names what is missing: every app until the agent first says, then only what
  it lacks, and nothing once it has all three.
- A report counts only for the app that made it (preferences.chat_apps_app): after a switch, the new
  app is asked for all three until it says (Codex pass 1).
- The line is the last run's limit, "Finn's last run could not use ...", not a disconnection: a
  scheduled run can see fewer apps than the chat. A scheduled run tells the student nothing.

Not verified: the Plugins path for Google's apps in ChatGPT was not walked; it follows the menu seen
on 2026-10-09.
