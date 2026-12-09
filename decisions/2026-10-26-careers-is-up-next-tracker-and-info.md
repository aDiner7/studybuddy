---
title: Careers is Up next, Tracker and Info
date: 2026-10-26
status: accepted
owner: Ari
---

Ari, 2026-10-26, on the focus queue of 2026-10-20: "its shit and terrible ui/ux", then on a first redesign: "still not
there needs to be easier to use, instead of set up it should say info, there should be a tracker tab to keep track of
what has gone out and status of everything etc needs to be more intuitive and simple", then: "can we combine to do and
jobs and think of a better heading". He approved the third mock-up.

An audit with Jakub Krehel's interface skills (better-interface and its six domain skills; report in
`00-inbox/2026-10-26-careers-interface-review.md`) found four blockers on the focus queue: on a laptop the queue and
the record shared a 255px scroller, so Approve and send sat past a scroll edge; the Found-to-Sent steps marked a job
waiting for approval as Approved, in colour alone; Right for you? Yes and No were 22px tall; and the head said "No job
emails read yet" above nine jobs.

**Decision.** Careers has three tabs.

- **Up next** (`/careers`): Ready to send (the jobs to approve or fill, the questions only the student can answer, and
  the messages written and waiting: LinkedIn, Gmail drafts, notes on quiet applications), New jobs (each with Apply
  and Skip on its row), Being written, and This week (three figures against the targets, the minutes left, and what
  the agent writes next, folded). Skipped and hidden jobs are one fold. Sent and closed jobs are Tracker's.
- **Tracker** (`/careers/tracker`): every application sent and every message sent, grouped Did it go?, Offer,
  Interview, Assessment, Replied, Waiting, Rejected, Stopped, with All / Applications / Messages. An application's
  record keeps its status select (the student's word wins), what came back, the people there and what the agent read
  about the company.
- **Info** (`/careers/info`, was Set-up): the search, the resume, the standard answers, the voice and the alerts, each
  a fold with its form; how Careers works and its switch. Every save comes back here.

Every job and message is a row that opens in place; nothing is a pane beside a list, and the page scrolls as any page
does. A state is a pill with a mark of its own. **Apply** is the old Yes: it keeps the label the sorter's test reads,
and asks for the job to be written (staging's `anyway`, at the press and every night after), so a job its check
doubted is written too. **Skip** is the old No: never written.

**Supersedes** the focus queue of 2026-10-20 (`2026-10-20-careers-is-a-focus-queue.md`: the pipeline bar, the steps,
the queue and record, J and K) and its tabs (`2026-10-20-careers-has-applications-people-and-companies-tabs.md`: the
three tabs are Tracker; their addresses forward there). Of 2026-10-19's one page it keeps that Careers and the Outbox
are one page; Set-up opening in the head is Info's tab now. The page in Claude has no tabs, so Info folds under it
there.

**Cost.** The People tab's list of people found and not yet written to is gone from the page (the agent still finds
them, and its messages to them come to Ready to send). Companies with no application are no longer listed. J and K are
gone.
