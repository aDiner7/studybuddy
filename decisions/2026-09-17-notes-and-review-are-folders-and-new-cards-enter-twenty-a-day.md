---
title: Notes and Review are folders, and new flashcards enter the queue twenty a day
date: 2026-09-17
status: accepted
owner: Ari
---

Ari, 2026-09-17: the notes and review were becoming cluttered. Organise
Notes into a folder of lecture notes and a folder of the week's
summaries, and Review into exams in one folder and quizzes in another.
Asked what the "504 cards" and the Anki report were: the flashcards
(decision 2026-09-07) built on the first night over a term of notes,
every question due at once, and the export of them for the Anki app.

**Notes** has two folders. *Lecture notes* is the library as it was:
every chapter newest first, the class rail, the order control, and a
course's every-chapter document at the top of its own tab. *Week
summaries* is the lectures of each week as one document per course
(decision 2026-09-08), which sat on Review and on the flashcard page and
is now here only, one "Read the week" link per row: the chapter rows
carry no downloads (2026-09-13) and neither do these; the PDF and DOCX
routes stay.

**Review** has three. *Exams*, the mock papers dated. *Quizzes*, every
chapter's quiz by week, this week's first and earlier weeks under their
own dates: nothing clears on Monday. The weekend review's "review" link
on Today opens this folder on that class. *Flashcards*, the cards due
today by class, one Review-now link, and the Anki export beneath. Today's
weekend pointer no longer repeats the count. Review opens on Quizzes,
or on Exams when a staged paper's exam falls within seven days.

**The shape.** Folders are radio buttons before the railed block, one
label each with its count, the open one underlined; each folder is its
own list and the stylesheet shows one, so a click costs nothing and the
strict CSP holds. The class rail is shared, and every count in it is
rendered once per folder with the open folder's shown, so the rail counts
what is listed. Hosted only; the local artifact build is unchanged.

**Twenty new cards a day.** Every card never yet reviewed is ranked
oldest chapter first, by the week its note was first written, and the
n-th is due today plus n // 20; the ranking is recomputed nightly, so a
day skipped keeps its twenty at the front and the rest move on. A card
already reviewed follows SM-2 and is never touched; a miss ticked on a
mock paper is due today regardless, and a note card ticked as a miss
takes the miss's ease. The calendar's fifteen-minute block therefore
shows twenty cards a day, not the backlog.

**Cost.** Five folder ids the stylesheet names by hand; a second query
on load for the cards due by course; and a queue the student can only
drain at twenty a day plus reviews, which is the point.
