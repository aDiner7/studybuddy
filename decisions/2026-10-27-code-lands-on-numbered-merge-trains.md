---
title: Code lands on numbered merge trains, tested in 32 cloud shards and reviewed once
date: 2026-10-27
status: accepted
owner: Ari
---

# Code lands on numbered merge trains, tested in 32 cloud shards and reviewed once

Supersedes, in [Each session works on its own branch and lands by pull request](2026-10-02-each-session-works-on-a-branch-and-lands-by-pull-request.md), the points on who merges, one merge at a time, how it merges (`--rebase`) and the full suite after the merge; and [The post-merge suite runs in its own checkout](2026-10-02-the-post-merge-suite-runs-in-its-own-checkout.md). Its other points stand: one session, one branch, one worktree; the `pre-push` hook that refuses master; nothing deploys on a merge. The Codex "safe to ship" per PR is no longer a landing gate.

**Context.** Changes were landing one PR at a time, each on its own tests and a Codex pass, with the full suite (about ten minutes, run locally) after every merge. With several sessions finishing work in an evening, the queue was the bottleneck: each merge waited for the one before it, and a Codex pass owed held a PR open for days. Ari, 2026-10-27: land many changes at once by merge train, tested by 32 Claude Code cloud sessions in parallel, and make it the standard. Train 2 was the trial (below).

**Decision.**

- **Nothing reaches master except on a train.** A train is a branch `train/N`, numbered with whole numbers only (no 12b: an urgent fix rides the next number). Its member list is fixed when it opens; a late change waits for N+1, which opens the moment N is cut. First come, first served: any change that is ready rides the next open train.
- **A member arrives proven.** Its author has run the tests that touch its files. A member that is not ready or has a design problem is dropped by a removal commit; the train never waits for one change.
- **Folding.** Members are merged into the tip one at a time with `git merge --no-ff`, never rebased. Simple conflicts are resolved on the tip by the session running the train (migration numbers renumbered so there is one head, both sides of an index kept); a conflict that changes what a member means goes back to its author.
- **The guard set runs after every fold.** `compileall` of `src`; one Alembic head and no duplicate revision; `tests/server/test_perf.py`; and the member's own test files. A red guard is fixed on the spot, before the next fold.
- **The cut.** When every member is in and the guards are green, the train is frozen at one commit. That commit and its test lists are pushed together in one `git push --atomic`: `train/N` and the branch `ci/shards`, whose `ci-shard-lists/CURRENT.md` names the train, the head sha, the master sha it was cut from and the list directory. Only then do the shards and the reviewer start.
- **32 shards, one cloud session each, started together.** `ci-shard-lists/make_shards.py` packs every `tests/**/test_*.py` into 32 lists by weight and refuses if a file is in none or two. Each shard runs `ci-shard-lists/run_shard.sh NN base` (master, the control) and then `NN head` (the train), per `ci-shard-lists/SHARD-PROMPT.md`, and pushes `results/TRAINN-SHARD-NN.md` to `ci/results/trainN-shard-NN`. A shard reports the sha it ran, its list and the list's hash. A listed file that is missing, a head that is not the sha `CURRENT.md` names, or no Postgres 16 stops the shard loudly. A failure on the head is `NEW` if it passed on master and `same as main` if it failed there too; only `NEW` blocks.
- **Shards run as a non-root user.** The cloud container runs as root and `initdb` refuses root, so every Postgres test errors at setup on both sides and would read as `same as main` while testing nothing. Train 2's shards found this and reran unprivileged; the brief says so from train 3.
- **One review per train, by a Claude cloud session, on the exact cut.** Ari, 2026-10-27: the whole-train reviewer is a Claude cloud session, not Codex. It reads the whole diff from the master sha to the cut while the shards run and pushes `results/TRAINN-REVIEW.md` with `VERDICT: PASS` or `FAIL` and the sha. Only a blocker makes it FAIL. A PASS covers that sha alone; any new commit voids it.
- **Fix passes.** A red `NEW` or a FAIL starts a fix at once, without waiting for the other shards. Each fix is proven on the current train commit by every test file that touches what it changed. All fixes go into one new commit, pushed with its updated `CURRENT.md`; then only the red shards, the shards `ci-shard-lists/trainN/MAP.md` names for the changed modules, and a review of the difference rerun. Never a full 32 on a fix commit.
- **Landing.** The train lands when every shard is green on one sha, the review has a PASS on that same sha, and any member that is Ari's call (a design decision) has his yes on it. Ari, 2026-10-27: the agent presses merge otherwise. It lands by a pull request from `train/N` merged with a merge commit (`gh pr merge --merge`), never a rebase or a squash, so the tree that lands is the tree tested. If master moved during testing, master is merged into the train (not rebased onto), which is a fix commit with its own mapped reruns.
- **The shards are the suite.** A train whose landed tree is its tested tree needs no second full run on master; the shard results are recorded on the train's PR.
- **Deploy and live check.** Merged is not deployed and deployed is not live. After the merge, `fly deploy` from a detached `origin/master` worktree as before, then a probe of the live product's main paths with each one's response time posted. A reading of zero is a red, not a pass. Tasks the train closes are closed by hand after the live check is green.
- **Fix forward.** Never rebase or force-push a train branch. A member that is not ready leaves by a removal commit. No test is skipped, loosened or excused to get green. A deploy that goes wrong is fixed by the next train; master is reverted only if Ari says so.

**Evidence: train 2.** PRs 373, 372, 371 and 364, folded onto master `4b0fa8f` and cut at `88a8eb0`. Three folds had conflicts, all resolved on the tip: the `DECISIONS.md` index, the Careers page in `careers.py`, a Muse test beside the accounts test, and two migrations (0152 chained after 0151; #364's `0149_people_joined` renumbered 0153 because master already had a 0149). The guards were green after every fold (111, 712, 171 and 117 tests). All 32 shards reported with no `NEW` failure. The same-as-main reds were 17 tests, among them `test_dashboard`, `test_mermaid_labels` and a headless-Chrome diagram test, each failing identically on master, most from the cloud's missing `data/` or browser. The review returned PASS on `88a8eb0` with no blocker and three should-fixes, which ride train 3. Each shard's test run took between 6 and 240 seconds, plus setup; the review and the first shards came back within about twenty minutes, the last within about forty. It landed as PR 380, merge commit `60f9331`, whose tree is the cut's tree; deployed as Fly v603; the live probe answered every path as expected, each median under half a second.

**Cost.**

- 33 cloud sessions per first cut, and a few per fix pass, on Ari's plan.
- A cloud session cannot report back to the session running the train; results are read from the pushed result branches, so the train session must fetch rather than be told.
- The shard lists are weighted by test count (server tests counted three times), not by measured seconds, until a junit timing of a full run exists; slices are uneven (6 to 240 seconds).
- Tests that need `data/` or a browser fail on both sides in the cloud and stay labelled `same as main`, so they protect nothing on a train. They are the ones to make self-contained.
- Reviewing the whole train instead of each PR gives up a Codex pass per change. The trade is one reader who sees how the members interact.
- A member's design is no longer checked at its own merge; its author's tests and the whole-train review are what catch it.

**Not decided here.** Moving the shard tooling from the `ci/shards` branch into the tracked tree, and a junit timing run to balance the shards.
