---
title: The site draws the dashboard for the page in Claude alone
date: 2026-10-03
status: accepted
owner: Ari
---

# The site draws the dashboard for the page in Claude alone

Amends "The way back is a bookmark of /open" (2026-10-03).

## Decision

The student's dashboard is the page in their own Claude (or ChatGPT). The site no
longer shows it in a browser. Ari, 2026-10-03: "I don't want users being navigated
to the original dashboard from the artifact"; "when I open the website I only want
to see the admin page".

- `/`, `/review`, `/chapter/…`, `/week/…`, `/exam/…`, `/work/…`, `/work/…/edit` and
  `/careers` opened in a browser by a signed-in account send the admin to `/admin`
  and a student to `/open`. Signed out, `/` is still the marketing page; mid-setup,
  still `/onboarding`, which stays on the site because the first connect happens
  there.
- The dashboard code stays: the page in Claude is the same routes drawn through the
  connector (`inclaude.Site`). That request carries `x-coast-in-claude` set to an
  HMAC of the server's CSRF secret, so a browser cannot send it. It replaces the
  plain `1`, which any student could have sent. Nothing is stored and no migration
  is needed.
- `/open` with no saved page shows one line and an *Open it in Claude* button (a new
  chat asking for the dashboard), instead of sending the student to `/`.
- The page in Claude links back to no dashboard page on the site. A form not
  named in `inclaude.FORMS` is left off instead of turned into an *Open on Coast*
  link, except setup's own steps. Sign out is gone from the page, since it has no
  site session. Delete my account goes through the connector (`/settings/delete`
  added to `FORMS`). Export and every file download stay direct links. The Upload
  tab no longer offers Coast's own upload.

## Cost

A student can't upload a file to Coast or a syllabus from Settings outside the
chat; the chat is the way. The route tests run with the gate off
(`tests/server/conftest.py`), because they browse the dashboard as the page in
Claude sees it. `tests/server/test_site_gate.py` turns it back on.

## Later the same day: Today is not kept in the browser

Seven Codex passes on PR 82 each found another way for the Today copy that the
page kept in the browser to outlive a deleted account. Ari, 2026-10-03, said
to drop it. The page now keeps only the stylesheet, drops any Today copy an
earlier page kept, and waits for Coast on every open, which takes about a
second. A disconnect from Coast, or a deletion made through the page, is
final until the page is opened again. Pages published before this need one
republish.
