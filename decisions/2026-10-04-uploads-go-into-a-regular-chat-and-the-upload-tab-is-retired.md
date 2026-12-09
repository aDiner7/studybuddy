---
title: Uploads go into a regular Claude or ChatGPT chat, and the Upload tab is retired there
date: 2026-10-04
status: accepted
owner: Ari
---

# Uploads go into a regular Claude or ChatGPT chat, and the Upload tab is retired there

Supersedes the Upload tab of [Upload is a page](2026-09-30-upload-is-a-page.md) for a student on the agent path, and point "Uploads go through the chat" of [Coast's own pages and buttons work in the student's own Claude](2026-10-02-coasts-own-pages-and-buttons-work-in-the-students-claude.md), which kept the tab as a note. Adds a second way in to [The student's agent reads the syllabus](2026-10-02-the-students-agent-reads-the-syllabus.md).

**Context.** Every student is on the agent path, so the Upload tab they saw was one paragraph with no control: go back to the chat. It named syllabi, slides and readings, but nothing filed a syllabus handed over in a chat, and nothing told the student which lectures still had no notes (Ari, 2026-10-04: make Upload more useful and practical; he chose to retire the tab).

**Decision.**

- **No Upload tab in the student's own Claude or ChatGPT.** `?tab=upload` opens Today there. The site's own page, its form and `upload.py` stay for the admin; removing them is a separate cleanup.
- **The Inbox names each class that met in the last seven days with no note since its last class began**, beside the missing-syllabus line, each with Done. A note handed over in a chat carries no lecture date, so any note for the class first written after the class began counts as its notes.
- **Each line says where and what, and gives the words to paste**: "Open a regular Claude chat, upload the lecture's transcript or recording notes, and paste these words", then the words and a Copy the words button. A regular chat, because the Coast page cannot take a file and any chat has the connector. The class and the date ride in the words, so the agent does not guess them from the calendar.
- **A syllabus handed over in a chat becomes that student's reading.** `coast_read` `syllabus_brief` gives the rules and the shape without an item; `coast_write` `syllabus_extract` takes the class and the syllabus's whole text in place of an item's id. Coast checks the reading against that text and keeps the reading, never the text.
- **That reading never grants FULL or ASSIST.** The text comes from the chat, not from Coast's own copy, so a sentence checked against it proves nothing: a permissive mode is held as UNKNOWN (treated as CHECK) with a flag saying why. Weights, dates and components are kept. When the night finds the syllabus on Canvas, the agent's reading of Coast's own text replaces it. Lifting this cap means Coast keeps the syllabus's text, which the 2026-10-02 rule (the file stays in the chat) forbids.

**Cost.** A class whose note was written from Canvas slides during the week counts as covered even with no lecture transcript. A syllabus read in a chat cannot unlock drafting help in a course that allows AI until Coast reads the syllabus itself.
