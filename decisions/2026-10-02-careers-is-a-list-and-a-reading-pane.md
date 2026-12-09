---
title: Careers is a list and a reading pane
date: 2026-10-02
status: accepted
owner: Ari
---

# Careers is a list and a reading pane

Adds to [Coast gets a Careers tab, and the student submits](2026-10-01-coast-gets-a-careers-tab-and-the-student-submits.md), on how the page is drawn only. It is DESIGN.md's one exception to "a thing opens in place".

**Context.** `/careers` was a page outside the dashboard: a back link, ten headings of one weight down one column, a job as six lines and two forms, its state said in a sentence, and the search and resume the jobs depend on under the jobs they gate. On 2026-10-01 Ari said it was hard to use and did not look like the other pages. Three mock-ups were drawn (`design/careers/`: tabs, one page, a list and a pane); Ari picked the third, and on 2026-10-02 chose to keep the set-up under the jobs.

**Decision.**

1. **Its own address, in the dashboard's frame.** `/careers` keeps its route, its admin gate and `no-store`, and wears the rail as links (`dashboard.shell`), Careers the current row. It is not a tab in the dashboard's document: that would run its queries on every dashboard load. The frame costs the page one query, 5 to 6; the dashboard's count does not move. That rail has no badge, no Ask and no Feedback.
2. **A job is a row with its state in a few words**: Ready to send, `<agent>` is writing, Needs you, Check this, Not sorted yet, Fits your resume, Fits your search, New, Sent `<day>`. Rows are grouped by what the student does next (To send, In the works, Worth a look, Sent) and keep the sorter's order within a group. Hidden jobs are a fold of rows that open in place.
3. **Everything about a job is a pane beside the list**, Today's sheet: why, the resume and the answers, the fill control, the Sent mark, where it came from, the verdict. The row and its pane are one element and the row is a link to the job's own fragment, so the stylesheet shows the pane the address names (`:target`): no script, no page load, and a save returns to the job it was made on. With none named, a screen from 1100px shows the first job; a narrower one shows the list, and a picked job takes the screen with a way back.
4. **The set-up is one sheet of four folds under the jobs**: Your search, Your resume, Your standard answers, Your alerts. Each is its heading over a line of where it stands, with what waits on the student in brass; open when it has nothing yet or was just saved. A line above the jobs says the same in brief and leads to the sheet. Under the jobs, because a job's own sentences say "below".
5. **What Careers does, the switch and the owner's labelled count are one line at the foot.** The count is drawn for an admin only.
6. **The sentences on the page did not change**: what an agent is told, what Coast never does, the facts rule. Only where they sit.

**Why a pane here and nowhere else.** A lecture's notes or a week's summary is read once and closed, so it opens in place. A job is compared with the one above it and acted on in steps over days; the list has to stay in view while one is open.

**Cost.** Every job's pane is in the page: 1.6 KB a job measured on a seeded page of four (more for a job whose documents are written), so 300 to 400 KB at the 200 the page shows. Acceptable while Careers is admin-only; to be looked at again before it opens to students. "‹ Jobs" on a phone returns to the top of the list, not to where the student was.

**Checked.** Chrome at laptop and phone width, dark and light; Safari at laptop width (Ari, 2026-10-02). Safari on a phone is not checked.

**Out.** No route, form field, tool, migration, scorer or brief changed. Careers stays admin-only. The phone's bar gets no sixth icon: Careers is in the menu.
