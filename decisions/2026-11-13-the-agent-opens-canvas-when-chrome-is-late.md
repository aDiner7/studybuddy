---
title: The agent opens the school's Canvas in the student's Chrome when the extension is a day late, and never signs in
date: 2026-11-13
status: accepted
owner: Ari
---

# The agent opens the school's Canvas in the student's Chrome when the extension is a day late, and never signs in

## Context

Coast for Canvas (decision 2026-10-12) sends a student's Canvas about once a day while Chrome runs. When Canvas
signs the student out, it waits, and sends the moment a Canvas page loads in that Chrome (`tabs.onUpdated`). Many
schools' sign-in still remembers the student after Canvas's own session ends, so opening Canvas is often enough.
Muse now has a Chrome extension that works in the student's own Chrome. Ari asked whether Muse could keep the
student's Canvas login and sign in by itself; that was weighed and set aside: most schools add a phone check
Muse cannot pass, a stored school password conflicts with Coast never holding a Canvas credential (2026-10-12),
and schools that forbid tokens are likely to forbid that too.

## Decision

Open Canvas, no password (Ari, 2026-11-13).

- whoami's `canvas_sync` gains `open`, true once the last listing is 26 hours old (one missed daily send plus the
  hourly retry's slack), and `canvas_url`, the school's Canvas origin from Coast's own `universities` record,
  never from a page or the extension.
- `canvas_sync.rule` tells the agent: with a browser in the student's own Chrome (Muse in Chrome, Claude in
  Chrome), open `canvas_url` once that run, let it load, close it; read, click and submit nothing; at a sign-in
  page, leave it, never type a username, password or code, and tell the student to sign in once.
- This is the second exception to the agent never opening Canvas, beside a brief's `enter`.
- The 48-hour tell-the-student-once ask is unchanged.

## Not decided

Whether Muse's unattended runs can use its Chrome extension at all is unverified; until it is, this helps in runs
while the student's Chrome is open. A stored Canvas login is not adopted; bringing it back is a new decision.
