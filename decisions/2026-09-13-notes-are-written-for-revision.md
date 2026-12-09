---
title: "Notes are written for revision: a takeaway, question headings, a worked example, a causal diagram, a self-test"
date: 2026-09-13
status: accepted
owner: Ari
---

Ari, 2026-09-13, on reading the hosted notes: not as usable as they could
be, no diagrams, and too many links on each chapter.

**The decision.** Every chapter's notes follow one format, carried in
the brief as `format` and enforced by `submit_notes`: a `## Takeaway`
first (two or three sentences, the one idea the chapter rests on), key
terms with a plain definition and a concrete example, three to seven
core ideas whose headings are questions the student should be able to
answer, each with the explanation, a worked example where the subject
is quantitative and the mistake students make, then how the chapter
connects to its neighbours. One Mermaid `graph TD` of the chapter's
causal structure, 6 to 10 nodes with labelled edges, is required. The
quiz is 5 to 10 questions that test understanding, each answer with one
line of why. 600 to 1200 words.

The tool refuses a submission without the takeaway, without a plausible
diagram, or with fewer than five questions. A prompt line is advice; the
exit code is the rule (decision 2026-09-02).

**Why this format.** Practice testing and distributed practice are the
two techniques Dunlosky and colleagues (2013) rated high utility across
ages and subjects; rereading and highlighting rated low. Retrieval
practice (Roediger and Karpicke, 2006) is why the quiz and the
question headings exist: a heading that is a question is a retrieval
cue every time the page is opened. Self-explanation and elaborative
interrogation ("why is this so?") are why each idea carries a worked
example and the mistake to avoid. Dual coding and the multimedia and
contiguity principles (Mayer) are why one causal diagram sits with the
prose rather than behind a control, and why it must show relations, not
a tree of the headings. A takeaway first is the advance organiser
(Ausubel): the structure the detail lands on. Cornell's cue column is
the same idea as the question headings. The length cap is chunking: a
note longer than the lecture is a second lecture.

**The links.** A chapter row carries three: the Google Doc, the quiz
Doc, and the notes read in place. PDF and DOCX remain as routes for the
Docs and the connector; the page does not list them. The course-wide
row appears only once its Doc exists.

**What it costs.** Chapters written before this entry keep their old
shape until they are staged again; a student sees the new format from
the next run onward. An agent that cannot draw a diagram cannot submit
notes, which is the point.
