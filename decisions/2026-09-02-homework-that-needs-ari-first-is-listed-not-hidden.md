---
title: "Homework that needs Ari first is listed, not hidden"
date: 2026-09-02
status: accepted
owner: Ari
---

Some assignments cannot be started by a session: a project proposal that asks
what *he* wants to research, a reflection on a reading *he* chose. Until today
those were invisible. The homework panel on the dashboard showed only drafts
that had been uploaded to Drive, and an undraftable brief never got that far,
so a 100-point PHY-1021 proposal due in two days had no row anywhere.

**The rule.** When a drafting session finds it cannot start an assignment
without a decision from Ari, it writes one line into the brief header, in the
same field format the brief already uses:

    - **Needs you:** pick a topic before this can be drafted

and stops. The upload script registers that brief in `homework-docs.json`
with no Doc link and the reason. The dashboard lists it in the homework panel
beside the real drafts, with the Canvas page to decide from and a note under
the title: *Needs you first: pick a topic before this can be drafted.* Once a
session drafts it and the upload runs, the real entry overwrites the waiting
one and the note is gone.

**What is deliberately not done.** The flag is written by a session, never
inferred from the prompt. "Propose" and "choose" appear in plenty of ordinary
assignments, and a false positive would bury a draftable item behind a note
telling Ari to act. The cost of the manual flag is one line the session must
remember to write; the cost of the heuristic is a wrong dashboard.
