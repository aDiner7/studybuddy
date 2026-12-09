---
title: Finn has a card on Today, and what it did is its own sheet
date: 2026-10-03
status: accepted
owner: Ari
---

# Finn has a card on Today, and what it did is its own sheet

Supersedes [What the agent did is a fold on Today](2026-10-02-what-the-agent-did-is-a-fold-on-today.md) on where the section sits and that it folds, and moves the button of [Do my work is on Today whenever an agent is connected](2026-10-01-do-my-work-is-on-today-whenever-an-agent-is-connected.md) and its silent-agent banner into one card, renamed *Run Finn now*.

**Context.** Today said the same thing three times: a red banner ("1 item waiting, and Finn has never run. Press Do my work below"), a plain line under it with the button ("1 item waiting for Finn." and *Do my work with Claude*), and the fold. The banner pointed at a button it was not attached to. Ari, 2026-10-03: design the item waiting for Finn and its button better and place them better, name the button for Finn, keep Needs you, and give what Finn did last night its own section instead of a drop-down. He chose layout A of two mock-ups, the label *Run Finn now*, the warning inside the card, and What Finn did above Needs you.

**Decision.**

- **Finn's card sits in the top row**, after Next and Do next, in their card grammar: a dot and the agent's name with when it last ran, the count as the headline (*1 item waiting*, or *Nothing waiting* with "A run now still reads your school mail."), and one solid button, *Run Finn now*. The name is the student's agent's. Under the button a line says what the press does: Claude and ChatGPT open with the ask filled in; Muse copies it. In the student's own Claude the button is the `runq` button that writes on the page, unchanged but for its label.
- **The card says why it needs a press.** The connected-and-silent and came-and-wrote-nothing banners become one amber line in the card, with *Schedule it nightly* where it applies; the dot turns amber with it. The other banners (no nightly run, a failed run, Google expired, no agent connected) stay banners: they are not fixed by this button.
- **What Finn did is its own sheet, above Needs you**, headed like Your day: the name, when (*last night 02:51* for a run between 18:00 and 06:00, else *today* or *yesterday*), the count, the agent's sentence, and a row with one button for each thing written in the last 24 hours. It is always open. With an agent connected and nothing written it says "Nothing written in the last day."; with no agent connected and nothing written it is not there. The rules of 2026-10-02 on what it lists and on the agent's untrusted sentence stand.
- **No statement of its own.** The card and the sheet are drawn from what the page already loads; the pinned query count for `/` does not move.

**Cost.** The top row holds three cards on a laptop, so Next and Do next are narrower; on a phone the Finn card comes third, then Your day straight under it (Ari: students look at the day next), then What Finn did and Needs you. A draft waiting to be read can be on Today twice, in Needs you and in What Finn did, now with both open. The setup pages keep their *Do my work* label; only Today's changed.
