---
title: A flashcard is one soft sheet, and the student can say a card cannot be answered
date: 2026-09-30
status: accepted
owner: Ari
---

## Decision

`/review` shows one card as one soft sheet, and carries a "Can't answer
this" button. Adds to "A flashcard stands alone" of the same day; replaces
the bare page that decision left in place.

- **The sheet.** Where the card is from (class and lecture), the question in
  the serif, a long or many-part question as text, its choices as lettered
  rows. Show answer puts the answer under the question, below a rule, and
  the question stays in sight (Ari chose this over a card that flips, from a
  mockup of both). Above the sheet, the place ("3 of 12") and a progress
  line; a sitting ends on "Done for today".
- **The grades say when.** Again, Hard, Good and Easy each name when the
  card comes back, from the same SM-2 arithmetic that schedules it. They
  wait under the sheet until the answer is shown.
- **Keys.** Space shows the answer and 1 to 4 grade it. The page works
  without script: Show answer is a `<details>` and the grades are a form.
- **No inline style.** The card's line breaks are a rule in the stylesheet.
  They were an inline style, the Content-Security-Policy blocks inline
  styles, and so the choices added that afternoon ran together on one line.
- **Can't answer this.** The button retires the card and marks it
  `unanswerable` (migration 0061). The nightly build, which un-retires a
  card whose question is still in the quiz, leaves such a card retired
  while the question reads the same; a rewritten question is a new card.
  The question stays in the Quizzes tab beside its note. It is not counted
  as reviewed.

## Why

Ari, 2026-09-30: "the flashcards still don't work properly and need a new
front end for how they are displayed". Two faults were his: cards that
cannot be answered without the note, and a page that was a bold line, a
disclosure triangle and four plain buttons. A third was found on the way:
the line breaks lost to the policy. The phrase test of "A flashcard stands
alone" is a regex and will always miss some questions; the student is the
one who knows, at the moment the card costs them time.

## What it costs

One column on `cards`. The place in a sitting is carried in the address
(`done=`), so it costs no query and is wrong if the address is edited by
hand, which harms nothing. A card retired by a slip of the thumb is gone
until its question is rewritten; there is no undo. Nothing yet tells the
agent which questions were marked, so the quiz itself is not rewritten.
No fade on Show answer: it is pressed for every card (Motion rule).
A paper question whose last lines are lettered `A) ...` shows them as
choices, whether or not they are.

## Amended the same evening

Ari, on the live page: it was dark on an account set to light, the answer
could not be hidden once shown, and it was slow from card to card.

- The page wears the student's saved theme and text size, as the dashboard
  does; it took the machine's.
- Show answer becomes Hide answer, and Space does both. Hidden, the grades
  go with it.
- The no-calendar-block note is worked out on a sitting's first card only.
  It assembles the whole day, which is most of what the page costs, and it
  says the same thing on every card after. A card is still a round trip to
  the server (a post and a page); moving between cards without one is not
  built.

## Amended again: a deck stays on the tab

Ari, 2026-09-30: "cards shouldn't disappear when done", and why is there an
Anki export once the cards are done.

- The Flashcards tab lists every lecture that has a card, the ones with
  cards due first: "12 cards · 3 due" with Review now, and "All 12" beside
  it; a deck with nothing due reads "none due today" with Go through. It
  listed only the lectures with cards due, so a deck left the tab the
  moment it was finished.
- Going through a deck again (`/review?item=...&again=1`) shows its every
  card in the order it was made, due or not. The grades are there and a
  grade reschedules the card from today: Ari chose that over a practice
  mode that leaves the schedule alone. The cost is his to carry: cramming a
  deck the night before an exam moves its cards out by their new intervals.
- The finished page and the nothing-due page carry no Anki export. It was
  carried over from the bare page; it stays under the decks on the tab.

## Amended a third time: going through a deck does not grade

Ari, minutes later: "we don't need to regrade after the initial grade".
This replaces the second point of the amendment above. A deck gone through
again shows Show answer between Previous and Next, with no grade buttons,
and the schedule is left alone. A card is graded when it is due, through
Review now, and at no other time. "Can't answer this" stays on the card.
