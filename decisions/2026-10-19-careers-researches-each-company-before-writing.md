---
title: Careers researches each company once before writing for it
date: 2026-10-19
status: accepted
owner: Ari
---

Ari, 2026-10-19, after comparing Coast Careers with MadsLorentzen/ai-job-search: "build 1 and 2", the first being
its web-research step (`09-web-research`), which Coast lacked: answers and messages said why a company with no
fact about it. He chose "once per company, reused 30 days".

**The decision.**

1. **The student's agent researches a company once before writing for it:** its own site, product and
   engineering pages, its careers page and recent news, public pages only and never linkedin.com. It files a
   note of at most 250 words with its sources (`coast_write "company_research"`, or the careers connector's
   `submit_company_research`).
2. **Coast keeps the note for that student alone** (`company_notes`, migration 0130: row security, in the
   export, deleted with the account), one per company, and treats it as fresh for 30 days.
3. **Every Careers brief carries it as handed out** (`get_item`): the note and the rule to cite one sourced
   specific from it, or, with no fresh note, `research_first` with the rule to research and file it first.
   Briefs are staged at night, so the note is added when the agent takes the item, not when it is staged.
4. **A brief that names no company is left as it is:** there is nothing to research.

**What it costs.** One more read per Careers item handed out, and a minute or two of the agent's time per new
company. The note is the agent's reading of public pages; the rule says to state nothing it does not support.
