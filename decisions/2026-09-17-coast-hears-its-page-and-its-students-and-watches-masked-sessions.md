---
title: Coast hears its page and its students, and watches masked sessions
date: 2026-09-17
status: accepted
owner: Ari
---

# Coast hears its page and its students, and watches masked sessions

**Decision (Ari, 2026-09-17).** Three things, to find the bugs and the
edge cases two trial students will not report on their own.

1. **Script errors are reported.** `coast.js` posts a browser error to
   `/client-error`: the browser's message, the file path, line, column,
   tab and browser name. Nothing from the page. Five a page load and
   thirty a student a day, so a loop cannot flood the table.
2. **The student can say so.** "Something off? Tell me." in the dashboard
   footer: a verdict and a word, a plain form post, thanked once. No
   pop-up and no timed prompt; a nudge after a student's first full week
   was considered and left out until the link proves it is ignored.
3. **Sessions on the dashboard are recorded, masked, with PostHog
   cloud.** Chosen over a self-hosted rrweb recorder, which would have
   kept the recordings on Coast's server at the price of days of work and
   a player to maintain. Off until `COAST_POSTHOG_KEY` is set.

**What this costs, said plainly.** The marketing page promised "Tracking
or ads: none" and "Into your Coast account, and nowhere else." The first
was withdrawn the same day; the second now reads "Into your Coast
account." with the recordings named in the facts beside it. The privacy
policy names PostHog, what a recording holds and what it does not.

**The rules the recorder runs under.**
- All text masked in the browser (`maskTextSelector: "*"`), every input
  masked, the Settings tab blocked, no recorder on the setup pages where
  the Canvas token is pasted. Only the nav's own buttons, the tab names, are legible.
- The student is their Coast id, never their email.
- Replay only: autocapture, pageviews, heatmaps, surveys and cookies off.
- posthog-js is served from `/static/posthog.js` (its
  `array.full.no-external.js`, 1.433.10), so "no page loads a script from
  anywhere but Coast" still holds. The policy header gains only
  `connect-src` to `*.posthog.com` and `worker-src blob:`.
- Checked 2026-09-17 by running the same rrweb with the same options in a
  browser against a seeded dashboard: none of the seeded text, the name,
  the email or typed input was in the events. **Course codes were**: they
  sit in link addresses and class names, which text masking does not
  reach. Accepted and disclosed in the policy.

**The alert stays clean.** The 07:00 alert goes to ntfy, a third party, so
it carries counts and an error's class and place, never a message or a
student's word. Ari reads those with `python -m coast_server.pulse`.

**Not verified.** An upload to a real PostHog project: the probe's mocked
endpoint started the recorder but saw no upload. The first thing to do
with a real key is open the dashboard and look for the session in
PostHog. The trial students signed up under the old wording and are told
directly before the key is set.
