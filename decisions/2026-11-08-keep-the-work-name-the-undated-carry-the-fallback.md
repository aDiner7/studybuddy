---
title: Keep the work, name the undated, carry the fallback
date: 2026-11-08
status: accepted
owner: Ari
---

Source: the manual Coast test Ari directed on 2026-11-08
(`~/workspace/coast-manual-test/GOOD-BAD-UGLY.md`, spec items 4, 5 and 6).

**Diagnosis.**

- *Lost work.* A submit's payload existed only in the request that
  carried it. `_submit`'s store is one transaction, so a write that
  failed on Coast's side rolled back cleanly — and took the agent's
  exact words with it, with no record anywhere that an attempt had
  happened. On 2026-11-04 submit_notes met HTTP 502 twice (the class
  of failure this codebase already knows: a submit outliving the
  proxy), the POL-1301 Nov 3 notes item afterwards left `list_work`,
  and the prepared text was kept nowhere — nothing could be retried
  until Coast re-staged the item.
- *Hidden work.* Undated assignments are dropped at every layer:
  staging skips them (`if not a.get("due_at")`), deadline events are
  built from due dates, and the owed list reads the calendar plus
  drafted items. ECO's Homework 8–11 exist in Canvas with no due
  date and appeared on no surface at all.
- *Stripped conditions.* The deadline record is built from the
  brief's header (`due_at`) alone. The FYWR Exploratory Essay's body
  adds "OR no later than Wed, Nov. 11, 6:45 PM, based on group's
  availability"; every surface stated Nov 10 absolutely.

**Decision.**

- A submit attempt is kept on its item before the store is tried:
  `work_items.kept_submit` ({kind, content, meta}, exactly what
  `_submit` was handed), written in its own committed transaction
  (migration 0164), so it survives the store's rollback, a dead
  process and a lost answer. A store that then fails records
  `submit_error` (the error's type name only — an error's text can
  carry the student's words) and `submit_failed_at`; `submit_attempts`
  counts attempts. The item's status is never touched by a failure,
  so it stays in the queue, visibly attempted; `list_work` says the
  attempt is kept and whether the store failed, and `get_item` hands
  the kept payload back for a byte-identical resubmit. A landed
  submit clears the keeping and the failure in the same statement
  that marks the item done; the submissions row is then the durable
  copy. A `ToolError` refusal is Coast's answer, not a failed store:
  it stamps no error. `submit_handed_notes` keeps its
  make-and-take-back contract for an item it created in the same
  call — retention covers submits against queued items.
  The keeping puts `_submit` in two scopes; the store's
  duplicate-check and next-version reads merge into one statement to
  pay for the extra scope, so the submit routes' pinned statement
  counts in test_perf do not move.
- Undated, unsubmitted, published assignments in a student's current
  classes surface in `get_today` under their own `undated` list —
  exists, no date; the words for a student are "check the syllabus".
  No date is invented and they enter no dated view; staging still
  does not stage them for drafting (that is a separate decision).
- A brief's alternative deadline travels: `coast.deadlines.
  due_fallback` reads the brief body for an explicit alternative-date
  stem ("no later than", "or by" and kin) with a month-name date, and
  the result — the brief's clause always, a parsed date only when it
  falls strictly after the primary — is stored on the staged brief
  as `due_fallback`, read by `list_work` from the brief, and computed
  from the assignment snapshot for `get_today`'s owed entries.
  Extraction is deliberately narrow: no general date NLP, English
  month names only, a year or time the brief omits is the primary
  due's, and anything ambiguous is carried as the excerpt with no
  parsed date asserted.
