---
title: Settings is six groups, the plan first and deleting last
date: 2026-09-29
status: accepted
owner: Ari
---

Ari, 2026-09-29: "go with the regroup, the delete my account isnt smooth
should just be delete my account and another confirmation check, no need to
type in email. then everything should be organized and categorized."

**Decision.**

- Settings is six groups, top to bottom:
  1. **Subscription:** the free week or the plan, Subscribe, the referral
     link and the payout handle.
  2. **AI & connectors:** the agent, Canvas, the calendar feed, the agent's
     connection, Google, and recordings.
  3. **Schedule:** time zone, run hour, nights, study time, study on Shabbat,
     and Refresh from Canvas.
  4. **Classes:** syllabi and AI policy.
  5. **Appearance & display:** theme and text size.
  6. **Account:** the Drive folder, export, sign out, and delete.
- The preferences are one form (`#prefs`) whose fields sit in three groups
  through the `form=` attribute. Each group has its own Save, and every Save
  sends every field, so the server is unchanged.
- **Delete takes two presses.** "Delete my account" opens the warning with
  "Yes, delete my account" and Cancel. The server takes only `confirm=yes`,
  behind the existing CSRF check. The typed email is gone.
- **Paste a lecture moves to Today,** folded until opened, and a paste
  returns to Today.
- **Laid out the way System Settings is** (Ari, the same day: "the way Apple
  does their settings"). This replaces a row of tabs tried first.
  - On a wide screen the categories are a list with icons on the left, and the
    chosen category sits on the right.
  - On a phone Settings opens on the list. Tapping a category opens it, with
    "‹ Settings" to go back.
  - Rows put the label on the left and the control on the right, on
    hairlines, with no boxes (DESIGN.md holds). On/off settings are switches,
    and the nights are chips.
  - Choosing a category is a radio the stylesheet reads with `:has()`, as the
    dashboard's pages are, so it costs no request and needs no script.
    `st-home` means nothing is chosen: the list on a phone, the first category
    on a wide screen.
  - `?s=` opens a given category, and every Settings form returns to the one
    it came from.
- Nothing else is added or removed.

**What it costs.** Deleting no longer asks for the email, so a mistaken
delete is two deliberate presses instead of a typed address. The export is
one line above it.
