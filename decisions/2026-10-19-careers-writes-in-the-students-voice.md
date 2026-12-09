---
title: Careers writes in the student's voice, learnt from their own sent mail
date: 2026-10-19
status: accepted
owner: Ari
---

Ari, 2026-10-19, "build 1 and 2", the second being ai-job-search's writing-style profile
(`03-writing-style`): answers and messages read like any applicant's. He chose "your Gmail Sent, then refine".

**The decision.**

1. **The student's agent learns how they write** the first time it writes for them in Careers: from about 30
   emails they wrote themselves (Sent mail, not forwards or quoted replies), through its own Gmail connector,
   it files a profile of at most 200 words (`coast_write "voice"`, or the careers connector's `submit_voice`).
2. **Coast keeps the description only** (`preferences.careers_voice`, migration 0131): never an email, and it
   refuses a profile carrying an email address, a phone number or a link.
3. **A profile learnt from mail is used only after the student approves it.** Careers set-up ("How you
   write") shows it with **Use this voice**; until then briefs carry `voice_waiting` and are written in plain
   English. A profile the student writes or edits there is theirs and approved (security review, 2026-10-19: a
   list of banned words cannot stop every order or claim hidden in free text; the student reading it can).
   Approving and editing happen only on Coast's own site in the student's browser, never through the page in
   Claude, which the agent presses through its connector; an approval is to the text shown and changes nothing
   if the profile changed since (Codex, 2026-10-19).
4. **Every Careers brief carries it as handed out** (`get_item`), with the rule that the voice changes how a
   thing is said, never what is claimed; without one, `learn_voice` says how to learn it, and to write as the
   brief says when the agent cannot read the mail.

**What it costs.** The agent reads the student's sent mail once; the profile is its reading, which the student
can correct. One read per Careers item handed out.
