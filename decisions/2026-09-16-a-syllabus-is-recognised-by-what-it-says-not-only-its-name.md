---
title: A syllabus is recognised by what it says, not only by its name
date: 2026-09-16
status: accepted
owner: Ari
---

**What happened.** student U's account, read on 2026-09-16 with a diagnostic
against the live tables: every run finished `ok`, and four of his five
courses had no extract. Not one was rejected. Coast never found their
syllabi: ENG-2841 posted "Sylllabus, ENGL 2841, Arthurian Legends, Fall,
2026.pdf", three l's, and FIN-2505 posted "FIN 2505_INVESTMENTS_Marsh_Fall
26.docx" beside last year's copies and thirty slide decks. Neither name
carries a hint from `STRONG_NAME_HINTS`, so `rank_syllabus_candidates`
returned nothing and the course stayed at "no syllabus found". The one
course whose file was named "syllabus", FIN-2221, with a sentence
prohibiting generative AI, was extracted on the first night with the
sentence quoted. Ari's report that the policy sentence made Coast reject
the syllabus was a misreading of the same symptom.

The agent's report that ENG-2841's items said "no AI policy stated" while
the syllabus in the materials banned AI at every stage is this bug too:
the misnamed syllabus was a material in the notes item, and the course had
no extract to quote.

**Decision.** Three changes, smallest first.

1. The name hint tolerates the spelling: `sy+l+ab` is a strong hint, so
   "Sylllabus" and "Sylabus" rank with "Syllabus".
2. When no file is named like a syllabus and no module holds one, the
   server reads the course's stored materials and takes the one that reads
   most like a syllabus: at least five of fifteen words a syllabus uses
   about itself (office hours, grading, course description, academic
   integrity, attendance, textbook, instructor, exam, ...), between 1,500
   and 60,000 characters. Ties go to the file naming the current academic
   year, then the newest on Canvas, so this year's copy beats last year's.
   The material text is what notes staging stored, so a course found this
   way is read on the second night, not the first.
3. The nightly's extraction loop tries one course at a time. Before, one
   course that raised skipped every course after it, every night.

**What it costs.** A content match can be wrong: a long handout that talks
about grading and exams could be read as the syllabus. The extract's
`source_file` names the file, the flags say what was invented, and the
student can still upload the real one. Nothing is downloaded that was not
already stored, so no extra Canvas traffic.

**Not done.** TAL-3003 has no files at all; that course needs the upload.
FIN-1408's "Introduction.pdf" is 3,545 characters and may be the syllabus;
whether it clears the marker count is decided by the next night.
