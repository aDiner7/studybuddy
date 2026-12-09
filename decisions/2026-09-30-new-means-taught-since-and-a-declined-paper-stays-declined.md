---
title: New means taught since, and a declined paper stays declined
date: 2026-09-30
status: accepted
owner: Ari
---

## Decision

Amends `2026-09-29-later-mock-papers-weight-the-new-material.md`, from the
review of 2026-09-30.

- **A note is new by when its material was taught, not when the note was
  written.** Its date is the latest `posted_on` among the files its notes
  item was staged from; with none recorded, the day its first version was
  written. The latest version's date moved with every rewrite
  (`restage_notes.py`) and with a backlog caught up late, and flagged old
  lectures new.
- **Round one marks nothing new.** A round-one paper staged again after a
  sibling was written carried `new_since` and a rule to skip "the rest",
  which only the sibling had tested. Round one now always carries neither,
  as the extended decision already said.
- **A changed source set retires only papers nobody has touched**: queued
  ones, and claims that have lapsed. A paper the agent declined (`needs_you`)
  stays parked, keeping the connector's promise that Coast never offers it
  again; one the agent is writing stays under it. A level held from an older
  source set, whether written, declined or being written, is not staged again.

## Cost

A declined paper is not retried when better sources arrive; the student sees
it waiting on them, as for any declined item.
