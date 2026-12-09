---
title: A fit answer from the page goes through coast_write
date: 2026-10-03
status: accepted
owner: Ari
---

Amends [Careers drafts are written at the student's press in Claude](2026-10-03-careers-drafts-are-written-at-the-press-in-claude.md),
whose cost line said a page published before it must be republished once. That is no longer so. Ari,
2026-10-03: "can we change this so i dont have to do this".

**Decision.** The page files a `job_fit` answer through `coast_write` `job_fit`, which runs submit_job_fit.
Every published page may call `coast_write`, whenever it was published. The run kit names the door
(`write.door`), and the page uses it in place of the tool. A page's capabilities are fixed when it is
published, so a new tool the page calls goes behind a door in the same way (`tools.PAGE_DOORS`).

**Unchanged.** The answer, its checks and what it stages are submit_job_fit's own. An agent in the chat
still calls submit_job_fit; the door is for the page.
