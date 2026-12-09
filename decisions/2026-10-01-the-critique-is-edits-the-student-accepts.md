---
title: The critique is edits the student accepts, and the agent writes the accepted resume in LaTeX
date: 2026-10-01
status: accepted
owner: Ari
---

Ari, 2026-10-01, after reading the first critique his agent wrote: "can
coast run the agent to reproduce the new resume in LaTeX and PDF form? And
can the user accept which edits they want to be implemented?" Then, to the
plan and its three recommendations: "approved, start building slice 1".

Until now a resume critique was one document of advice the student acted on
by hand. This extends *The student's agent writes the Careers drafts* and
*A tailored resume takes its dates and figures only from ticked lines*
(both 2026-10-01); it replaces neither.

**The decision.**

1. **A critique is a list of separate edits.** The agent hands each in as
   the line as the resume has it, the line as it could be (or nothing, to
   remove it), and one sentence of why. An edit of a line the resume does
   not have is refused.
2. **What only the student knows is a blank.** Where a figure, a name or a
   date would help, the agent writes what is missing in square brackets and
   never the thing itself. The student fills the blank.
3. **The student takes or skips each edit** on the Careers page. An edit
   with an empty blank cannot be taken. Nothing is rewritten until they
   have chosen.
4. **The student's agent then writes the resume out again** from the
   resume, the edits taken and the blanks as filled, in a small Markdown.
   Coast refuses it if an edit taken is missing, if a line the student
   changed is still there, or if it states a figure or a name that is in
   none of the resume, the edits taken and the added lines. Then Coast
   sets it in LaTeX, compiles it, and offers the `.tex` and the PDF.
   Unlike a resume tailored to a job, a figure on the student's own resume
   may stay whether or not its line is ticked: it is their document, written
   out again, not recombined.
5. **The layout is Coast's.** One fixed template; the agent supplies
   words, never LaTeX, and every character LaTeX would act on is escaped. It compiles reliably, and
   the PDF carries real text an employer's system can read, which the
   student's own LaTeX file may not.
6. **A new fact comes only from the student's hand**: a blank they filled,
   or a line in "Also true, and not on the resume". The agent adds none.
7. **This is the base resume.** A resume tailored to one job stays as it
   is for now.

Coast does not run the agent. The student's own agent writes, on its next
run or when they press Do my work, as with every other Careers item.

**What it costs.** One more tool every connected agent is shown
(`submit_resume_edits`). A second item for the agent to write per resume,
on the student's own plan. A filled blank is unchecked: Coast cannot know
that "14 matches" is true, only that the student typed it.
