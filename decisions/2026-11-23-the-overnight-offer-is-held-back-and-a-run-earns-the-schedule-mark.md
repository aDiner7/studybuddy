---
title: The overnight offer is made once and held back, and a finished run earns the schedule mark
date: 2026-11-23
status: accepted
owner: Ari
---

# The overnight offer is made once and held back, and a finished run earns the schedule mark

Builds on `2026-11-23-every-chat-gets-the-whole-script-and-work-reaches-drive`. That change has every chat open a
conversation with whoami, and train 104's review found two things it bent. Ari chose both answers on 2026-11-23.

## Decided

1. **The overnight offer is made once, then held back.** whoami gave `nightly` on every call until a night run
   reported, so a student with no overnight runs was offered them in every conversation. The agent now tells Coast
   when it has offered (`coast_write` what `nights`, `said` `offered`) or when the student said no (`declined`), and
   whoami holds the offer back 14 days after an offer and 120 after a no. This is the rule the lecture offer has
   had since 2026-11-16 (`0176`), on two columns of its own (`0190`).
2. **The request is always within reach.** whoami gives exactly one of `nightly` (offer it) and
   `nightly_if_asked` (never offer; schedule only if the student asks or has just said yes). The second is there
   while the offer is held back and also once a night run is on record, when whoami used to give no request at all.
3. **A no at setup is a no to the offer, and a yes clears the hold.** `coast_write` what `setup` with `night` `no`
   marks the offer declined. A `yes` clears an earlier no and the mark of the offer just made, so the whoami the
   setup script calls next gives `nightly` to schedule from.
4. **A finished run earns the schedule mark.** `agent_scheduled` was earned by whoami on a later campus day than
   the agent's first call, and a chat that only asks what is due calls whoami now. It is earned by `report_run` on
   a later campus day instead. Amends the 2026-09-25 rule, which read "every run starts here" of whoami.

## Fixed in the same change, from the review records of trains 104 and 105

- A fit question that changes (the resume or the search changed) is a new item under a new id. An agent that
  read the old one answers an item that is gone and is told so; its answer was kept for a question it never saw.
- The setup scripts schedule from whichever of the two keys whoami gives.
- A refused key refresh says why in the log, never the key.
- A test that read source text checks behaviour instead (a Save's Drive copy runs off the server's loop).

## Taken out: the paper upload to Drive

This change first reworked how a LaTeX paper's PDF is copied to Drive (no connection held, a lease, a file id
fixed before the file is made). The Codex gate found timing faults in it on two passes running: one shared file,
replaced in place by uploads that can overlap, is not made safe by a timer. The rework was removed and the upload
is as train 104 left it, with the findings its review recorded still open. Ari chose the redesign on 2026-11-23:
**one file per version**, made once and never written over, the chat handing over the new link on each revision.
It comes as its own change with its own decision.

## Not done

- `take_fit` still reads whether Jev is on from its own process. It matters only if the web and night processes
  disagree about the key, which is unset everywhere.
- Switching Jev back on costs one new reading for each posting an agent answered meanwhile.
- Muse's work-waiting offer (whoami, list_work and get_today) carries the overnight request on its own rule and is
  not held back by this one.
- An agent that never records the offer is offered-through as before: the hold depends on the `nights` write, as
  the lecture hold depends on `lectures`.
