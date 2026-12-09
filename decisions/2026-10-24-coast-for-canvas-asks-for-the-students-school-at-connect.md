---
title: Coast for Canvas asks for the student's school at Connect, not at install
date: 2026-10-24
status: accepted
owner: Ari
---

# Coast for Canvas asks for the student's school at Connect, not at install

Supersedes one line of [Coast for Canvas is the default way to connect Canvas](2026-10-13-coast-for-canvas-is-the-default-way-to-connect.md): onboarding is three presses. It is now four. The Allow press on the extension's own page and Chrome's dialog are added. Everything else in that decision holds.

**Context.** On r/chrome_extensions, broad host access is the most common reason developers give for slow Chrome Web Store reviews. One reported cutting permissions took reviews from 12 days to under 2. The manifest asked for `*.instructure.com` and `*.inscloudgate.net` at install, so the install prompt read "all instructure.com sites". Ari approved the plan on 2026-10-24 (`00-inbox/2026-10-24-canvas-optional-host-permissions-plan.md`) with its recommended answers.

**Decision.**
- The only host asked for at install is `https://usecoast.app/*`. `optional_host_permissions` stays `https://*/*`, as decision 2026-10-23 left it for schools on their own domain. It is never granted as a whole.
- At Connect the extension opens `grant.html`, its own page. The student presses Allow, and Chrome is asked for exactly the school's origin and `https://*.inscloudgate.net/*`. Chrome takes a host request only from an extension page, inside a click, so the press can't happen on Coast's Connect page.
- Until the grant exists, a send stops with the kind `permission` before any request leaves the browser. The Connect page and the popup both say where to press Allow. If the student takes the access back, the popup says so straight away.

**The plan's four questions, as answered.**
1. inscloudgate.net is still requested alongside the school. Whether file downloads need it hasn't been tested against a real Canvas yet. If they turn out not to, drop it.
2. Custom-domain schools: the plan proposed narrowing the optional list to the two Canvas patterns. By the time this was built, master already supported custom domains through `https://*/*` (decision 2026-10-23), and narrowing would have broken them. The list stays `https://*/*`, and what is granted stays one origin.
3. Four presses, accepted. This entry records it.
4. `coast-school.fly.dev` had already been dropped on master before this change.

**Open, from the Codex review of 2026-10-24.**
- An install that held `*.instructure.com` before 0.3.0 may keep that grant, because Chrome bounds kept grants by required plus optional and `https://*/*` still covers it. No store install exists yet (`COAST_EXTENSION_URL` is unset), so only unpacked installs are affected. Taking access back is detected either way: the extension asks Chrome rather than matching the removed patterns.
- File downloads use the URL Canvas lists for each file. For a school on Canvas's domain, that URL is on the school's host and redirects to inscloudgate.net, and both are granted. A school on its own domain whose files are listed on another host (for example a `*.instructure.com` one) would now fail that download silently. The send still succeeds and the file is asked for again the next day. This hasn't been seen, and it needs a trace of one real download before it is ruled in or out.

**Cost.** One more press and one Chrome dialog during setup. A student who closes the Allow tab has to find the toolbar icon.
