---
title: Careers checks a guessed address with its own Reacher, and learns patterns with theHarvester
date: 2026-10-19
status: accepted
owner: Ari
---

Ari, 2026-10-19, after asking how Perplexity Computer finds a hiring
manager's email (it calls Apollo or Hunter, paid) and for "a free resource
like an opensource apollo". He chose: "self-hosted Reacher checks for guessed
addresses and theHarvester for pattern examples". Plan:
`00-inbox/2026-10-19-careers-checked-guesses-plan.md`. Approved by Ari the same day.

**Supersedes** the last sentence of point 2 of
`2026-10-11-coast-careers-finds-people-guesses-emails-and-drafts-in-gmail.md`
("No paid finder, no probing a mail server."), in part: no paid finder still
holds; probing is allowed as below.

**What 2026-10-11 said, and why.** A work email comes from the student
(`given`), a public page (`published`) or the company's pattern (`guessed`,
marked unverified). "No paid finder, no probing a mail server." It named the
cost itself: "A guessed address can bounce, and many bounces hurt the
student's Gmail; the unverified mark and the cap are the only guard, since
nothing is probed." No probing kept Coast off employers' mail servers and
spent nothing.

**What changed.** No free, open-source contact database exists; every one is
paid. The open tools do what Coast already does, guessing from a pattern,
and then check the guess with the company's mail server. Reacher does that
check without sending anything. Self-hosted, it costs one small machine and
no key. Meanwhile the guessed address is the one Coast trusts least: it is
kept out of follow-up notes entirely (step 6), and the student is asked to
send it unverified.

**The decision.**

1. **Coast may ask a company's mail server whether one guessed address
   exists, through its own Reacher**, a separate Fly app on the private
   network only. Nothing is ever sent. Only a guess the agent made for the
   student's own outreach is asked, once, and never a `given`, `published`
   or `apollo` address.
2. **A guess the server confirms is `verified`**, ranked after `apollo` and
   before `guessed`. A guess it rejects keeps no address. Anything else
   (catch-all, unknown) stays `guessed`, as before. A `verified` address may
   be used where a `guessed` one may not, the quiet-application note
   included.
3. **The volume stays tiny:** at most 20 checks per company domain per day
   and 200 across Coast; one check per address per 90 days; a catch-all
   domain asked once per 90 days.
4. **Coast's server may run theHarvester, a separate GPL program, on one
   company domain** with keyless sources only, at most once per 30 days, to
   find the pairs of names and addresses the company publishes. It keeps only
   the ten pairs the pattern needs, and only until the pattern is learnt.
5. **Both are off until their settings are set**, and each check or harvest
   is one line in the call log, without the person's name.

Point 2 of 2026-10-11 otherwise stands: `given`, `published` and `guessed`
mean what they did. So does everything else in that decision: Gmail drafts,
the student sends, cold email stays few.

**What it costs.** Coast's Reacher IP talks to employers' mail servers.
Without a PTR record some refuse or greylist it, and enough probing can
blocklist it. Point 3's caps are the guard, and the Reacher app sends none of
Coast's own mail. A small Fly machine, about $2–4 a month. Catch-all servers
answer nothing useful, so many guesses stay `guessed`.

**It reverts if:**
- the plan's T0 spike finds most providers answer `unknown` from Fly;
- 20 sends to `verified` addresses bounce or go unanswered like `guessed` ones;
- the Reacher IP is blocklisted.

Reverting unsets `COAST_REACHER_URL`, which leaves 2026-10-11 exactly as it
was, and gets a decision of its own.

**T0 spike, the same evening** (`00-inbox/2026-10-19-careers-checked-guesses-t0-spike.md`).
- **Reacher works from Fly:** both Google and Microsoft 365 answered with no PTR record, and it
  told real from made-up addresses on every domain that is not catch-all. Three of the five
  domains tried were catch-all.
- **theHarvester found 0 addresses** at five companies with keyless sources, so point 4 is not
  built. Coast never uses its breach and leaked-data sources.
