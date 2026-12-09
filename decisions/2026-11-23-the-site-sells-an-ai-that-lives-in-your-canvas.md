---
title: The site sells an AI that lives in your Canvas, helping when asked, with no scheduled run promised
date: 2026-11-23
status: accepted
owner: Ari
---

# The site sells an AI that lives in your Canvas, helping when asked

Builds on `2026-11-22-the-site-sells-coast-in-three-equal-chats.md` and
`2026-11-22-the-public-pages-take-their-claims-from-one-table.md`, and supersedes their nightly wording.

## Decision

Ari, 2026-11-23: Coast is the core feature, a connector from a student's Canvas to the AI they choose (Muse,
ChatGPT or Claude), and the public pages say what that does for a student in plain words.

1. **No scheduled run is promised.** The scheduled run is opt-in: a student sets it up in their own chat, and
   most never do. No public page says "every night", "nightly", "overnight" or "in the morning". The page
   mentions the run once, as an extra ("Want it to check in on its own too? You can set that up in your
   chat."). The claims table loses its every-night field, and its trigger is now "when you ask".
2. **The value is staying up to date and getting help when stuck, not homework done for you.** The assignment
   story is "From assignment to unstuck": the AI walks the student through the work with the rubric and
   readings, and the student writes and submits it. The "first draft" lines are gone from the page, its
   Markdown twin, the schema and /llms.txt.
3. **Without and with.** Under the unchanged hero, a two-column "Without Coast / With Coast" section
   ("Same AI. Now it knows your classes.") takes the place of the app tiles. The tiles move below the
   internship stories as "Works with what you already use."
4. **Internships keep equal weight** with classes (Ari, 2026-11-23), asked for rather than found overnight.
5. **Jargon out.** "Context layer" becomes "Your AI, inside your Canvas.", and "one connector address"
   becomes "Paste one link into your chat's settings."

The hero is kept as Ari asked. Two of its lines promised a nightly run: a floating pill ("written overnight")
and one of the six sample chats ("What did you get done last night?"). Each was reworded in place under
item 1.

Gemini is left off the page. Its consumer app takes custom MCP connectors only for US adults on personal
Google accounts, and it is untested against Coast.

## Guarded by

`tests/server/test_site.py`: `test_no_public_page_promises_a_scheduled_run` reads every public
representation, including the hero script. `test_without_and_with_coast_sits_under_the_hero_and_the_apps_move_below_the_stories`
checks the section order on the page and in its twin.
