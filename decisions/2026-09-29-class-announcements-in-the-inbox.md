---
title: Class announcements in the Inbox
date: 2026-09-29
status: accepted
owner: Ari
---

# Class announcements in the Inbox

Extends [The Inbox](2026-09-29-the-inbox.md), which left Canvas announcements for the next slice.

**Context.** Professors post announcements in Canvas that students miss. Coast already holds each student's Canvas token and refreshes their Canvas nightly. `CanvasClient.announcements()` existed and nothing called it.

**Decision.** Ari approved the plan on 2026-09-29 with both recommendations.

- **Fetch.** The nightly refresh (and the refresh-now job) asks Canvas for the last fourteen days of announcements, one course per call, because Canvas fails a many-course call as a whole when one course is unreadable. They are stored as `canvas_snapshots` rows with endpoint `announcements`, so no migration is needed. Like the other endpoints, a refusal keeps last night's rows and a returned list is authoritative.
- **Show.** A section called From your classes sits between From Coast and School mail, newest first. Each row has the class with its colour, the date, the title, a plain-text excerpt of at most 220 characters, the poster, and Open in Canvas when the link is http(s). The professor's HTML is never rendered.
- **Count.** Only an announcement from the last three days that Canvas marks `read_state: unread` counts. Reading it in Canvas clears it from the next refresh on. There is no Done button and no table.
- **Read-only.** Coast never writes to Canvas.

**Open.** `read_state` is documented by Canvas but has not yet been seen in YU's live payloads. If it is absent there, announcements simply never count.
