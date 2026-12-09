---
title: Jev scores job postings on the server, and Haiku stands behind it
date: 2026-10-01
status: accepted
owner: Ari
---

Ari, 2026-10-01, after asking how Jev could be used because it "is very
cheap and quick/efficient at doing this": "write the decision approving jev
as the scorer".

Jev is TypeSafe's decision model, in early access since 2026-09-15. It is
handed text and typed questions and returns structured answers with
probabilities. It does not write, browse, sign in or fetch. List price
$0.042 per million input tokens, output free; the speed and cost multiples
are the vendor's own.

**The decision.**

1. **Jev is the scorer for the Careers tab, called from Coast's server on
   Coast's key.** It answers typed questions and nothing else.
2. **It makes two cuts and one check.**
   - On the lead alone (title, company, place): internship or full-time,
     in the student's field, a place they accept, a duplicate.
   - On the full posting against the student's resume: graduation year,
     work authorisation and sponsorship, a GPA floor, skills asked for and
     missing, whether the posting is still open, and a fit score.
   - On the resume: a fixed checklist, pass or fail per item.
3. **Only what passes moves on.** A lead that fails the first cut is not
   fetched. A posting under the fit line is not written for. This keeps the
   postings a student's agent opens to a few a day and the writing to the
   jobs worth applying to.
4. **The scorer is one function with a validated pydantic result**, and
   Haiku 4.5 sits behind the same function. Coast can change vendor, or
   lose Jev's early access, without touching the callers.
5. **Jev never decides for the student.** A score orders and hides; the
   student can open what was hidden and apply anyway.
6. **It gets the text it scores and no more.** The resume and the posting,
   with no Canvas data, no coursework and no account identifiers beyond what
   the resume itself carries.

**Before any student's resume is sent.**

- **The test.** Ari labels fifty postings by hand; Jev and Haiku score the
  same fifty. Jev stays the scorer if it agrees with Ari at least as often
  as Haiku does. If it does not, Haiku is the scorer and this decision is
  superseded.
- **The terms.** The privacy terms name TypeSafe as a processor of resume
  and posting text. Until that line is live, only Ari's own resume goes to
  Jev.
- **The docs.** Nobody here has read Jev's developer documentation or
  called it. How questions are sent and what comes back is confirmed from
  those docs before a plan is written.

**What it costs.** A second vendor holding student data, two weeks into
early access, with prices and limits that can change. At about 3,000 input
tokens a posting a score is about $0.0001, so 300 leads a month is about
four cents a student; that is arithmetic on the list price, not a
measurement. A wrong score hides a job the student wanted, which is why the
hidden ones stay reachable.

**Supersedes** the Jev paragraph under "What is not decided" in Coast gets a
Careers tab, and the student presses Submit (2026-10-01): Jev is now
approved as the scorer, on the conditions above. It is a second inference
Coast pays for, after Syllabus extraction runs on the server on Ari's key
(2026-09-07), which called itself the one. Who writes the critique, the
tailored resume and the answers is still not decided. Nothing is built.
