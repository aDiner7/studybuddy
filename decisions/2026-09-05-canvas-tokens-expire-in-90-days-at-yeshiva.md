---
title: "Canvas personal access tokens expire in 90 days at Yeshiva"
date: 2026-09-05
status: accepted
owner: Ari
---

**Supersedes the "leave the expiry blank" instruction** in
`scripts/set_canvas_token.sh` and SETUP.md step 2. A blank expiry is not
offered.

**What happened.** On 2026-09-05, onboarding a student in a test clone,
the Canvas "New Access Token" dialog at `yu.instructure.com` would not
accept an empty expiry: Yeshiva's Canvas instance caps personal access
tokens at 90 days. The setup wording had promised a token that never
expires.

The same session surfaced a second failure in the token script. The
student pasted the token twice into the blind prompt (`read -rs` shows
nothing, so the second paste landed silently on the end of the first),
producing a 138-character value that was two identical copies of a
69-character token. The script wrote that value to `.env` *before*
checking it, so the clone's working token was overwritten by a rejected
one.

**Decision.**

1. The setup wording, in the script and in SETUP.md, now says: pick the
   longest expiry offered and note the date. Renewal is the same command
   run again. Nothing in the repo tracks the date; the student does.
2. `set_canvas_token.sh` validates the shape before anything else: exactly
   one `<digits>~<letters and digits>` token. A value whose two halves are
   identical is reported as "pasted twice"; anything else malformed is
   reported as not a Canvas token. The token itself is never printed.
3. The Canvas course-list check runs *before* the write, with the
   candidate passed through the environment. `python-dotenv` does not let
   `.env` override a variable already set, so the check exercises the new
   token while the old line stays untouched. Only a token Canvas accepts
   is written to `.env`. A rejected token leaves the previous one in place,
   and the script says so.

**Cost.** Every student re-runs the token script at least once a term.
That is one blind paste every 90 days, against a script that now refuses
the two ways the paste has gone wrong.

**Not decided.** Whether the daily job should warn as the 90 days
approach. Canvas does not expose a token's own expiry to the token, so a
warning would need the date recorded at set time. Left for a later
decision if a student is actually caught out.
