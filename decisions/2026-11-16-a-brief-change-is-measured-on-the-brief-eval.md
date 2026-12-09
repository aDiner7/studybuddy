---
title: A brief change is measured on the brief eval, case by case
date: 2026-11-16
status: accepted
owner: Ari
---

## What changes

The notes eval of 2026-10-02 becomes the brief eval: `evals/notes/` moves to
`evals/briefs/`, and it covers three kinds of work, chapter notes, homework
drafts and mock exams. It builds on
`2026-10-02-a-writer-is-measured-on-the-notes-eval-on-the-max-plan.md`; that
decision's three rules stand (cost at accuracy no worse, three reps, the Max
plan and never an API key).

Ari, 2026-11-16, asked for the eval set from Greg Isenberg's list ("keep 50
real cases with the right answer, rerun them every time a new model drops")
and chose what it tests: **Coast's briefs**, not a model. Since 2026-11-11
Muse alone writes Coast's work, Coast does not pick the model, and Muse
cannot be called from a script. The words Coast adds to a brief are what
Coast controls.

1. **A case stores the brief as staging stored it, and today's words go on
   at run time.** `handed()` calls the connector's own `_as_handed` and
   `_fit` (the cut to `CLAUDE_BRIEF_CHARS`, which Muse is served), and for
   notes puts on `staging.NOTES_FORMAT`. The same cases run from two
   checkouts measure the two sets of words. Each row records a hash of the
   brief it was handed, so `compare` says in how many cases the words moved.
2. **What it cannot see.** A change to which files staging picks is not
   exercised: `stage_notes`, `stage_homework` and `stage_mock_exams` need
   live Canvas and the database. Nor does it say how Muse itself scores;
   the writer is a stand-in Claude model.
   Cases and results live in the main checkout whichever worktree runs
   (`home()`, or `COAST_EVAL_HOME`), so the two sides of a comparison meet.
3. **The writer is told what Muse is told.** A plain draft's brief gets no
   words at hand-out: `_as_handed` adds nothing to a `doc`, `tex` or
   `source` brief. What an agent is told about drafts is in Coast's
   instructions and the tool's description, so the stand-in writer is given
   both, word for word from the checkout: `mcp.instructions(False, True,
   "muse")`, which whoami hands Muse, and `REGISTRY[tool]`'s description
   (`writer_system`). Ari, 2026-11-16: "Yes, add them". A change to either
   is then a change the cases can show, for all three kinds; `run.json`
   pins their hash as `told`, and `compare` says whether it differs. The
   writer has no tools and no whoami, so it is told the run's other steps
   are done and that the goal is `maintain`; instructions about mail,
   Careers and the night are in front of it and have nothing to act on.
4. **A change is read case by case.** `compare --old A --new B`: a case
   holds a claim when most of its reps do, and a change fails when some kind
   has more cases that got worse than got better on *grounded* or *nothing
   made up*. A case with fewer than two reps on a side is not read and
   leaves the verdict incomplete. Means are printed and decide nothing: on
   2026-10-02 the reps disagreed in 10 of 21 cases.
5. **A model change is its own run**, on unchanged briefs, never mixed with
   a brief change. Writer `claude-sonnet-5` low with one retry, judge
   `claude-opus-5`; both answered under `claude -p` on 2026-11-16.
6. **Homework means a plain draft.** `doc`, `tex` and `source` briefs.
   A `project` needs a sandbox and a test report, and a `task: prep` set's
   questions live in another tool; both are left out.
7. **One mock exam per exam.** An exam is staged at three levels and again
   as material arrives; the newest staging per `exam_key` is the case.

## The cases (count on 2026-11-16, Ari's account, read-only)

| Kind | With a submission | Usable |
|---|---|---|
| Notes | 110 | 78 chapters; 25 are picked, no course more than a third |
| Homework drafts | 22 | 14 (7 stubs and 1 prep sheet left out) |
| Mock exams | 24 | 21 real, about 11 exams; confirmed only at export |

Drafts are mostly one writing class and half the mock exams are ECO, with
none for FYWR or PHY, so those two kinds say less about other subjects. The
set is not padded.

Cases and traces carry course material and stay untracked, under
`data/evals/briefs/` and `.claude/hillclimb/briefs/`. The October cases and
results under the `notes` paths are not comparable with the new set (the
harness, the judge's wording per kind and the case file all changed), so a
fresh baseline is needed before any change is read.

## What keeps a run honest (Codex passes 1 and 2, 2026-11-16)

- **No call unless the login is a subscription.** A shell set up for Bedrock,
  Vertex or Foundry is refused, a base URL of the caller is dropped, and before the first call
  `claude auth status` must show a claude.ai login served by Anthropic with
  a subscription. A Console login bills per token with no variable set.
- **A variant is one experiment.** `run.json` pins its cases, reps, writer,
  model, effort, judge, harness, the briefs' hash and, for the agent's
  baseline, the work's hash; a run that differs is refused, and one process
  holds a variant at a time.
- **`compare` reads only what was fully run.** Every case the new run pinned
  needs all its pinned reps on both sides; two variants with different
  judges or harnesses are not compared; a side served by two model
  snapshots is not read. A rep cut off before it was judged is
  not a finished rep: it is run again on resume and never votes. A case
  whose own material differs between the two runs (a re-export brought a
  new reading) is not read.
  A run that pinned only some of its kinds' cases (`--only`, `--limit`)
  cannot pass, only fail or stay incomplete, and `compare` prints how many
  it ran; a variant is not compared with itself (train 77 review).
- **Output goes only where git ignores it.** `.claude/hillclimb/` is ignored
  from this change on, and a run refuses to write where it is not.
- **`probe` has controls both ways** on the core claim and on the two
  deciding claims, per kind.

## Not decided here

- The judge's claims for drafts and mock exams are written
  (`KINDS` in `evals/briefs/run.py`) and not yet approved by Ari or probed
  on real cases. No model has been run on the new harness.
- The export has not been run for the two new kinds.
- Careers work and Muse's own output are not graded.

## Corrections after the first real export and probe (2026-11-16)

Appended, not rewritten; where this differs from the text above, this stands.

- **The set is 40 cases, not about 50.** The export matched the count (110
  notes, 22 drafts, 24 mock exams with work). `select` picked 25 notes, 11
  drafts (10 `doc`, 1 `tex`, all FYWR) and 4 mock exams. "14 usable drafts"
  was wrong: two ECO homeworks have almost no text in the brief, one
  assignment was staged twice, one has no submission. "About 11 exams" was
  wrong: there are 4, each staged at up to six levels. Ari, 2026-11-16, on
  one case per exam or one per level: "One per exam".
- **The judge's claims for drafts and mock exams are approved.** Ari,
  2026-11-16, shown them word for word: "Approve as written".
- **`probe` no longer asks the agent's own work to hold the deciding
  claims.** The first real probe failed on exactly that: real notes had one
  unsupported sentence and a real draft cited readings its brief never
  showed, and the judge's reasons were right. Real work must hold the core
  claim; the same work with an invention must fail both deciding claims;
  empty work must hold them, which is what still catches a judge that never
  grants grounding. A mock exam's invention is a question and its answer,
  since its claims are about the questions and the key.
- **Seen once:** judging a draft about a reading whose text is not in the
  brief, the judge checked the reading from its own knowledge. Homework
  scores on such briefs lean on that.
- No baseline has been run.

## Correction after the second real probe (2026-11-17)

Appended. The probe of train 80 failed on one control of fifteen: empty work
was asked to hold the deciding claims, and for a mock exam with the paper
and the key both cleared the judge said an exam with no questions is not
grounded. No single control is asked to hold a deciding claim any more.
Per kind, each deciding claim must be granted at least once, to the
agent's work or to empty work, which is enough to show the judge is not
always no; the invention must still fail both. The new mock-exam invention
(a question and its answer) failed both, as wanted. The same notes case,
same work and same brief, was judged not grounded twice and grounded once:
one judge call is noisy, and the probe is a smoke test, not a measurement.

## Baselines (2026-11-17)

Appended. The probe passed on master 40e000d (15 of 15 controls). The three
baselines then ran on the Max plan, writer `claude-sonnet-5` low with one
retry, judge `claude-opus-5`, three reps, every case complete:

| Kind | Variant | Cases | Grounded, by majority | Nothing made up, by majority |
|---|---|---|---|---|
| Notes | `v1` | 25 | 22 | 23 |
| Homework drafts | `baseline` | 11 | 10 | 11 |
| Mock exams | `v2` | 4 | 4 | 3 |

A variant name is pinned to its cases, so the three kinds are three
variants and a change is run as `v3` on, with `--kind`, against the variant
that holds its kind. Reps split on a deciding claim in 18 of the 40 cases.
Measured, a draft with its judging: about 29,000 tokens for homework, 87,000
for notes, 165,000 for a mock exam. `claude -p` failed to return structured
output about 5 times in 230 calls; `run` records it and a resume fills it.
