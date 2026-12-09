---
title: Earn is a public page in the marketing site's look
date: 2026-10-01
status: accepted
owner: Ari
---

Ari, 2026-10-01, on seeing `/earn` in his browser: "this earn page needs to
be available on the marketing site and fit the design style of marketing
site". Asked four questions the same evening, he chose: a public Earn page;
linked from the footer only; written for anyone, cash first; the
dashboard's Earn tab does not change. He approved the plan and its words
and kept the Copy button.

**The decision.**

1. **`/earn` answers a signed-out visitor.** It says what a referral pays
   and carries one button, "Sign in with Google to get your link". It shows
   nobody's link and holds no form. With billing off it redirects home, as
   before: there is no code to share.
2. **Signing in from that button comes back to `/earn`.** The button is
   `/earn/signin`. The sign-in callback honours that one exact address
   besides the connector's; never a prefix of it, never a general "next"
   parameter. Every other sign-in lands on `/` as it did.
3. **Signed in, the page is the Earn tab's own block** with the same Save
   and the same rules. Only the frame and the stylesheet differ.
4. **The page wears the marketing site's look**: that page's stylesheet,
   with `earn.css` for the form and `earn.js` for Copy, and none of the
   dashboard's. It does not follow the student's saved theme.
5. **The marketing page links to it from the footer only**, before Terms.
6. **The dashboard's Earn tab and the wizard keep their look.**

The words on the public page carry the earlier decisions' figures and no
new terms: $10 at a friend's first payment and again at their third, or a
free month instead (*Referrals pay twice, in cash or a free month*,
2026-09-29); a referrer need not be a student, and referring oneself earns
nothing (*A creator who is not a student can hold a referral link*,
2026-10-01).

**What it costs.** A public, indexable page states what Coast pays for a
referral. `/earn` depends on the marketing stylesheet's own class names, so
a redesign of that page can break this one. The page is dark whatever theme
the student chose.

**Supersedes** item 2 under "What follows from it" in *A creator who is not
a student can hold a referral link* (2026-10-01), where `/earn` shows the
block "in the wizard's frame, to any signed-in account". The rest of that
decision stands.

**Not reviewed.** Codex is out until 2026-10-04. The route went in on the
touched test files and a look in headless Chrome.
