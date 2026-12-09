---
title: Muse's setup runs three items first, then offers the night
date: 2026-11-16
status: accepted
owner: Ari
---

# Muse's setup runs three items first, then offers the night

## Context

Setup in Muse (decision 2026-11-09) asked when the student studies, asked which classes to leave out, offered
the overnight runs (moved before the first run on 2026-11-10, after a friend set up was never offered them),
and only then ran. The first run took the whole queue: syllabus readings first, then this week's work. On
Claude and ChatGPT, a first run wrote about an item a minute, 34 to 70 minutes in all (prod, October). The
student met questions, an offer and a long wait before any finished work.

Ari, 2026-11-16: drop the study-time question; run first and offer after, so the student sees the "aha"
sooner; start the run as soon as Muse connects; and have Coast hand the first run a small batch.

## Decision

- **No study-time question.** `coast_write` "setup" takes no answer and keeps the evening (03:00 night), as
  the site's questions page defaulted. Settings still changes it.
- **The run starts at once.** Muse's setup script tells it to start the first run, ask in passing which
  classes to leave out (Muse handles the answer mid-run), and only after `report_run` save setup, call
  whoami and offer the overnight runs. This supersedes the 2026-11-10 order. Setup is saved after the run so
  a chat cut off before the offer is handed the script again, and before whoami so the offer carries the
  saved hour.
- **The first run is three items.** Until a run reports after a school item was written, Muse's queue is:
  the soonest homework due this week, the newest chapter taught this week, then the next of either by how
  close it is to now; with neither this week, the newest chapters, then the rest as queued. Never a
  syllabus. Less whatever is already written. An empty run (Canvas not read yet) does not end it; the
  script tells Muse to wait and retry an empty list. The usual order returns after that report. Claude,
  ChatGPT and existing students (who have reported since their first write) are unchanged.
- **No work-waiting hold during setup.** `work_waiting` asks Muse to do nothing until the student says yes,
  which contradicts the script, so it is not handed while setup is open.
- **Muse's consent page pre-picks Read and write.** Told by the redirect going to Muse's own host, never by
  a client's name. Every other agent keeps Read only pre-picked. This narrows the deny-by-default choice of
  the 2026-11-04 harness spec for Muse alone.

## Costs

- The overnight offer now follows the run; a first run cut off before `report_run` makes no offer in that
  chat. The setup script, handed again, and `work_waiting` afterwards are the catch.
- A class the student hides mid-run may already have had one of the three written.
- A first run cut off after all three were written offers its next run nothing until that run reports.
- `get_item` does not enforce the three: an agent may still take a fourth by id, which is only more work.
