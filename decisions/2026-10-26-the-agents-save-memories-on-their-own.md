---
title: The student's agents save memories on their own, used at once
date: 2026-10-26
status: accepted
owner: Ari
---

Ari, 2026-10-26, on the shared memory once it was live: "the user shouldn't need to do this, the agent should
automatically be saving". Asked what stays as the safety net, he chose "visible, not approved"; asked what the agent
saves on its own, he chose "also what it notices".

**Supersedes**, in `2026-10-26-the-students-agents-share-one-memory.md`: point 3 (the student's words only) and
point 6 (a memory the agent files waits for the student's approval). The rest of that decision stands.

**The decision.**

1. **An agent saves without being asked.** When the student says something lasting about themselves, or the agent
   notices a lasting pattern in their work (a weak topic, a kind of deadline they miss, how they like notes), it
   saves one sentence in its own words, in the third person, through `coast_write "remember"` or
   `careers_remember`.
2. **Used at once.** No line waits for the student's Use. Every whoami and careers_whoami carries it from the next
   call. Lines that were waiting when this shipped are switched to used.
3. **Visible instead of approved.** The agent says what it saved in its reply ("I'll remember that…"). `/memory`
   still lists every line, to change or delete, and Forget everything stays.
4. **What still guards it.** A line is the agent's own sentence about the student, never text copied from a
   posting, email, page or file. The screen still refuses addresses, long numbers, links, orders and any mention of
   AI or an AI tool (locked decision 4).

**What it costs.** It reopens the gap the voice rule (2026-10-19) closed: a planted instruction that gets past the
screen and the agent's own judgment now reaches every brief without a person reading it first. A line inferred
from course material or mail is one step closer to that channel than a line the student said. In exchange the
student does nothing for memory to work, which is the objective: hours returned at an unchanged grade.
