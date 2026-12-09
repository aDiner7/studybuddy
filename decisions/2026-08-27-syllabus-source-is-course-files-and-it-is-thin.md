---
title: "Syllabus source is course files, and it is thin"
date: 2026-08-27
status: accepted
owner: Ari
---


**Finding, live account:** `syllabus_body` is **empty on all 8 courses**. Canvas's
own syllabus field is unused at YU, so the source is always a course file.

Readable syllabus candidates, all 8 courses:

| course | source | chars |
|---|---|---|
| MAT-1412 | `Syllabus for MAT 1412.pdf` | 2,480 |
| COM-1320 | `26_01_20_00-course-intro.pdf` (intro deck, weak match) | 20,747 |
| the other 6 | none | — |

**Three design consequences, each from an observation:**

1. **The current-term syllabus is a `.docx`**, not a PDF. The original stub
   planned a pypdf-only path and would have missed the one course that matters.
   `.docx` is read as a zip via `word/document.xml` rather than by adding
   python-docx — that also keeps table cells, which is where grading
   breakdowns usually live.
2. **Canvas lists locked files rather than hiding them.** POL-1301's syllabus is
   `locked_for_user` with `url: ""` ("part of an unpublished module"), and
   handing that URL to requests raises `MissingSchema`. Locked and empty-URL
   files are excluded at selection, not at download.
3. **Intro decks are weak candidates.** COM-1310/COM-1320 have 49/34 lecture
   PDFs and no syllabus file, but the `00-course-intro` deck carries the grading
   breakdown. Ranked below a real syllabus, above nothing.

**Cost:** 6 of 8 courses yield no syllabus at all, so extracted policy will cover
a minority of the schedule. Combined with the sparse-gradebook finding above,
the tool's knowledge of the Jewish-studies courses is close to zero from Canvas
alone. Those may need manual entry, which is cheap and one-time.

**Not decided:** whether to fall back to OCR for scanned PDFs. `ScannedPdfError`
is raised explicitly rather than returning junk text; no scanned syllabus has
been encountered yet.
