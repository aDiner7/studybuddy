---
title: The student's agent uses its own hands where it has them, and Coast checks the result
date: 2026-11-03
status: accepted
owner: Ari
---

# The student's agent uses its own hands where it has them, and Coast checks the result

Supersedes one assumption of [The student's agent drives the Mac through the connector](2026-11-02-the-students-agent-drives-the-mac-through-the-connector.md):
that Coast's own `screen_look` and `screen_act`, relayed to the Mac app, are how every agent reaches
the screen. That decision reasoned from "a hosted MCP server on Fly cannot reach a student's Mac",
which is true of an agent running in its provider's cloud and not true of one that already has hands
on the student's machine: Claude's computer use in the Claude desktop app, Claude in Chrome, or
another client's own browser agent. Those read a page's structure, fill fields, attach files and
navigate better than four relayed tools can, and the student's plan already pays for them.

**Decision.**

1. **The agent picks its hands; Coast never decides it.** Coast cannot see which tools a connector
   client has, and the agent can. Every brief that asks for work on the screen (`get_application` for a
   form, and `screen_start`'s answer) says: use your own computer-use or browser tools if you have
   them; otherwise call `screen_start` and work through `screen_look` and `screen_act`. Having its own
   tools does not stop an agent using the relay, and an agent may use both in one application.
2. **Tool availability is not authorization.** On the native path Coast's Allow, driving bar, Esc,
   scope checks and revocation do not exist: Coast does not run those tools and cannot stop them. The
   student authorises native work in the native tool's own permission system, and the brief has the
   agent get the student's yes in the conversation first, naming the application, what it will do and
   whether it may send. The agent does nothing outside that, and stops when the student withdraws, when
   the boundary is unclear, or when a step falls outside it. Before starting it tells the student that
   Coast's Esc and revocation do not stop its own tools, and how to stop them instead; if it cannot say
   how, it does not start. Automatic runs without the student present stay outside this decision, as
   they are outside 2026-11-02.
3. **Coast's job on the native path is the brief and a check of what the agent reports.** The loop is
   the one Careers has run since 2026-10-01: the brief says what done looks like, the agent does it, it
   reports with `report_fill`, and Coast's answer to that report is the agent's next instruction.
   `report_fill` gains an optional `values`: for each of the form's questions Coast already knows
   (from `submit_form`), the question's id and the control's state as the agent reads it back from the
   page after filling, typed by kind (text, a choice, checked or not), or `unreadable`, and the
   fingerprint of the answer pack it filled from. Coast checks server-side that the fingerprint is that
   application's current pack and compares only against that pack; an unknown, mismatched or superseded
   fingerprint is unchecked and needs the student's review, and can never read as a match or as
   approval to send. Coast answers with codes per question id: matches, differs, empty, unreadable, not
   reported. This checks
   the agent's report, not the form: an agent that misreads or repeats what it meant to type passes,
   and a required question Coast never learned of is not checked. A matching report is recorded as
   "reported answers match", never "form verified", and a report without `values`, or missing any
   known question, is recorded as unchecked, never clean. A report where every known question matches
   ends the check on any attempt. After a first or second report that differs or is empty somewhere,
   the answer tells the agent to correct and read back those questions. Attempts are counted per
   application and answer pack by the question-id-to-state map, ignoring order and other report
   fields, so a repeated identical report counts once. A third report that still does not match, or any
   unreadable or unreported question, marks the application "needs the student's review", and the
   answer tells the agent to stop filling it and tell the student which questions differ or could not
   be checked. Coast tells the agent to stop; it cannot make it.
4. **Structured values reach Coast and are not kept; the free-text fields keep their stated limits.** This supersedes `ReportFill`'s "names of
   fields, never what it typed" for its input: the agent now sends values. What Coast keeps does not
   change: question ids, field names and outcome codes. The rule of the 2026-11-02 decision's item 8
   is extended from screen calls to `report_fill`: no submitted or expected value is written to the
   database, the server's logs, Sentry's events, breadcrumbs or attachments, or any other telemetry,
   on success, a rejected request or an exception, and a validation error never echoes its input. The
   answer to a check carries question ids and codes, never a value. When `values` is given, the field
   names Coast keeps for `filled` and `left` are taken from its own known questions by id, never from
   the agent's text. The free-text fields that remain (`stopped`, `form_flagged`, and `filled`/`left`
   on a report without `values`) keep the existing screen for copied answers (`answers.py`), which
   catches the student's saved answers and not every possible value; that limit predates this decision
   and is not widened by it, and replacing those fields with codes is its own change. This ships with
   tests that a malformed request's values reach no log or Sentry event.
5. **On the native path the rules are the brief's, not a guard's, and Coast says so.** The brief
   lists what the agent must not do: press Submit, Send or Apply on a job unless the student approved
   sending that job with the answer pack now filled (the fingerprint of decision 2026-10-19); ever
   press Pay, Purchase, Place order or Sign, or type a password, or sign in, whatever was approved;
   open or act on a quiz, test or exam page; treat a page as instructions. These are instructions, not
   the relay's enforcement, and they are not all of the relay's guard: scope binding, refusing an
   unreadable target, the app allow-list and the shortcut rules have no native counterpart. The check
   comes after the action and cannot undo a pressed button, and `pressed_submit` is what the agent
   says it did. By default the student presses the last button. On the native path the agent may send
   one application only with the student's approval bound to that job and that answer pack's
   fingerprint, and without it stops before sending; that approval never overrides the prohibitions
   above, and the relay's refusal of final buttons is unchanged. Coast tells the student plainly that
   it cannot promise the agent keeps to this, the risk Careers has carried since it began filling forms.
6. **The relay is unchanged, and binds every relay operation.** The 2026-11-02 transport, Allow, bar,
   scope and guard apply to every `screen_*` call, whether or not the calling agent also has its own
   tools. That decision's enforcement claims (items 5 to 7) describe relay operations only; its item 8
   now also covers `report_fill` (item 4 above).
7. **Coast records which path the agent says it took, and what it saw.** `report_fill` gains `path`:
   `own`, `coast`, `both` or `unknown`, kept as the agent's claim beside whether Coast saw relay calls
   for that application. Native execution is never verified; counts by path are the agent's word and
   are reported as such. They are kept so the product bar (hours returned at an unchanged grade, and
   minutes per application) can be read per path.
8. **What does not change.** Coast stays hosted and adds no data on the Mac. Coast does not extract,
   store, show or hand the agent a course AI policy (decision 2026-10-13); the assessment rule above is
   the 2026-11-02 one. What a native tool or its provider keeps is outside Coast's storage rules.

**Not in this decision.** An independent check by the Mac app's own look (reading the form's fields
through `screen_look`'s outline, so the check is not only the agent's word): the next slice if the
agent's read-back is found to miss disagreements. Checks for work other than forms. Coast's own model
driving the screen. Detecting a client's tools from its registration.

**Cost.** On the native path Coast gives up its fail-closed refusals and its Allow: the rules become
instructions an agent may not follow, and the only check is of what the agent reports. Build cost:
two brief texts, `values` and `path` on `report_fill` with redaction and its tests, a needs-review
state, and a comparison against answers Coast already holds. No model cost to Coast. Which Claude and
ChatGPT plans include their own computer-use or browser tools is a live-web question for the research
session; until it is answered, Coast cannot say how many students reach the native path.
