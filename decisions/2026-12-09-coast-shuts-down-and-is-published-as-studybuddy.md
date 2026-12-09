---
title: "Hosted Coast shuts down; its source is published as StudyBuddy (Canvas MCP)"
date: 2026-12-09
status: accepted
owner: Ari
---

Source: Ari, 2026-12-08 and 2026-12-09, in session. He wanted
`usecoast.app` free for something else, and once there is no landing page,
there is no hosted product left to keep.

**Supersedes** CLAUDE.md locked decision 2 and
`2026-09-07-coast-is-hosted-and-the-student-keeps-only-the-connector.md`:
Coast is no longer a hosted product. **Amends**
`2026-12-01-coast-source-is-public.md`, whose clauses still hold except
where this entry changes the name, the repository and the reason. Its AGPL-3.0 clause and its line
"the moat is the running service" lapse, because there will be no
service.

**What is decided.**

1. **The service ends.** The landing page goes, the Fly app
   `coast-school` is destroyed along with its database, and `usecoast.app`
   is released for Ari to reuse. Ari runs the destructive steps himself.
2. **Students' data goes to their own Google Drive first.** Each student is
   given notice about two weeks before the shutdown. A student who connected
   Google gets their export written to their Drive; anyone else gets their
   `/settings/export` download. How this is done is planned separately, and
   it runs on master while Fly is still up.
3. **The source is published as "StudyBuddy (Canvas MCP)"** in a new public
   repository, `aDiner7/studybuddy`, under the **MIT licence**, as the history-free
   snapshot that `scripts/export_public.py` makes. The private `aDiner7/coast`
   keeps its name and stays authoritative. The name is shared with several
   unrelated study apps. Ari accepted that, since the repository is a
   portfolio and a trust artifact, not a product people look up by name.
   **MIT replaces the AGPL-3.0 of 2026-12-01** (Ari, 2026-12-09). AGPL was
   chosen so that nobody could run a modified copy as a closed hosted rival to
   Coast; with no service left, that reason lapses. MIT is the licence a
   portfolio reader expects, and it leaves anyone free to reuse the code. One
   dependency, PyMuPDF, is AGPL itself, and the public README says so.
4. **Full rename, landed after the shutdown.** Packages, imports, settings,
   tool names, the extension and the text people see all move from Coast to
   StudyBuddy, on the branch `feat/studybuddy-rename`. The public snapshot
   is exported from that branch, so publishing does not wait. The branch
   joins master only after the service is gone, so current students see no
   rename during their notice. Not renamed: `decisions/` (append-only),
   `docs/` (history written as Coast, introduced by a "formerly Coast"
   line), and Ari's own setup (`~/projects/coast`, the
   brain, the memory folder, the brain's launchd agent). Migrations are
   renamed too: they define the database roles and the per-student setting
   (`coast_app`, `coast_owner`, `coast.student_id`) that the code names, and
   no database outlives the shutdown to have applied the old ones.
5. **Lecture recording comes after**, as an on-device recorder in the
   StudyBuddy extension that writes to the student's Drive. It gets its own
   decision when it is built.

**Not decided here.** The exact notice wording and shutdown date, and
whether the Chrome Web Store listing is removed or left unlisted. Both come
with the shutdown plan.
