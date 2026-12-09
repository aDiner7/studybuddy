---
title: Finn finds a professor's address in the student's Gmail when the syllabus gives none
date: 2026-10-04
status: accepted
owner: Ari
---

# Finn finds a professor's address in the student's Gmail when the syllabus gives none

Adds to [Finn sends email on the student's one press](2026-10-04-finn-sends-email-and-hands-the-rest-to-claude.md), point 2 (who mail may go to).

**Context.** Asked to email his econ professor, Finn told Ari Coast had no address for Karen Novak or James Brandt. Many YU syllabi give none, and Coast attaches one only when the syllabus does. Ari, 2026-10-04: "dont you know her email address?", then chose a Gmail lookup plus a fix for ECO-1010's hosted reading.

**Decision.**
1. When Coast has no address for the one professor the student means, Finn searches the mail the student sent
   (`search_threads`, `in:sent to:"<name>"`, already in the page's capabilities). An address counts only when it
   is a recipient of mail the student sent, at the university's own domains (`school_domains`, now on each course
   `get_courses` returns), and matches the name by the rule Coast reads syllabi with (`coast/instructors.py`
   `matches_name`: the surname is required). Received mail never counts: anyone can put a name on mail, a Cc on
   it, or forge its sender, and the connector says nothing of a sender's authentication (Codex, 2026-10-04).
   Every result page is read (at most five); exactly one such address is used, and two, a search too long to
   read, or a page that is not what the connector promises give none.
2. Two or more professors with no address: Finn asks which one first, then looks.
3. Finn tells the student the address came from their Gmail; it shows on the email, and nothing goes until their press of Send.

**Cost.** A Gmail search per such email. A student who has never written to that professor from the connected Gmail gets no address, and Finn asks them for it, as before.
