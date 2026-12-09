---
title: Coast Careers uses the student's own Happenstance to find who they know, and who can introduce them
date: 2026-10-24
status: accepted
owner: Ari
---

Ari, 2026-10-24, at the Cosign live check: "leave cosign for now i dont have
an account - lets use happenstance - users connects their happenstance". He
approved `00-inbox/2026-10-24-careers-uses-the-students-happenstance-plan.md`
as written, with the recommended answers, and asked for H1.

**The decision.**

1. **The student's own account.** Each student connects Happenstance's
   official connector (`https://happenstance.ai/mcp`) in their own Claude or
   ChatGPT. Coast holds no Happenstance key and makes no Happenstance call.
2. **People by `submit_people`, never `submit_connections`.** A connections
   import replaces the student's LinkedIn export.
3. **A known person's own address is `given`,** and only when it came from
   the student's own mail or contacts.
4. **A mutual is the warm-intro broker.** Where only a mutual knows someone at
   the company, the agent sends the mutual at that company with `broker`
   true and asks them for an introduction (Codex, H1 pass 1):
   - their archetype is `broker`, last in `careers_contacts`' order, and stays
     so when they are sent again;
   - the week hands their `why` and asks for an introduction
     (`ask: introduction`), not a referral;
   - a re-check asks the student's Happenstance whether they still know that
     person (`BROKER_VERIFY_RULE`), never whether they work there.
5. **No public page, no problem.** A person found with no page carries
   `https://happenstance.ai` as their source (`careers_people.HAPPENSTANCE_SOURCE`),
   as Apollo's people carry Apollo's. This answers the plan's open question
   1. `public_page` already accepted the address, so no check changed.
6. **Credits.**
   - The agent checks the balance first.
   - It runs at most one search a company, only for this week's companies
     with nobody known there.
   - When the credits cannot cover a search, it stops and tells the student
     once.
   - It never uses chat or research, never messages, never adds friends or
     joins groups, and never buys credits.
7. **Offered once, to everyone, in Claude or ChatGPT.** The offer says plainly
   that searches spend the student's own credits.

**What it costs.**
- **Credits:** each search spends 2 of the student's Happenstance credits,
  and how many a free account has is not stated.
- **Terms:** Happenstance's terms say nothing about agents or about reusing
  results.
- **Facts rule:** a person found this way still needs a dated public fact
  before a draft (decision 2026-10-24, the facts rule). A friend with no
  public footprint can be found but not yet written to.
