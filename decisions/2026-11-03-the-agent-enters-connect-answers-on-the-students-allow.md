---
title: The agent enters McGraw Hill Connect answers on the student's Allow, and stops at Submit
date: 2026-11-03
status: accepted
owner: Ari
---

# The agent enters McGraw Hill Connect answers on the student's Allow, and stops at Submit

Supersedes, for McGraw Hill Connect only, the "never sign in to that tool" rule of
[Off-Canvas homework is staged as prep](2026-10-29-off-canvas-homework-is-staged-as-prep.md) and its
restatement in [The agent reads public pages an assignment names](2026-10-31-the-agent-reads-public-pages-an-assignment-names.md),
and the read-first, typing-earned design of `00-inbox/2026-10-31-external-tool-assignments-spec.md`.

**Problem.** Canvas often sends the student to a publisher's site for the work itself. The agent got a
prep sheet and the student still did the whole set. Ari, 2026-11-03: "we need to get into mcgraw hill if
the user allows and wants us to." He first chose Allow once / Always allow / Deny, then, the same day:
"we should just ask the user if they allow coast to go ... just allow once", one yes for one set.

**Decision.**

1. **Asked set by set.** While a Connect set is staged, Today shows a card naming it: "Let Finn do
   <set> in Connect?" with **Allow** and **Don't allow**. The answer is stored on that set
   (`work_items.brief.publisher_answer`) by the press alone (`POST /publisher`, the student's own waiting
   Connect set only). A yes typed in a chat does not count: the agent sends the student to Today. Nothing
   is remembered across sets, so there is no setting to change and nothing to expire.
2. **What the agent does.** With Allow, that set's brief, as `get_item` hands it out, adds `enter`: open
   the set from its Canvas page (Canvas's launch signs the student in, so no McGraw Hill password is ever
   asked for or typed), enter the answers, and stop before Submit. It still writes the prep sheet, which is
   what it submits to Coast, and says in it how many answers it entered. It stops and leaves the rest to
   the student at a sign-in page, a quiz, test or exam, a proctored or timed set, any "check my work" or
   attempt counter, and Submit. Only an agent with a browser on the student's own computer can do this;
   one without writes the prep sheet as before. With no answer the brief says to send the student to
   Today; with Don't allow it is the prep sheet as before and the card does not come back.
3. **Rebuilt every time.** `enter` and `access` are dropped from the stored brief and rebuilt from the
   set's answer on every hand-out, so nothing stored can let the agent in (Codex, 2026-11-03).
4. **Connect only.** Each further tool is added after one supervised run on a real set shows how it
   records typed answers.

The earlier per-student, per-run design (Allow once bound to a run, Always allow) was dropped before it
shipped: Coast's connector is stateless, so "one run" could not be enforced exactly (Codex passes 1-2).

**Risks accepted.** Nobody has yet shown that an answer typed into Connect stays unrecorded until Submit;
the brief stops at any attempt counter, and the first live run is supervised. McGraw Hill's terms likely
restrict automated access, so the card says the account is the student's and the choice is theirs.
Locked decision 4 stands: the student is responsible for their course's rules.

**Not done here.** Other publisher tools; ALEKS (McGraw Hill, but a separate tool); unattended runs on any
agent without a browser on the student's computer.
