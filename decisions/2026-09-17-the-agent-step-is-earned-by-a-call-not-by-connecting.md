---
title: The agent step is earned by a call, not by connecting
date: 2026-09-17
status: accepted
owner: Ari
---

Ari, 2026-09-17, at the end of the day that began with "most things were
not being filled out" on two trial students' phones.

**The bug.** Step 4 of the setup page took its tick and the title "Agent
connected" the moment a connector was authorised. The instructions for
scheduling the agent's night sat underneath, inside a step that looked
finished. Both trial students did what the page asked: they connected
Claude, saw the tick, and stopped. One agent never called Coast at all;
the other's only two runs were by hand on setup day. Every server run for
both was `ok`, so nothing else said anything was wrong. Ari asked whether
to delete the accounts and start over; the accounts were healthy, and a
second pass through the same page would have ended at the same tick.

**The decision.** "Connected" is not "working", and the page stops saying
it is. The step has three states:

- *Not connected*: as before, how to connect Muse, Claude or ChatGPT.
- *Connected, not proven*: the step stays open and numbered, titled
  "Schedule your agent's night". It names the connected agent, says it has
  not called Coast (yet, or in N days), says how many items wait for it,
  and leads with the scheduling steps. The page reloads itself every
  twenty seconds in this state, as it already does during the first
  ingest, so the press of Run now in the agent turns the step green while
  the student is still looking.
- *Proven*: the tick, "Your agent is running", and when it last called.
  The scheduling steps fold into a details element.

Proven means a real call from the agent in the last three nights, read
from the newest `last_used` across the student's connector tokens
(`oauth.last_agent_call`). After three quiet nights the step reopens; the
Today notice (2026-09-17) already sends the student back to it, and the
morning alert already tells Ari at thirty-six hours.

**What the signal is, and is not.** A call by hand in a chat earns the
tick as well as a scheduled one: Coast cannot see whether a schedule
exists, only whether the agent comes. That is why the tick decays. A
student who ran it once by hand and never scheduled it sees the step
reopen three nights later, which is the truth arriving late rather than
never.

**Found on the way.** `oauth.grants` reads `last_used` from a grant's
refresh row, and the stamp only ever lands on access rows, so the "last
used" it returns has always been empty. This decision reads the stamp
across all of a student's tokens instead; `grants` itself is unchanged
and wants its own fix.

**Also changed.** The Today notice for a silent agent picked its fix from
the saved agent preference, which defaults to Muse; both students
connected Claude and never touched it. It now goes by the agent that is
actually connected.

**What this supersedes.** The "Agent connected" done-state of the setup
page (2026-09-13 to 2026-09-17). It completes, and does not replace,
`2026-09-17-claudes-night-is-a-cloud-routine-not-a-desktop-task.md`.

**Addendum, 2026-09-17, later.** The "found on the way" paragraph is
settled: `grants` now reads a grant's last use across its token family,
and the stamp itself moved. It was written only by `whoami`, onto every
access token the student held, so with two agents connected one agent's
night made the other look alive, and the step said "Claude and Muse last
called" with a single time. The endpoint now stamps the token that made
the call, on any call (`oauth.touch`, at most one write a minute), and the
step names each agent with its own last call or "has not called Coast yet".
Stamps written before this change were shared between agents and stay in
the table; they age out of the three-night window on their own.

**Addendum, 2026-09-17, night: the open step offers Muse first.** The
routine's five steps cannot be cut from Coast's side: a Claude chat has
no tool that creates a routine and says so, a prefilled `claude.ai/new`
link does not send and carries a red caution banner, and the routine
form takes nothing from a link. Ari judged five steps on another site
too much to ask of a student. Muse is one paste and schedules itself
(decision 2026-09-12), but its steps showed only before any agent was
connected, so a student who had connected Claude could not reach them.
While the step is open and Muse is not connected, it now leads with
"Simplest: switch to Muse" and keeps the routine below as "Or keep
Claude". Both can stay connected; the step turns green for whichever
calls. Open, and Ari's to weigh with numbers: whether Coast should write
the work itself and need no student agent at all.

**Addendum, 2026-09-17, evening: with work waiting, the student hears
when Ari does.** student U ran his agent once by hand on Monday the 15th and
had fourteen items waiting; on Wednesday the morning alert had flagged
him since 07:00 (its clock is 36 hours) while his own setup page still
showed the tick and his Today said nothing, because the student-facing
rule was three nights. When work is waiting, the step and the Today
notice now keep the alert's clock: work staged at 01:00 is due at 02:00,
so 36 quiet hours is two missed nights, and the notice says "no call
from your agent in two nights". With nothing waiting a quiet agent is
normal, and the three-night rule stands.

**Addendum, 2026-09-17, late: one path open, the other a line.** The open
step had grown to two headed options, eight numbered steps and two notes,
and left the student to work out which option was theirs. It now opens the
path for the agent that is connected and folds the other into one line:
with Claude connected, the routine steps lead and "Or switch to Muse:
free, needs a new account" is a details element; with only Muse connected,
the Muse test line leads and the routine folds; with neither named, Muse
leads. This replaces the "offers Muse first" ordering of the addendum
above, which put Muse first for everyone. Neither path is called simple:
the routine is five steps Coast cannot shorten, and Muse needs an account.
