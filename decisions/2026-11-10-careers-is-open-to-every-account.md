---
title: Careers is open to every account
date: 2026-11-10
status: accepted
owner: Ari
---

# Careers is open to every account

Supersedes [Careers is invite-only while it is in testing](2026-10-24-careers-is-invite-only-while-in-testing.md).

**Context.** Ari, 2026-11-10, before the internship posts in the content plan (`00-inbox/2026-11-08-content-plan.md`, pillar 4): "open it to everyone". With Careers invite-only, a post about internships sent viewers to a connector that refused them.

**Decision.**
- `careers.GATE` is `False`. Every account's agent, Muse included, can call the Coast Careers connector and the school connector's Careers tools, and `careers_setup` switches Careers on for any account.
- **Jev is off.** `TYPESAFE_API_KEY` was unset on Fly the same day (v660), so no paid model reads a posting. Without the key `stage_fit` stages a `job_fit` item for the student's own agent, which answers with `submit_job_fit` (decision 2026-10-01), and the first sort was already the agent's on the agent path. Each account's own agent does the fit, at no cost to Coast. Setting the key again brings Jev back.
- The `/careers` browser pages stay admin-only, as every site dashboard page is (decision 2026-10-03). Students use Careers through their agent.
- Nothing else about Careers changes: the student presses Submit and Send, LinkedIn is never opened, and the per-student caps of the job-board sweep (20 a day, 300 a month) stand.

**The admin buttons while the gate is off.** `preferences.careers_granted` and the account page's Give / Take Careers access stay. Give does nothing a student can see. Take still switches the account's Careers off as the student would (its waiting work parked, its diagrams dropped), but the student can switch it on again from setup: it pauses an account, it does not shut it out.

**Closing it again.** `GATE = True` refuses every Careers connector call and every switch-on for an account without access, but an account switched on while Careers was open keeps `careers_on`, so the night's job-board sweep and staging still run for it. Closing for real is the gate plus switching those accounts off: `UPDATE preferences SET careers_on = false WHERE careers_on AND NOT careers_granted`, with their waiting Careers work parked as 0148 did. That is a migration, written when it is needed.

**Cost.** With Jev off, opening Careers costs Coast the nightly job-board sweep (capped per student) and, for accounts on the agent path (every account since 0078), nothing per posting; each student's own agent does more work at night.
