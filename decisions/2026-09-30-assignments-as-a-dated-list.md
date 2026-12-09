---
title: Assignments as a dated list
date: 2026-09-30
status: accepted
owner: Ari
---

# Assignments as a dated list

Supersedes [Assignments are soft sheets](2026-09-29-assignments-are-soft-sheets.md).

**Context.** Ari preferred the dated list from before the soft sheets, and wanted it modernised to feel like the new Inbox ([The Inbox is a dense list](2026-09-30-the-inbox-is-a-dense-list.md)). The sheets cost space: each deadline took three rows, with the date on the right and the buttons on a row of their own.

**Decision.** Ari approved the mockup on 2026-09-30. The list keeps two things from the old design. The date sits in its own column on the left, with the countdown pill under it. The deadline colours return on the date and the pill: red for the next two days, brass for the rest of the week, grey for Later. From the Inbox it takes these:

- **Full width, no sheet, one line per deadline on a laptop.** Each row has the date; the ink title with its class, due time and points under it; the draft's state; then the buttons, the first in solid ink. "Next 7 days" and "Later" are small grey headings.
- **The state is a short label in its own column**: Draft ready (green, with a check), Staged tonight, Waiting on you, Nothing to hand in, Handed in, or Not staged yet. The full sentence shows on hover.
- **All, Draft ready, Staged and Not staged tabs.** They are radios the stylesheet reads. Waiting on you, Nothing to hand in and Handed in count under Not staged. Each tab's count follows the class picked on the rail, as the folder counts do.
- **The agent's button reads its name alone** ("Muse", "Claude", "ChatGPT"). Its accessible name says "Start with …".
- **On a phone** a deadline is two lines (Ari, 2026-09-30: the first phone layout was too much to look at). The first line is the title with the Doc, when a draft is ready, and the Canvas page. The second is the countdown (the date under Later), the class, and the draft's state when there is one. The due time, points, the agent's button and "Not staged yet" show only on a wider screen.

**Out.** The draft state on Today is unchanged.
