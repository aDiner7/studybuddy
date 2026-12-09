---
title: Careers reads job boards and job alerts for every field, not only tech
date: 2026-10-19
status: accepted
owner: Ari
---

Ari, 2026-10-19: "fix the gap, so finn can accommodate all students and their desired career". Until now a
student's jobs came from two places. LinkedIn's alert emails work for any field. The watched boards did not:
983 companies on Greenhouse, Lever and Ashby, seeded from SimplifyJobs' list, which tracks software, data,
product, quant and hardware internships. Banks, insurers, health systems, consumer and industrial companies
mostly post on Workday, which Coast did not read.

**The decision.**

1. **Three more board vendors.** SmartRecruiters and Workable, at a fixed public host like the first three, and
   Workday, at the company's own `tenant.wdN.myworkdayjobs.com`. All are public JSON with no key. A Workday board
   is named `tenant.wdN.Site`, the three parts of its address, and is never guessed from a company's name: it is
   read only when the seed list names it or a found posting is on it. Workday's job search is a POST of a search
   to `/wday/cxs/<tenant>/<site>/jobs`; the getter sends a body there and nowhere else.
2. **Early-career searches, not whole boards.** A Workday board is read by Workday's own search for intern,
   summer, graduate, co-op and entry level, 20 a page (Workday answers nothing above 20), three pages a search.
   SmartRecruiters is read newest first, three pages of 100, then by the same searches when the board is bigger.
3. **A posting's words are asked for only when someone reads it.** SmartRecruiters and Workday list a job
   without its text, so the text is one more request per posting: the sweep asks only for new early-career
   postings, at most 60 a board a night, and never again for one it already keeps.
4. **The seed list is rebuilt from every vendor SimplifyJobs links to.** 2,347 boards: 1,170 Workday, 482
   Greenhouse, 334 Ashby, 165 Lever, 126 SmartRecruiters, 70 Workable. The Workday ones include 3M, Abbott,
   AllianceBernstein, Accenture, AB InBev, CSAA Insurance and Advocate Health. Only facts are kept, as before.
5. **A found posting teaches Coast its board.** When a student's agent files a posting on one of the six vendors
   (`submit_posting`), Coast records that company's board in `job_boards`, so the sweep reads it from then on
   for every student. A company already known to keep a board keeps it. This is how Workday boards beyond the
   seed list are found, for any field.
6. **More job alerts.** The agent reads the alert emails of Handshake, Indeed, Glassdoor, ZipRecruiter and
   Simplify beside LinkedIn's, named by domain in `careers.SENDERS`. Handshake matters most: it carries the
   student's own school's recruiting for every major. As with LinkedIn, only the job's line is kept, never the
   email; a link that is not LinkedIn's is dropped and the posting is found on the employer's site.
7. **The sweep's order changes each night.** 2,347 boards may not all fit in its 20 minutes; a nightly shuffle
   keeps the ones left unread from always being the same.

**Why.** Every student, whatever their field, should get the jobs they would find themselves, so the hours
Careers returns do not depend on the major. Workday and Handshake are where most non-tech internships are.

**What it costs.** More requests a night: a Workday board is up to 15 searches plus a request per new posting,
from one server to one vendor; Workday may slow or block it, and a board it refuses is skipped that night. The
parsers for the three new vendors were written from their documentation and from published examples, not
checked against a live board from the build machine, which could not reach them. The privacy policy now names
the five other senders. Job alerts from the new senders cost one more search in the student's own Gmail.
