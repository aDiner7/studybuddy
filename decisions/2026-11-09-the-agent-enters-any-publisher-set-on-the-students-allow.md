---
title: The agent enters any publisher set on the student's Allow, and stops at Submit
date: 2026-11-09
status: accepted
owner: Ari
---

# The agent enters any publisher set on the student's Allow, and stops at Submit

Supersedes point 4 of [The agent enters McGraw Hill Connect answers on the student's Allow](2026-11-03-the-agent-enters-connect-answers-on-the-students-allow.md)
("Connect only. Each further tool is added after one supervised run on a real set"), and widens that
decision from one publisher to every publisher platform a prep brief names. The rest of the 2026-11-03
decision stands unchanged: the Allow is asked set by set on Today and stored on the set, `enter` and
`access` are rebuilt on every hand-out and never kept from storage, the prep sheet is still what the
agent submits to Coast, and the stops are the same.

**Problem.** The Connect-only list left every other publisher set as a prep sheet and the student
doing the whole set — MindTap, Pearson MyLab, WebAssign, ALEKS and the rest of the platform class,
including platforms Coast does not know by name. Checking his own Muse against the feature list on
2026-11-09, the one gap Ari cared about was the worked example: the questions live in the tool, so the
agent could not work from them. Ari, 2026-11-09: "i want to change the prep part, i want you to go
into the other tool, store the users credentials if needed and help the student/user" — and, asked
where the line stops in the tool: "Also enter answers in the tool, but never press Submit."

**Decision.**

1. **Every platform tool.** A prep brief carries a `tool` only for a publisher platform (staging sets
   it for no other class), so a named tool is the whole gate: the Connect allowlist is gone. Today
   asks for each waiting platform set by its own name, `/publisher` takes an answer for any of them,
   and `get_item` adds `enter` or `access` for any of them.
2. **The student's own login, when Canvas is not enough.** Opening from Canvas still signs the
   student in where the launch does that. Where a tool asks for its own sign-in, the agent uses the
   login the student stored for that tool in their own agent's secure vault — the student puts it
   there themselves, through the vault's secure entry; the agent never asks for a login in chat, never
   types one sent in chat, and no login is ever stored by Coast. With no stored login the agent stops
   at the sign-in page, leaves the set to the student and says so in the prep sheet.
3. **The stops are unchanged.** The agent enters answers and never presses Submit; it stops at a
   quiz, test or exam, a timed or proctored set, and any check, hint or attempt counter that would use
   an attempt. Canvas itself is never entered: nothing is typed into Canvas and nothing is submitted
   there. Only an agent with a browser on the student's own computer can enter; one without writes the
   prep sheet as before.

**Risks accepted.** The 2026-11-03 caution carries over to every tool now, not just Connect: nobody
has shown that an answer typed into each of these platforms stays unrecorded until Submit, so the
brief still stops at any attempt counter, and a tool's own terms may restrict automated access — the
Today card says so for the tool it names, and the account and the choice stay the student's. Locked
decision 4 stands: the student is responsible for their course's rules.

**Not done here.** Quizzes and timed or proctored sets stay leave-it; whether a quiz the student
wants done is ever entered is a separate decision Ari has not taken. A standing Allow (one yes for a
tool, or for all sets) is not built: the per-set press stays the only way in.
