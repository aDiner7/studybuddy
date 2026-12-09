---
title: The dashboard is flush on one grid
date: 2026-10-03
status: accepted
owner: Ari
---

# The dashboard is flush on one grid

Amends the column split of [Today in two columns](2026-09-29-today-in-two-columns.md) and the card row of [Finn has a card on Today](2026-10-03-finn-has-a-card-on-today-and-what-it-did-is-a-sheet.md).

**Context.** Ari, 2026-10-03: look at the layouts of everything and make it neat and flush. An audit of the five tabs found Today's cards split 50/50 over sheets split 37/63, gaps of 16, 20, 32 and 60px, the day running past the right column, Needs you headed unlike its neighbours, a week summary's title 152px left of every other row's, Show quiz 6px short of the edge, Upload's empty line and rows 12px in from its heading, and the Settings card 8px short of the edge. He approved a mock-up of Today and said build all of it.

**Decision.**

- **Today sits on one twelve-column grid on a laptop.** Next and Your day take the first four columns, Finn's card, What Finn did and Needs you the other eight; with Do next the cards are four each. One 16px gap across and down. Cards and sheets have a 20px radius and 24px padding.
- **The day ends where the right column ends**, at 320px at the least, and scrolls in its own sheet, opened an hour above now.
- **Every Today sheet has the same head**: its name in the serif and its count or time at the right. Needs you joins.
- **Every list row keeps the date column.** A week's summary shows the school week it covers (14–18 Sep).
- **Edges meet the content edge**: Show quiz, the Upload rows and empty line, the Settings card. An empty list's line stops at 60 characters.
- A phone keeps its order and full-width sheets. Upload keeps its title (decision 2026-09-30).

**Cost.** On a laptop the day is a scroll, not the whole day at once. Settings is wider (712px against 704). No new query.
