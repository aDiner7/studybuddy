---
title: One Classes icon on the phone
date: 2026-09-29
status: accepted
owner: Ari
---

## Decision

The phone's bottom bar is five fixed icons again: Today, Assignments,
Inbox, Classes, Status (Status is shelved for now, so four). The per-class icons leave it, and so does the
sideways scroll.

- **Classes opens a list of the classes**, each a row with its dot and full
  name and a chevron, the way Settings lists its categories on a phone.
- **A class opens its six tabs on Assignments**, with "‹ Classes" above its
  name to go back to the list.
- **Phone only.** From 900px the rail and the sidebar still list each
  class, as `classes-hold-everything` has them. The list also shows at any
  width if it was open when a phone turned sideways.

Supersedes the phone clause of
`decisions/2026-09-29-classes-hold-everything.md` ("the phone bar is one
icon per class"); the rest of that decision stands.

## Why

One icon per class made the bar scroll sideways past five and put a row
of short codes where a thumb expects the app's sections (Ari, 2026-09-29).

## How

A `cl-pick` radio joins the class radios. The Classes icon checks it with
`pg-classes` through `data-rail`, like every other nav class; the class
page hides its head, tabs and lists while it is checked and shows the list.
No new query.

A reload on the list lands on Assignments, as a reload on any class does:
the address names the tab, not the class.
