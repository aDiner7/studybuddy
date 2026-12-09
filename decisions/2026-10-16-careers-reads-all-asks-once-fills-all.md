---
title: A sitting reads every form first, asks the student once, then fills and hands each tab over as it is ready
date: 2026-10-16
status: accepted
owner: Ari
---

Ari, 2026-10-16, after filling Clay's Ashby form through the sitting (3 1/2
minutes, stopped once to ask him three questions): "How can we do it so that
students, individually, can have multiple applications going simultaneously at
scale?" Of three options he chose two, "build 1 and 2", and picked both
recommendations.

**The decision.**

1. **Read all.** In a sitting the agent first opens every application and,
   typing nothing, reads each form's questions and sends them with a new tool,
   `submit_form` (lead, questions: label, type, options, required). Coast sorts
   them with the Greenhouse sorter (`careers_form.sort`), so a standard answer,
   the resume, the drafted answers, the student's own choice or "leave it" is
   decided by the same words. A form Coast already read from Greenhouse's API is
   kept as it is. Ashby's undocumented API is still not called (2026-10-13
   stands): the agent reads the page the student already has open.
2. **Ask once.** The agent puts every question only the student can answer, for
   every job, to the student in one message, and sends the choices with
   `submit_form` `answers`, each exactly one of the question's options. Then it
   fills straight through.
3. **Hand each tab over as it is ready.** As soon as it stops on a tab, the
   agent calls report_fill and tells the student that tab is ready (work
   authorisation and sponsorship first), so they read and submit it while the
   next fills. One list still comes at the end. The student presses Submit.

**Not changed.** The week stays an admin's until the live test (2026-10-12).
Parallel agent tasks (option 3) are not built.
