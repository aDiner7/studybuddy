---
title: "Homework that carries mathematics is drafted in LaTeX and compiled to PDF locally; Overleaf is optional and manual"
date: 2026-09-07
status: accepted
owner: Ari
---

Ari asked whether math homework should go through Overleaf instead of
Google Docs or Word. Yes to the format, no to the site.

**The problem.** Every draft is uploaded as a Google Doc through Drive's
HTML importer (`draft_html` in `homework.py`). That importer has no
equation support and the Docs API has no equation element, so a
derivation arrives as flat text like `x^2/(2a)`. For an essay that is
fine. For a problem set it is the worst of both worlds: unreadable, and
every equation still has to be retyped by hand. Word is no better from
here: `python-docx` cannot write native equations either.

**Decision.** When an assignment carries mathematics, the drafting session
writes the work as a LaTeX document, `<brief stem>.tex` beside the brief,
the way a spreadsheet assignment writes `<stem>.xlsx`. `upload_drafts.py`
compiles it to PDF with a local engine and uploads the PDF and the `.tex`
beside the Doc. The PDF is the submission, except where Canvas lists `tex`
and not `pdf`, in which case the source is and the brief says so. The Doc
keeps the approach and the "check these before submitting" notes, as it
does for a workbook.

"Carries mathematics" is decided per assignment, not per course, by
`wants_latex()`: the assignment must be handed in as a file that can be a
PDF (an upload with PDF or TeX among its accepted extensions, or with no
extension list at all), and either the course is a quantitative one by its
code prefix (MAT, PHY, STA, CHE, and their long forms) or the prompt reads
as mathematical -- it asks to solve, compute, derive or prove, or carries
equation symbols. The hint in the brief is advice to the drafter, not a
gate: a session that judges a prose assignment to want LaTeX may still
write a `.tex`, and the upload step compiles whatever `.tex` it finds. A
text-entry-only assignment never gets the hint, because a PDF cannot be
pasted into a text box.

**The engine is Tectonic**, not TeX Live. It is one binary
(`brew install tectonic`), fetches packages on first use, and needs no
2 GB distribution. ONBOARD gains one line. When the binary is missing the
upload step says so and uploads the Doc and the `.tex` without a PDF
rather than failing the sweep; the student pastes the `.tex` into Overleaf.

**Why not Overleaf as the integration.** Overleaf is an editor for humans,
not a service: it has no public API for creating or writing projects, and
its git bridge is a paid, per-project feature. Wiring it in would mean
browser automation for something that is, underneath, a text file the
agent already writes natively. A student who wants to edit visually opens
Overleaf and pastes the `.tex`. That is the whole Overleaf integration.

**Costs and caveats.**
- Payoff this semester is one course: of Ari's five, only PHY-1021 carries
  equations. The roommate trial is where a calculus or statistics student
  shows whether this is common.
- A typeset PDF looks more polished than most handwritten or Word
  submissions. In a CHECK course that runs detection this is a signal. The
  AI-policy quote at the top of the brief applies to this path unchanged.
- Pandoc could turn LaTeX math into a `.docx` with native Word equations,
  which would keep the edit-in-Docs habit. Whether Drive preserves Word
  equations on import is a live-web question for the research session; if
  it does, that becomes a second output beside the PDF, not a replacement.
