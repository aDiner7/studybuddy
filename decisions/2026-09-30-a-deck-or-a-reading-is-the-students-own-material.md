---
title: A deck or a reading is the student's own material, and Upload takes 25 MB
date: 2026-09-30
status: accepted
owner: Ari
---

# A deck or a reading is the student's own material, and Upload takes 25 MB

Extends [Upload is a page, and Coast's guess is checked before anything is filed](2026-09-30-upload-is-a-page.md), which refused slides. Raises, for one route, the body ceiling that decision recorded as 2 MB.

**Context.** Slice 1 took lectures and syllabi. Slides and readings waited on where a student's own file may live: the lecture table is wrong for it, because mock exams and the week's summary lean on lectures, and `course_materials` belongs to the whole section, so a classmate would read it. Slide decks are also 5 to 30 MB, and the server refused every body over 2 MB.

**Decision.** Ari, 2026-09-30: each deck or reading becomes its own notes and quiz; add PowerPoint and Excel; "go, 25 MB".

- **A third kind, Slides or reading.** A PDF, Word, PowerPoint or Excel file that does not read like a syllabus is guessed to be one. A text file, captions or a paste is still a lecture. Its class comes from a code or a name in its filename or first pages, else "Which class?". It has no day.
- **It stays in the student's own `uploads` row, with its text** (migration 0062: the kind, and a hash unique for the student). Never `recordings`, never `course_materials`.
- **The night stages one note and one quiz per file**, titled from the file's name, as it does per lecture. It sits under the class's Lecture notes with the others.
- **Change moves it to another class or removes it, and the note written from it goes with it**, as for a lecture. The same file under a second class is refused: one text, one note.
- **PowerPoint, Excel and Word are read in the child process** that reads PDFs: a time limit, a memory limit, one at a time. A slide or a sheet that inflates past 20 MB is refused. A reading longer than one notes item carries (400,000 characters) is refused with "split it".
- **`POST /upload` alone takes a body up to 25 MB.** Every other route keeps 2 MB. A body over 2 MB is read only from a signed-in account that can write, asked before a byte is taken, and one such upload is worked on at a time in a process; a second arriving meanwhile is told to try again in a moment. One 20 MB upload grew the server's memory by under 100 MB when measured.
- **A document has ten seconds to be read, and one upload twenty-five for all of its documents.** Three seconds was enough for a syllabus and too little for a long deck.

**Why a ceiling at all.** The server holds a whole body in memory before it knows who is asking, on a 512 MB machine. Without a ceiling a few large requests at once take the site down for everyone. The question was how high.

**Out.** Matching a deck to a Canvas chapter. Refusing a deck Canvas already posted: Canvas's files are keyed by file id, not by their text, so it cannot be checked cheaply, and such a deck gets two notes until the student removes theirs. Photos.
