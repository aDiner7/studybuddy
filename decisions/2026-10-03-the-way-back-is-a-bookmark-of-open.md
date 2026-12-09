---
title: The way back to the Coast page in Claude is a bookmark of /open
date: 2026-10-03
status: accepted
owner: Ari
---

**Context.** A student who made their Coast page in Claude or ChatGPT had no
easy way back to it. Ari asked for a button that has Claude open the page in
a tab and save it as a shortcut and bookmark. No web page can create a
bookmark (browsers have no API for it), and Claude in a chat cannot open a
tab for the student.

**Decision.** When Claude publishes the page it hands Coast the artifact's
link (`coast_write` what `artifact_link`; only a `https://claude.ai/artifact/`,
`/code/artifact/` or `/public/artifacts/` link is kept, in `preferences.artifact_url`, migration
0079). `GET /open` on Coast's own site, for a signed-in student:

- on the agent path with ChatGPT chosen: a new ChatGPT chat asking for the
  page (`https://chatgpt.com/?q=Show my Coast page.`), since ChatGPT's page
  lives in a chat and has no link;
- a link the student has opened from here before: straight to it;
- a link Claude saved since: a page showing the link once, with Open it
  (Codex, 2026-10-03: a tricked Claude could save someone else's page). Open
  it keeps that link in `artifact_url_confirmed` and answers with a page
  that navigates there (Chrome checks a form's redirect against form-action);
  from then on the bookmark goes straight there, until Claude saves another;
- no link yet: Coast's own `/`.

A signed-out student signs in with Google and comes back to `/open`. Claude's
reply ends with the bookmark line. The page carries a "Save a shortcut" box
with the `/open` link, ⌘D and iPhone Add to Home Screen, in Claude and in
ChatGPT. Settings (AI & connectors) says where the shortcut goes now.

**Cost.** One column, one write, one route, one box. The bookmark survives
a republish because it points at Coast, not the artifact. A student who has
never signed in on the site signs in once the first time. Nothing is
bookmarked for them; the box says how.
