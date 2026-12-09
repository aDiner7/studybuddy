---
title: The marketing page shows the hosted app on a fictional semester
date: 2026-09-18
status: accepted
owner: Ari
---

Ari, 2026-09-18, after seeing a redrawn page in the style of a site he
liked: "looks great however the screen shots used are wrong we need to
pull from the web app", then "I accept all your edits, keep the fictitious
photos", then yes to downloading Inter.

**What changed.** The page at / for a signed-out visitor is a new layout
with motion (blocks rise in as they are reached, the five tabs crossfade,
the feature cards stack, the FAQ opens). Coast commit 447d949, site repo
commit 83543ed.

**The screenshots are the hosted app, on made-up data.** The old captures
were the local build's dashboard and the page named a Week tab that left
the hosted app on 2026-09-14. The new ones are `dashboard.render` on a
seeded five-course fictional semester (student "Dee"), each tab at 1440px
and 390px. Fictional on purpose: a real account puts professors' names
and school-mail senders on a public page. The line "the author's own
semester" is gone with the real captures, because it would no longer be
true.

**The copy names what the hosted app has.** Today, Assignments, Review,
Notes, Status. "Rebuilt every night" was dropped: the hosted page renders
live. Study blocks at 14, 7, 3 and 1 days (`coast/study.py` INTERVALS) and
a mock exam a week before (`coast/exams.py` LEAD_DAYS) were checked in
code; the other claims were checked only as far as a module that handles
them.

**Inter is self-hosted.** The policy (`default-src 'self'`) allows no
font from another origin. `site-inter.woff2` (48,256 bytes, SIL OFL, from
the `@fontsource-variable/inter` package) is on the static allowlist, and
the site's `build.py` stamps its URL in the stylesheet with
`assets.version`'s own hash: a static file asked for without it is served
`no-store`, which would have been a download on every visit.

**Shorter than the page it replaces.** The privacy facts table, "What you
need", the recorder section and the long referral explanation are now FAQ
answers and one referral line. Ari accepted that. The footer's support
address was dropped by the first draft and restored before the commit.

**Review.** Codex was locked out until 2026-09-19 15:12, so this shipped
on an in-house audit of the diff instead of a Codex "safe to ship". That
fallback is working practice, not a recorded decision. The audit found no
external URL in the shipped files, two innerHTML sinks that take only the
page's own static text, and the dropped support address. A Codex pass on
447d949 is still owed when the window reopens.

**Not decided here.** Whether the old light captures in the site repo's
`shots/light/` are deleted; whether the public claude.ai artifact of the
page is republished from the new `artifact.html`.
