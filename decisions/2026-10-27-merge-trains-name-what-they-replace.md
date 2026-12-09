---
title: Merge trains name every rule they replace, and say how the shards are weighed
date: 2026-10-27
status: accepted
owner: Ari
---

# Merge trains name every rule they replace, and say how the shards are weighed

Amends [Code lands on numbered merge trains, tested in 32 cloud shards and reviewed once](2026-10-27-code-lands-on-numbered-merge-trains.md), whose substance stands. Its whole-train review on train 3 (`results/TRAIN3-REVIEW.md` on `ci/results/train3-review`, PASS on `14724dd`) found three accepted lines it overrides without naming them, and a description of the shard tooling that the tooling does not match.

**Also superseded.** Besides the points that decision names:

- In [The live-render tests are deleted](2026-10-10-the-live-render-tests-are-deleted.md), "After a merge the whole suite runs, `pytest -q`, in its own linked checkout". The deletion of `tests/test_live_render.py` stands.
- In [Actions run once a change and nothing deploys from them](2026-10-02-actions-run-once-a-change-and-nothing-deploys-from-them.md), "after the full suite is green on the merged commit". The deploy follows a landed train instead. Nothing deploys from Actions still stands.
- In [Greptile reviews only the big pull requests](2026-10-02-greptile-reviews-only-the-big-pull-requests.md), "the tests the change touches and Codex's 'safe to ship'" as what a merge waits on. Greptile stays a second opinion.

**A red master does not deploy, read for trains.** The 2026-10-02 pull-request decision's rule becomes: a train with a `NEW` failure on any shard, or without a PASS on its exact sha, does not land, and nothing deploys that has not landed. Master is only ever a landed train, so it is never red by a merge.

**Codex is advisory.** A Codex review of one change is still welcome before it joins a train, and CLAUDE.md's description of the agent's role keeps it. It is not a landing gate: the whole-train review is.

**How the shards are weighed.** `ci-shard-lists/make_shards.py` balances 32 lists by the seconds in a junit file (`make_shards.py <junit.xml> <out_dir> [N]`); it needs one and refuses to pack a file twice or not at all. No timed full run exists yet, so trains 2, 3 and 4 were packed from a junit-shaped file that `ci-shard-lists/weights_from_counts.py` writes from `pytest --collect-only`: each file's collected test count, server tests counted three times. A real timing run, when one is made, replaces that file and nothing else changes. This corrects the first decision's Cost and Not-decided lines, which said the lists were weighted by count without naming the step that does it.

**Cost.** None beyond the text; the tool is a page of Python on `ci/shards`.
