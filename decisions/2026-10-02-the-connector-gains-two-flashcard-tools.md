---
title: "The connector gains get_cards and grade_card: a flashcard can be reviewed from the student's own Claude"
date: 2026-10-02
status: accepted
owner: Ari
---

# The connector gains get_cards and grade_card

Ari, 2026-10-02: "start slice 2". Adds to
[The connector gains get_today, and notes for what a student hands their own Claude](2026-10-02-the-connector-gains-two-tools-for-a-page-in-the-students-claude.md);
the same experiment, and the page stays in `experiments/claude-shell/`.

**Decision.**

- **`get_cards`, read-only.** The cards due today as `/review` shows one:
  the question and its choices apart (`srs.split_front`), the answer, the
  class and the lecture, and the count due. The answer is in the answer to
  the call; the page holds it back, as the hosted card does behind Show
  answer.
- **`grade_card`.** One card graded by `srs.grade`, the rule `/review`
  uses: Bad tomorrow, Hard and Good by interval, Easy never due again. The
  argument is `card_id`, not `id`, because the call log keeps an `id` as a
  work item's. A card that is not the student's, or is retired, is "no such
  card": the row-level scope decides, as it does on the page.
- **A grade is the student's.** The description tells an agent never to
  grade a card for them. Nothing enforces that beyond the client asking
  before a call that is not read-only.

**Not in this change.** "Can't answer this" (`srs.cant_answer`), the
whole-deck go-through, and Anki export stay on `/review` alone.

**Cost.** `get_cards` 11 queries, `grade_card` 12, pinned in
`tests/server/test_perf.py`.
