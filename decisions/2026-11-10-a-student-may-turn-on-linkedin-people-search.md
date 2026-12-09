---
title: A student may turn on LinkedIn people search for their own agent
date: 2026-11-10
status: accepted
owner: Ari
---

Ari, 2026-11-10, after weighing Firecrawl's job tools: Muse can look people up on LinkedIn for the student, "it
works and i use it all the time", with the terms saying Coast does not take responsibility; then "go" on the plan.

**What it supersedes.** The 2026-10-01 rule that an agent never opens LinkedIn, for finding people only. The rest
of it stands: postings, application forms and company research come from the employer's own pages, never LinkedIn
(`answers.NEVER_HOSTS`, `careers_research`), and no agent sends, connects or applies on LinkedIn.

**The decision.**

1. **Off until the student turns it on.** The student asks their agent; it tells them LinkedIn may restrict an
   account it finds automated and that the choice is theirs, then sends `careers_setup` plan `linkedin_search`
   true (a strict boolean in `careers_plan`, no migration). False turns it off. The Careers pages are admin-only,
   so there is no page toggle.
2. **Read only, in the student's own signed-in browser.** `careers_whoami` gives `linkedin_search`, the rule, only
   while it is on: the company's page and its people search, at most 3 searches a company; never connect, message,
   follow, apply, sign in for them or ask for a password; signed out or asked for a code, it stops and uses public
   pages. Coast never holds a LinkedIn login.
3. **A person found there is kept with their profile as the source.** With it on, `submit_people` takes a
   `https://www.linkedin.com/in/<name>` source (tracking parameters dropped) and keeps it as their `linkedin_url`
   too. A search page, a company page or a short link is never a source. Off, it is refused as before. A fact about
   them still needs a public page.
4. **The terms put LinkedIn on the student** (effective 2026-11-10): their account and LinkedIn's terms are theirs,
   LinkedIn may restrict an automated account, and Coast is not responsible if it does.

**Not done.** No page toggle. The privacy policy, the landing page and the Connections rows still say Coast never
opens LinkedIn, which stays true of Coast itself. Not proven live in Muse.

**What it costs.** Nothing per call; one query in `submit_people`, made only when a person comes from LinkedIn.
The risk is the student's account, which is why it is theirs to turn on.
