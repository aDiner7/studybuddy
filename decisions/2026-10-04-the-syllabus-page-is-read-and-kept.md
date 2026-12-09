---
title: The course's Canvas syllabus page is read, and a syllabus found there is kept with its text
date: 2026-10-04
status: accepted
owner: Ari
---

# The course's Canvas syllabus page is read, and a syllabus found there is kept with its text

Adds a source to the syllabus search and a case to [a teacher's address is matched against the syllabus text](2026-09-12-email-to-instructors-goes-through-the-students-own-agent.md).

**Context.** Finn had no address for Ari's econ professor. ECO-1010's syllabus is a .docx linked from the Canvas syllabus page, in neither the Files list nor a module, so the hosted build never found it; its live reading was the local build's import, with no text, so `knovak1@yu.edu` (in the syllabus) was never matched. A syllabus that is the page itself was found by nothing and kept by nothing either (`keep_material`: "has no file to name"). Ari, 2026-10-04: build it.

**Decision.**
1. `fetch_syllabus_text` tries the course's syllabus page last, after Files and modules. Only a name that says syllabus (`STRONG_NAME_HINTS`) vouches for a linked file; a weak hint ("overview", "policies") does not. Of the readable files
   it links (.pdf, .docx, .pptx, .xlsx, at most five, named like a syllabus first, each at most 10 MB and
   downloaded with that cap enforced), the one that reads most like a syllabus wins: a file named like one, or
   any other with the same five markers and length a stored material needs (`SYLLABUS_MARKS`,
   `SYLLABUS_TEXT_RANGE`). Else the page's own text, by the same test. A download that fails or answers other
   than 200 is passed over (Codex, 2026-10-04: exam instructions passed a three-word test, and a recording
   linked from the page was downloaded whole).
2. A syllabus that is the page itself is kept as a `syllabus_page` material with no Canvas file, once per text
   (a partial unique index, migration 0091), so a reading names it and a teacher's address is matched against
   it as for a file. Its own kind, not `syllabus`: a `syllabus` with no file is one the student handed in, which
   outranks Canvas every night, and a page must be read again when it changes. An upload of a page's very text turns that row into the upload, and a page is not kept beside an upload of the same text.
3. Nothing else changes: a named syllabus in Files still comes first, and the address rule (the university's
   domains, the teacher's name) is the same.

**Cost.** One more Canvas request, plus one per linked file, for a course with no syllabus in Files or modules. ECO-1010 is read again on the next night (a new text is a new extract, one model call on the server path).
