---
title: Ask the agent from every page, not from a box on Today
date: 2026-09-16
status: accepted
owner: Ari
---

Ari, 2026-09-16, the same day the chat box went under Today's band:
"instead of having an ask Muse chat box, an ask Muse button on the nav
bar where it opens a Muse chat, like /btw works in Claude Code. The user
then can use Muse on every page."

**The decision.** The nav carries an "Ask Muse" button (named for the
agent the student chose), last in the tabs box, so it sits on the rail
on a desktop and in the bottom bar on a phone. It opens a popover with
one field, on every page. The hand-off is the one the Today box had:
Claude or ChatGPT opened with the text, or the text copied and muse.ai
opened. The task buttons on School mail ("Ask Muse") and Assignments
("start with Muse") open the same box with their task in the field
instead of copying silently, so the student sees what is handed over.
The chat box under Today's band is gone. Coast sends nothing, stores
nothing, adds no endpoint.

**What it is not, yet.** Muse has no embed and no URL that opens a chat
with text in it, so the box cannot hold a live Muse conversation the
way /btw holds one inside Claude Code. The day Muse offers either, the
box becomes the chat itself with no other change to the design; whether
it has is a live-web question for the research session.

**Supersedes** the chat-box-under-the-band choice of 2026-09-16 (option
1 of the front-door work, recorded in `docs/hosted-behavior.md` §7).

**Checked the same evening.** Muse sends `X-Frame-Options: SAMEORIGIN`
and `frame-ancestors 'self'`, so no page can hold its chat; `?q`,
`?message` and `?prompt` are ignored, so nothing can be prefilled; and a
`window.open` with popup features opens a full tab in Chrome, for the
author's own click as much as the extension's. The hand-off stays copy
and open, the Muse tab reused by name, and the button says to paste.
A chat inside Coast waits on Meta offering an embed or a text-taking URL.

**A potential option, noted 2026-09-16 and not decided: Coast runs the
chat itself.** The ask box would call the Claude API from Coast's server
and stream the answer back into the box, with the connector's own tools
(courses, calendar, grades, work items, submit a draft) as the chat's
tools, so no tab opens and nothing is pasted. `docs/chat-agent-spec.md`
(2026-09-10) is the design. What keeps it cheap: prompt caching on the
tool list, system prompt and the student's context block at a one-hour
TTL; one model at low effort, Opus 5, with the answer route moved to
Sonnet 5 only when the measured monthly chat bill passes about $500; a
hard per-student monthly token budget enforced before the call; no
tutoring in the first version; short answers and thirty-day retention.
The spec's figures at 2026-09 list prices: about $0.02 a plain turn on
Opus 5 and $0.008 on Sonnet 5, so a heavy user at sixty questions a week
costs about $18 or $7 a semester against $15 a month. It needs the two
decisions in the spec's §11, the second inference exception first.
Nothing is built until Ari rules on those.
