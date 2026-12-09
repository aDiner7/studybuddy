---
title: Coast's source is published as a scrubbed snapshot under AGPL-3.0
date: 2026-12-01
status: accepted
owner: Ari
---

Source: Ari, 2026-12-01, approving the open-source plan in session.

**Why.** Two reasons, both Ari's. Trust: students who decline Coast over
privacy ("what does it do with my Canvas?") can read the code that answers
it. Portfolio: a tested product with its whole decision log is the strongest
thing Ari can show an employer. Neither needs outside contributors, so the
public repository does not take them yet.

The code is not the moat. Decision 2026-09-07 (Coast is hosted, the student
keeps only the connector) puts the moat in the running service and its
students' data, neither of which is published.

**What is decided.**

1. **The private repository stays authoritative.** Work, trains, reviews and
   deploys happen there exactly as before. The public repository is a
   snapshot made from it by `scripts/export_public.py`, with no history:
   the private history carries real students' emails that a scrub of the
   tree cannot remove.
2. **Licence: AGPL-3.0.** Anyone who runs a modified Coast as a service must
   publish their changes. MIT would let a hosted clone stay closed.
3. **What is published:** `src/`, `tests/`, `extensions/`, `evals/`,
   `design/`, `docs/`, `decisions/` and the build files. The decision log is
   published whole, because the privacy choices are argued there.
4. **What is not:** `tasks/`, `results/`, `data/` (beyond its tracked
   README and calendar facts), `.claude/`, the brain's files (`RESOLVER.md`,
   `gbrain.yml`), `FEEDBACK.md` and `greptile.json`.
5. **Scrub rules, applied by the export and checked by it:** every real
   person's email address and name becomes a placeholder, with surnames
   swapped consistently so a fixture's name and address still agree
   (university office addresses and Coast's own stay); absolute paths under Ari's home
   become relative; real students' names in decisions and docs become
   roles. The export refuses to finish while any known name, address or
   path is left, and `gitleaks` must report nothing on the exported tree.
6. **Real people are replaced at the source too.** Ari, 2026-12-01: the
   names came from pasting real syllabi, Canvas pages and incidents into
   tests, comments and decisions, and the private repository should not
   hold them either. Every real instructor, student and teammate in
   tracked files was swapped for an invented one, the decision log
   included. That is the one sanctioned exception to "never edit an
   entry's substance": who an incident happened to is not its substance.
   From now on, test data and comments use invented people (CLAUDE.md,
   Conventions). The export keeps its inventory as a guard.
7. **The export never deletes or replaces anything.** It writes only to a
   folder that does not exist yet, and files that are not plain text ship
   only when their exact bytes are listed in `scripts/export_public_binaries.txt`.
8. **Nothing becomes public without Ari's yes**, given after he has seen
   the scrub report. The open deepsec findings of 2026-11-21 that are
   fixable in code are fixed and landed first.

**Not decided here.** Accepting outside contributions, a CONTRIBUTING
guide and issue triage. Those come back as a new decision if wanted.
