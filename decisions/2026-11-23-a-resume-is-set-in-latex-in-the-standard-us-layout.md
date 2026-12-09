---
title: "A resume is set in LaTeX, in the layout US software employers expect"
date: 2026-11-23
status: accepted
owner: Ari
---

# A resume is set in LaTeX, in the layout US software employers expect

Supersedes two things. First, the layout clause of 2026-10-01 ("the agent writes the accepted resume in LaTeX"
in Coast's own layout, `resume_tex.py`): the layout is no longer Coast's own. Second, how a tailored resume is
set (2026-10-15, the one-page check in `tools._submit`): it was the study-file PDF that notes and homework use,
with blue headings and the line "Coast draft ... May carry an AI watermark" over the student's name. Ari,
2026-11-23: "the resume coast careers makes it shit. look at usa industry standard cs resumes. and it should
make it in latex."

## What is decided

1. **One template for both resumes.** The tailored resume (one a job) and the rewrite (the student's own, with
   the edits they took) are both set by `resume_tex.latex()` and compiled by Tectonic.
2. **The layout follows Jake Gutierrez's resume template** (MIT, after sb2nov/resume), the one most US CS
   students use: letter paper, 11pt, half-inch margins, the name in small capitals, ruled sections in the order
   Education, Experience, Projects, Technical Skills, each role as two rows (title and dates, then employer and
   place), tight bullets. It is rebuilt on `geometry`, `fontspec` and `enumitem`, not copied: Jake's preamble is
   pdfTeX's (`glyphtounicode`, `titlesec`), Tectonic is XeTeX, and the 2026-10-01 finding stands that Latin
   Modern with ligatures and kerning off is what an employer's system reads whole.
3. **The agent still writes Markdown, never LaTeX.** Coast escapes every character and sets the words. The
   Markdown gained a second row under a `###` line and a three-part project line; a resume written the old way
   (`### What, where | when`) is still set.
4. **A resume carries no line of Coast's.** The "Coast draft" line is gone from a tailored resume's PDF and Word
   file. Notes and homework keep theirs.
5. **The student gets the PDF** (and the Word file as before), not the `.tex`: Ari's call.
6. **The briefs say what a good resume is, and never ask for a number.** No summary or objective, bullets that
   open with a past-tense verb and end on a result. Figures still come only from the lines the student ticked
   (2026-10-01); a brief that said "quantify" would ask the agent to invent them.

## What it costs

- A tailored resume's submit now compiles LaTeX (about a third of a second here) before the store, with no
  database connection held, in one of the two compile slots, waiting five seconds for one. No free slot or a
  failed compile refuses the submit ("submit it again in a minute") and stores nothing: unchecked is not one
  page (Codex, pass 1). So does an engine with no sandbox to run it in (pass 2). A machine with no engine at
  all, which the server is not, checks the page count in the older layout. A revision, from the site's editor
  or the agent's revise, is held to one page the same way, on either kind of machine (passes 2 and 3). A download that cannot be compiled is refused ("try again in a minute, or take the Word file")
  and nothing is kept: the older layout is never put in its place.
- The image warms one more document, `docker/warm-resume.tex`, a resume the module itself set; a test holds the
  file and the template together. A confined compile has no network, so a template change that is not warmed
  compiles nowhere on the server.
- A tailored item's brief now carries `layout: latex`. Only a resume written to such a brief is set by the
  template; one written to an older brief (free-form Markdown, links and all) is checked and downloaded as it
  always was, "Coast draft" line included, and is not restaged for this.

## What is not done

- **One parse and one reading.** `resume_tex.rows()` reads the Markdown once and `resume_tex.printed()` says
  what a row's words print as; the template and the checker that refuses unconfirmed names
  (`careers.check_facts`) both work from those. Three passes of Codex each found a way past a checker that read
  one thing while the page showed another (a sentence-opening word taken for a verb on an employer row, a line
  break the template drops, a label standing as an employer, a figure inside a link's address, a name split by
  bold or by a zero-width space), so Ari chose the structural fix over a fourth patch. For a resume the
  template sets: every check reads the printed text; a character that prints as nothing is dropped before
  both; on a role's rows (`###` and the row under it) every capitalised word is the student's own or a date's
  word, a section's name included ("Research" is no employer); the job applied for is named nowhere, in any
  case, since such a resume has no objective line; and the standard skills labels (Languages, Frameworks,
  Developer Tools, Libraries) pass only as a bold label opening a line under a section named for skills. A
  resume written to an older brief is still read line by line, as it was. The check remains a spot check that
  reads words, not meaning: it does not catch an invented employer written in lower case that the posting does
  not name.
- **One policy for a character (pass 4).** Before the template sets a word and before anything reads it:
  what prints as nothing (a control, a zero-width or combining mark left after composing, a filler) is
  dropped; a space of any width is a space; and a character the fonts have no letter for, which XeTeX would
  print as a silent gap, is a visible `?`. What is kept is Latin up to U+017F less five letters the fonts
  lack, and nine marks; a test compiles every kept character in each of the template's fonts and reads it back.
  A letter of another alphabet therefore shows as `?` on the page, and the read-back names its line.
- **The company applied to (pass 4)** is refused before any other reading: capitalised anywhere, and in any
  case on a role's rows, even when its name is a word a resume's headings use ("Research"). In lower case in a
  bullet it is a word ("built models at scale" when applying to Scale).
- **The read-back** of a template-set resume looks for the template's own rows, not a second parse (pass 4).
- **A rewrite's brief carries `layout: latex` too.** One staged before today asked for free Markdown and is
  checked as it was; it is still set by the template, as rewrites always were.
- The two-page refusal and the read-back of a tailored resume need Tectonic, so their tests skip on a machine
  without it, where they used to run. The Docker build is the first proof of the warm line on the image's own
  Tectonic (0.17.0).
- The live look in Claude is owed until Ari says yes in a session.
