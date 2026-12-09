---
title: "Do my work runs on the page in the student's own Claude"
date: 2026-10-02
status: accepted
owner: Ari
---

# Do my work runs on the page in the student's own Claude

Ari, 2026-10-02: "why cant that button actually send claude the prompt via the mcp to do the work".

## Decision

- The connector cannot start Claude, but an artifact page can ask Claude to write
  (`sample`), on the student's own plan. On the Coast page in Claude, Do my work is a run
  button (`x-coast-in-claude`). The page drives the nightly agent's loop: `whoami`,
  `list_work`, then each item asked for and filed with its `submit_*` tool, then the
  school mail, then `report_run`. The site's own button is unchanged.
- Written on the page: notes, homework drafts, mock exams (`tools.ON_THE_PAGE`). Every
  other kind waits for the nightly agent.
- `coast_read` `run_kit` hands the page Coast's agent instructions and each submit tool's
  schema, so the page and the nightly agent work from one text.
- The mail check runs too (Ari). The page searches Gmail (`search_threads`, snippets,
  never a body) for the last day's mail from whoami's school domains, after a 14-day check
  that school mail reaches that Gmail at all; Claude turns it into `submit_mail_report`'s
  lines.
- An item left unwritten (too long for the 256 KB ask, refused, rate-limited) is never put
  in `skipped`, so it is offered again tonight. One too long is skipped by `list_work`'s
  size before it is opened, so it is not claimed.
- The whole queue per press, the default tier, agent-path switch only.

## Checked

A notes item written on Ari's account through `sample`: 17.6 s, Takeaway first, 9 quiz
questions that pass Coast's stand-alone check, a valid diagram. A mock harness ran the
loop: two written, one too long left, mail filed, `report_run` with the two.
