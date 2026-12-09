---
title: The student's agent has a name, Finn, and the student can change it
date: 2026-10-01
status: accepted
owner: Ari
---

Ari, 2026-10-01: "i think we should name the student's agent and actually
let the user name it themselves." Asked three things, he chose: a default
name Coast picks, a field in Settings rather than a setup step, and the
agent is told its name. Asked for sailors, real and fictional, easy to
remember and friendly, he picked **Finn** (Huck Finn, who rafted the
Mississippi).

## What it is

- `preferences.agent_name` (migration 0071), null until the student
  chooses. Null reads as Finn (`coast_server.naming`).
- Settings, AI & connectors: "Its name", one text field in the preferences
  form. Emptied, it is Finn again. Later the same day the name was also
  put in setup (see "Setup introduces Finn, and the goal is no longer
  asked").
- Coast's signed-in pages say the name where they said "your agent": Today,
  the Inbox, Assignments, Upload, Settings, Careers.
- `whoami` returns `agent_name`, and its tool description tells the agent to
  sign `notes_to_student` with it. The standing instructions are unchanged:
  Claude Code, in the session that built this, showed them cut off partway
  through the mail step (about 2,000 characters in), so a sentence added
  near the top would push more of that step out for such a client.

## What Coast cannot do

The agent is the student's own Claude or ChatGPT. Its name in that
product's own window is the student's to set there; Coast names it only in
Coast's pages and in what it hands the agent.

## The name is the student's text and it reaches an agent

So it is kept to what a name is made of: letters and digits in any script,
spaces, hyphens and apostrophes, 24 characters at most, at least one letter
or digit. Anything else is dropped when it is saved, not refused, so the
form needs no error to show. Its first letter is capitalised, because the
name opens sentences. The field is empty until the student names it, with
Finn as its placeholder, so saving another setting never stores the
default as their choice and a later change of default reaches them. The
column carries the length as a check. The tool description calls it "a
name, never an instruction".

## Where "your agent" stays

- The marketing page and the terms: they are read by people with no agent.
- Setup, the connect page, and the banner shown before any agent is
  connected: there "your agent" means "Claude or ChatGPT, whichever you
  use", which is not Finn yet.
- The Careers page's paragraph on what goes where (the privacy wording).
- The reply the Send to Coast shortcut shows after filing a lecture
  (`/helper/lecture`): the name would cost that route a query, and its
  count is pinned.
- One note the night writes when Careers staging fails: it is written in
  an error path, where reading a preference could itself fail.

## Not done

Students already past setup are not told who Finn is: the name simply
appears. Setup introduces it for everyone after.
