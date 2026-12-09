---
title: "Per-user data is untracked, and onboarding is a Claude Code session"
date: 2026-09-03
status: accepted
owner: Ari
---

**Context.** After a week of use, Ari wants a second student -- his roommate,
who has the Claude desktop app -- to set Coast up alone and use it for a week,
to learn whether onboarding survives without the author present and what
breaks. Until today the repo was a snapshot of Ari's own semester: his roster,
extracts, notes, GPA inputs, and Docs indexes were tracked, and `CLAUDE.md`
introduced the student to Claude as Ari.

**Decision.**

1. Everything under `data/` is per-student and untracked, except the YU
   academic calendar and the recordings drop point, which are about the
   university and the machine. A fresh clone starts empty. Ari's copies stay
   on his disk, unchanged.
2. Onboarding is a guided Claude Code session driven by `ONBOARD.md`, after
   the by-hand steps in `SETUP.md`. No extraction script was added: syllabus
   extraction stays in-session, as decided 2026-08-28, so the trial tests the
   product as Ari actually uses it.
3. The student's profile lives in `data/profile.md`; `CLAUDE.md` points there
   instead of describing Ari. The GBrain MCP server left `.mcp.json` for Ari's
   local Claude config, because it hardcodes his home path and would fail
   silently for anyone else. launchd labels are `com.coast.*` and the shell
   scripts resolve the repo from their own location.

**What this does not decide.** No licence check, no packaged build, no
installer beyond `bootstrap.sh`. The roommate makes his own Google OAuth
client, which is the step most likely to lose him; `FEEDBACK.md` asks him to
time it separately. If that step alone costs the trial, sharing Ari's client
with test users added is the fallback, not a new project per buyer.

**What the adversarial review changed.** Codex read the onboarding against
the code and found the generic claim false: `regen_zman_dates.py` named six
of Ari's course codes, so a second student's courses would have received no
dates. It now dates every extract that has term dates, takes the UTS track
from `groups.morning` in the credits file, and leaves alone any block whose
dates did not come from it (marked `dates_generated`). That rule also fixed
a latent bug in Ari's own data: POL-1301's dates had two syllabus "no class"
days removed by hand, and the old script would have put them back on its
next run. The audit window was a hardcoded Fall 2026 pair and is now derived
from the extracts. ONBOARD.md gained the study-preferences questions,
because the daily job writes study blocks and would otherwise invent them,
and the `--prune` remedy for an audit `EXTRA`.

**Verified.** A fresh clone in a scratch directory, data emptied: every entry
point runs without a token and names the missing token rather than crashing
on a missing file. With a token and one extract copied in, the Canvas smoke
test, calendar preview, dashboard build, and weekly prep all succeed.
