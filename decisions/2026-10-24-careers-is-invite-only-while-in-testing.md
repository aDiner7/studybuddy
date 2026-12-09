---
title: Careers is invite-only while it is in testing
date: 2026-10-24
status: accepted
owner: Ari
---

# Careers is invite-only while it is in testing

Ari, 2026-10-24: "why is careers suite active for all users, its in testing
shouldnt be active unless i explicy give the users acess."

The `/careers` page was admin-only, but the Coast Careers connector
(`/careers/mcp`) checked only for a Coast token, and its `careers_setup`
switched Careers on by itself. Any account that added the connector had the
whole suite. [Coast Careers is its own connector, for students](2026-10-08-coast-careers-is-its-own-connector-for-students-with-no-dashboard.md)
said "students first" and named no gate; this supersedes it on that point
only.

1. **Off for every account.** `preferences.careers_granted` (0148) defaults to
   false. The migration gives access to the accounts on `COAST_ADMIN_EMAILS`
   when it runs, and switches Careers off, its waiting work parked, for every
   other account that had it on. Their job search, resume and drafts stay.
2. **Given one account at a time, by an admin.** The account's admin page has
   Give Careers access / Take Careers access away, with the confirm page and
   the action log every admin act has (`careers_grant`, `careers_revoke`).
   Taking it away switches Careers off as the student would, and drops the
   drawn diagrams of its Careers drafts from the diagram cache; a Careers
   download still drawing when access goes keeps nothing (the cache write
   checks access under the Careers lock).
3. **Where it holds.** Every Careers connector tool call refuses an account
   without access. So do the school connector's Careers tools, its Careers
   door operations and any call naming a Careers item, whatever the item's
   state (`tools.CAREERS_CALLS`), and every `/careers` page and form.
   `careers.switch` refuses to switch Careers on for one, and it is
   `careers_on`'s one writer, so everything that reads `careers_on` (the night,
   the admin counts) keeps the gate; the night's stagings read it again under
   the Careers lock, so a revoke during a staging leaves nothing queued. Being
   an admin does not give access by itself.
4. **Out.** The Careers tools stay listed for an agent without access; a call
   says the connector is invite-only. No sign-up, waitlist or request button.

**Cost.** One query more in production per Careers connector call, per school
connector Careers call, per `get_item` or `submit_draft`, and per Careers page
(the access read). The perf ceilings in `tests/server/test_perf.py` run with
the gate off, as the other Careers tests do, so they do not count it. A
downgrade of 0148 loses every access given by hand; upgrading again gives it
only to the admins. A school chapter whose diagram has the very same
source as a Careers draft loses its drawn copy at a revoke, and the reader
shows "not drawn yet" until a download draws it again; left as it is. A
staging that loses the race to a revoke inserts nothing but still reports
what it meant to stage; left as it is.
