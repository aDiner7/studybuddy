---
title: Back returns to where the cards were opened, and the grades are plain
date: 2026-09-30
status: accepted
owner: Ari
---

# Back returns to where the cards were opened, and the grades are plain

Amends [A flashcard is one soft sheet](2026-09-30-a-flashcard-is-one-soft-sheet.md) ("The grades say when") and [Easy does not come back](2026-09-30-easy-does-not-come-back.md).

**Context.** Back on a flashcard always went to the Flashcards tab of the first class, whatever had opened the cards. A student who started from Today, or from another class's deck, landed somewhere else. The four grades each said when the card would return ("tomorrow", "4 days", "not again"), which Ari found unnecessary.

**Decision.** Ari, 2026-09-30:

- **Back returns to where the cards were opened.** From Today's Start it is Today. From a class's deck it is that class's Flashcards tab. The origin rides in the address (`back=now`, or the class's code) and is carried from card to card, through a grade and through "Can't answer this", to the Done page. With no origin named, Back goes to the Flashcards tab as before.
- **The address can name a class.** `/?tab=cards&cl=<code>` opens the page on that class. An unknown code opens the first class.
- **Only the dashboard's own addresses.** The origin is "now" or a short code of letters, digits and hyphens. Anything else is dropped.
- **The grades are their names alone**: Bad, Easy, Good, Hard. What each does to the schedule is unchanged.
