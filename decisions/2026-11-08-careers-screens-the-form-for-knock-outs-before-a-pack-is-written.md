---
title: Careers screens the form for knock-outs before a pack is written
date: 2026-11-08
status: accepted
owner: Ari
---

Source: the manual Coast test Ari directed on 2026-11-08
(`~/workspace/coast-manual-test/GOOD-BAD-UGLY.md`, spec item 11). Coast
wrote tailored packs for jobs whose forms held hard eligibility
questions — work authorisation, sponsorship, graduation windows — and
met them only at fill time, after the fit, the resume and the answers
were written. Nothing compared a form's questions with the student's
stored facts in between, so effort went to applications the student
could never complete, and a conflict could be answered inconsistently
under time pressure in the sitting.

**The screen.** A form's questions are screened against the student's
stored facts when they are registered (`careers_form.read`,
`careers_form.take_read` — the record kept on the job, migration 0165,
`job_leads.knockout`), and again wherever a pack would be written or
handed over: `submit_job_fit`, `_submit` for a `tailored_resume` or
`application_answers` item, and `get_application`. The gates always
recompute from the questions and facts as they now stand; the stored
record is the record, never the authority, so a screen can never go
silently stale. An unread form does not screen: the fill flow reads it
in the sitting, and registration runs the screen then.

**Three tiers.** A question **blocks** only where all three hold: its
words state a requirement in one of a small set of explicit shapes
(patterns over the question's plain words, per category — the sorter
and the deadline extractor's discipline, no model); the student's fact
for it is stored and unambiguous; and the two clearly conflict. While a
block stands, no pack artefact is written for the job and no pack is
handed over; the refusal names each conflict — the question, the
requirement as written, the stored fact. A question the screen can
place in a category but cannot settle — looser wording (a named class
year, a sponsorship question that does not state the employer's
policy), or no fact held — **flags**: writing proceeds, and the pack
carries the question quoted in `needs_student_eyes`. Otherwise the
pack's `prescan` records **clear**, with the categories and the
question count checked: a screen that ran is an auditable result, not
an absence. A missing fact is never guessed into a resolution, in
either direction.

**Facts, and the two gaps.** The screen reads what Coast already
holds: the standard answers (`preferences.careers_answers` —
authorised, sponsorship, relocate, city, state, graduation) and the
search (`preferences.careers_profile` — graduating). Graduation counts
as a fact only where the two stores agree on the year. Coast holds **no
citizenship or clearance fact** anywhere — the standard answers hold
none by design — so citizenship and clearance questions can only flag,
never block, and citizenship is never read off the work-authorisation
answer. It likewise holds school and degree as form answers, not an
**enrolment fact**, so enrolment questions flag too. If either fact is
ever stored, its category can block by the same rule; until then the
flag, with the gap as its reason, is the honest tier.

**The override.** A block is the student's to lift, per job, through
`careers_knockout_override` — the `careers_form_answer` pattern: a
student decision their agent relays on their explicit say-so, validated
against the closed set Coast itself computed (each `q` must name a
conflict the screen now stands on), and kept on the job with the
conflict it overrode. The pack shows the override from then on; a new
or changed conflict is not covered by it and blocks again. An agent
cannot override a flag (it is not a block) and cannot invent a conflict
to override.

**Not screened.** The posting's own words, and the fit's judgement of
them, are untouched — the screen reads the form's questions only. The
week's packs (`get_application` with `week`) are unchanged, as in the
artefact slice: that path is admin-dark, and the single-lead hand-out
is where a fill begins. Statement counts: the gates ride statements the
submit paths already make or add one combined read of the lead and the
preferences on paths no ceiling pins; `careers_form_answer`,
`submit_draft` on a coursework item and the Careers page keep their
exact counts, and test_perf passes unedited.
