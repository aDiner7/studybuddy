---
title: "Mock exams are written in LaTeX and compiled by Coast"
date: 2026-11-17
status: accepted
owner: Ari
---

# Mock exams are written in LaTeX and compiled by Coast

Supersedes the rule of 2026-11-12 (train 67, no decision file of its own; it is in the code at
`tools._paper_checked` and the `MOCK_PAPER` brief) that a mock paper is Markdown with maths in plain text and
Unicode, never LaTeX, and graphs as Coast-drawn ```figure JSON. Mock exams only: notes, homework drafts and
everything else are unchanged.

**Context.** Ari, 2026-11-17, after asking Muse for a second economics mock and getting a Markdown file: "Muse
needs to be producing it into LaTeX", and "I don't care about Coast, I care about the user and what they see." A
student reads a mock exam as a printed paper. LaTeX typesets maths, figures and exam layout better than Coast's
own Markdown renderer. Coast already compiles untrusted LaTeX in a sandbox (Tectonic in untrusted mode, bwrap on
Fly, no network) for resumes and LaTeX homework drafts.

**Decision.** Ari chose each of these on 2026-11-17:

- **The agent writes the LaTeX.** `submit_mock_exam` takes the paper and its answer key as two whole
  `\documentclass{exam}` documents. The field names stay `paper_markdown` and `answer_key_markdown`, because a
  student's agent keeps its own copy of the tool list. Coast checks each document before compiling it: exam class
  only, and only the packages and TikZ/pgfplots libraries in `tools.MOCK_PACKAGES` and `MOCK_TIKZ`, refused by
  name. Coast then compiles both in the sandbox when they are handed in. One that does not compile is refused with
  its error, so the agent fixes it before a student sees it. `coast_write revise` does the same, and a Markdown
  paper from before becomes LaTeX when it is revised, its kept key included.
- **The student gets a PDF and the LaTeX.** Coast keeps one PDF: the paper, then the key, with bookmarks for
  both. Downloads are that PDF and a zip of the two `.tex` files. There is no Google Doc or Word copy, so the
  mirror neither writes a LaTeX paper nor reads one back. Coast sets its mark above the title of each document as
  it compiles, as on every study PDF. What is stored is the agent's own LaTeX, without the mark.
- **Mock exams only.** Notes stay Markdown.
- **A paper the student asks for in the chat goes through Coast** (Ari, 2026-11-17, "Yes, add it"). Muse had made
  the second ECO paper as its own PDF, outside Coast and without the mark, because no item stood for it.
  `coast_write` what "mock_exam" takes the class, a title, the paper and the key. Coast runs the same checks and
  compile, files the paper under that class as a finished item (never queued), and returns the PDF link. The same
  title again is the paper's next version. `coast_read` what "mock_layout" gives the layout, so every whoami does
  not carry it. Muse's chat instructions tell it to use these rather than make its own file. Ari asked whether this
  costs time: a paper and its key compile in about 1.5 s locally, against the minutes Muse spends writing them.

**What it carries.**

- The sandbox only has packages the image fetched ahead of time. `docker/warm-mock.tex` is compiled at build time
  at 10, 11 and 12pt and uses every allowed package, library, size and face, because Tectonic fetches file by
  file. Before it did, a 6pt font in a small fraction failed offline.
- Every way a LaTeX paper is kept runs the same checks and compile: the agent's submit, revise and chat paper,
  and the site's editor. A revise or site edit keeps the PDF in the same transaction as the version. A submit keeps
  it just after, and the same words handed in again repair a PDF that was never kept. A LaTeX paper's edits must
  stay LaTeX, and a Doc read-back cannot make one. A download never compiles. The site's save compiles off the
  event loop, and two compiles run at a time. (These are Codex passes 1 and 2.)
- Only questions are numbered, and their label is Coast's: Coast sets the exam class's question counter to Arabic
  and its label to "N." as it compiles, whatever the paper's preamble sets. It then reads the compiled PDF and
  refuses a paper unless questions 1 to N (N being the number of \question it holds) all show on the paper, and the
  key answers each number. The marking page and missed-question cards therefore never silently lose a question.
  This checks the outcome, after passes 2 to 4 each found a source spelling that moved the numbers. A
  list inside a question is exam-class parts or an itemize; a numbered list is refused. The class takes only the
  warmed sizes and exam's own options.
- Every call that compiles runs off the server's event loop (the MCP tool, both door writes, and their flat names,
  by name whatever arguments ride along),
  and a compile waits at most 90 s for one of the two slots before saying it is busy. A chat paper goes through
  the free-week gate as submit_mock_exam does, and it is keyed by the class's enrolment, so the same title next
  term is a paper of its own. (Codex pass 3 and the security review.)
- The package and class check reads the source, and TeX can spell a load in ways a reading misses. So the check
  only names a problem to the agent before a compile would. The boundary is the sandbox: no network, and nothing
  but the job and the warmed cache. Options are allowed only for geometry and for xcolor's warmed four.
- Coast's mark is checked in the compiled PDF, on the first page of both documents, with the paper's own words below
  it. A paper whose mark did not land, or landed on a page of its own (`\maketitle` starts a page), is refused,
  and the brief heads the paper with a centred block. A version's PDF is kept once: a retry only fills a missing
  one. The exam class's solutions always print in the key and never in the paper, whatever either document
  asks. (Train 87 review.)
- Missed-question flashcards read a LaTeX paper's questions and answers from its compiled PDF, by where each line
  sits, so a numbered list inside a question is read as part of that question.
- A cut brief's notice goes in the note to the student, not inside the LaTeX. The exam page shows it, and
  the submit answer hands it to the agent as `tell_student`, alongside the PDF link.
- Papers stored before this stay Markdown and read and download as they did.
- Two compiles per hand-in add seconds to the submit.

**Not done here.**

- The brief eval's v2 mock-exam baseline (2026-11-16) was measured on the Markdown brief and is stale.

**Addendum, 2026-11-17 (live check after train 87, v687).** Asked in the chat for another ECO mock, Ari's Muse built
its own Markdown PDFs again and never called `mock_layout` or `mock_exam`. The route was only in the connector's
instructions, which Muse reads when it connects, and Muse had said earlier in the same chat that Coast's mock format
was Markdown. whoami now carries `mock_exams`, one line saying how a mock exam asked for in the chat is made, so
every run reads it.
