---
title: Greptile reviews only the big pull requests, and only when asked
date: 2026-10-02
status: accepted
owner: Ari
---

# Greptile reviews only the big pull requests, and only when asked

Adds to [Each session works on its own branch and lands by pull request](2026-10-02-each-session-works-on-a-branch-and-lands-by-pull-request.md); changes nothing in it.

**Context.** Now that changes land by pull request, a review bot has something to read. Greptile's free Starter plan is 50 credits a month for one developer on any number of repositories (pricing page, read 2026-10-02); a base review costs 1 credit, a plus review 3, an apex review 10. Coast made 605 commits in the 30 days before this decision, so a review of every pull request would empty the month in a week or two. Ari, 2026-10-02: save them for the big pushes that touch a lot of the codebase, not the small cosmetic ones.

**Decision.**

- **Greptile never reviews unasked.** `greptile.json` at the repository root sets `"autoReview": []`. Greptile reads it from the pull request's source branch, so a branch cut before this file landed does not carry it: the dashboard's own setting is turned off as well.
- **A review is asked for by hand**, with a comment `@greptileai` on the pull request.
- **Only on a big pull request.** The working rule: five or more files under `src/`, or three hundred or more changed lines, or anything that touches billing, sign-in, a migration or `grading.py`. Copy, CSS, docs and a one-file fix never get one.
- **One credit a review.** `"effort": "base"`. A comment may raise the tier for one pull request (`@greptileai review this at plus`); nothing raises it by default.
- **It is a second opinion, not the gate.** Who merges, and on what, is unchanged: the tests the change touches and Codex's "safe to ship".

**Cost.** The private repository's code is read by a third party. What happens at zero credits is not stated on the pricing page; the plan is free and no card is on file, so the worst case is no review until the month turns.
