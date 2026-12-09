---
title: Careers verifies the artefact and the fill
date: 2026-11-08
status: accepted
owner: Ari
---

Source: the manual Coast test Ari directed on 2026-11-08
(`~/workspace/coast-manual-test/GOOD-BAD-UGLY.md`, spec item 7). Three
incidents: an application was submitted with Coast's homepage HTML saved
as a .pdf for its resume, through a path that checked nothing about the
file; a fill `report_fill` accepted was found days later to have never
persisted on the form; and six written, unsent packs fell out of the
jobs list without a word.

**Diagnosis.** The pack's resume is a file Coast itself renders from the
pack's stored words and serves at `/work/<id>.pdf`; nothing anywhere
checked those bytes — not when the pack was handed over, not when the
fill was reported — and the agent's download of them (a redirect to the
site's front page, saved under a .pdf name) was indistinguishable from
the real file everywhere downstream. The read-back of 2026-11-03 checks
the questions Coast holds exactly, but its disagreements were advisory:
the week's `_filled` never read the check, so a fill that had failed its
own read-back still counted as filled. And the packs did not age out
through the prune — that path has spared written packs all along
(`_NOT_KEPT`) — they fell out of the *listing*: `careers.load` reads the
newest 200 leads (`SHOWN`), and a written job older than that line
vanished from the jobs list and the page while it still existed.
Submissions were already versioned rows; the pack just never said which
version it carried, and offered no way to name an earlier one.

**The artefact is verified where Coast can see it.** Coast cannot see
the browser's file input or the agent's disk; it can see, exactly, the
file it serves. `careers_verify.artefact` builds those very bytes and
checks them — a real PDF (header, parses), a resume's page count, and a
text layer whose words are the pack's resume by count. `get_application`
runs it before handing a pack over and names the file in the pack
(`resume.file`: sha256, size, pages); a file that fails is not handed
over. The words are only compared when the pack holds enough of them to
compare (twenty); below that the hash alone binds, and `artefact` says
whether the words were checked. `report_fill` gains `attachment` — the sha256 and size of the file
the agent attached: the handler compares them with Coast's own file and
refuses the report, keeping nothing, when they differ. A report that
says the resume is attached but names no file is kept, with the check
marked `unverified`, and does not count as a fill.

**A checked fill that failed is not a fill.** The read-back's answer
gains a structured `mismatches` list (question, label, code) beside its
codes, and both the stored and the returned check gain a `verified`
verdict: false when the read-back disagreed or reached needs-review,
false when answers Coast holds exactly were owed and no read-back came,
false when a claimed attachment did not verify, and true where Coast
holds nothing exact to check — there the agent's word stands, as the
2026-11-03 decision has it, and the wording never claims the form
itself was verified. `careers_mcp._filled` reads the verdict; a fill
kept before verdicts existed has none and stands as it did. A question
the pack leaves blank is never a mismatch: `_expected` holds no blank
answer, so it is unchecked, not differed.

**Written packs are versioned in the open and exempt from the window.**
The pack says the version of each writing it carries (`resume.version`,
`answers_version`), and `get_application` with `history` returns every
version of both, each retrievable at its own `/work/<id>.pdf`. When
`load`'s window is full, written applications beyond it are loaded too
and marked on their pack (`kept_past_window`); the jobs list shows them
with a warning and states how many older listings the window did cut.
Under the window nothing extra is read, so the page's pinned query
count does not move. No migration: versions, the fill's jsonb and the
pack's jsonb already hold everything this needs.
