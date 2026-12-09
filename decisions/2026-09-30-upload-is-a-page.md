---
title: Upload is a page, and Coast's guess is checked before anything is filed
date: 2026-09-30
status: accepted
owner: Ari
---

# Upload is a page, and Coast's guess is checked before anything is filed

Supersedes where the paste box lives in [A student pastes a lecture's transcript, and the laptop helper leaves Settings](2026-09-29-a-student-pastes-a-lecture-and-the-helper-leaves-settings.md): what it decided about pasting, the word floor and no daily cap still holds. Reopens [One Classes icon on the phone](2026-09-29-one-classes-icon-on-the-phone.md) for one more icon.

**Context.** The paste box was a bare textarea in a fold on Today (Ari, 2026-09-30: "looks like shit"). A syllabus went in through a separate file input three taps into Settings. A transcript saved as a file had no way in at all.

**Decision.** Ari approved the mock-up on 2026-09-30 (`design/add/`), named the page Upload and chose a plus for its icon.

- **A page called Upload**, after Inbox in the rail. On a phone it is a fifth icon in the pill, between Inbox and Classes.
- **One soft sheet is the way in**: drop files or choose them on the left, paste a transcript on the right. It is the page's one surface.
- **Coast guesses, the student checks, and nothing is filed before that.** Each file shows a kind, a class and a day as controls, with one line saying why Coast guessed that. The guess uses only what the code knows: a syllabus by what it says about itself (`SYLLABUS_MARKERS`); a lecture's class from its filename, else the class that ended last today; a syllabus's class from the code or name in its text. Where Coast cannot tell, the class reads "Which class?" and the browser will not send the form until one is picked.
- **Two form posts.** The first reads the files to text and holds them in `uploads` (migration 0058, private to the student). The second files them: a lecture through the paste path into `recordings`, a syllabus through the Settings form's path into `course_materials`. With script on, a drop or a pick sends the form at once; with it off the page still works.
- **A file that cannot be filed as asked stays held and says why**, so the student changes the answer and not the upload. The night clears what was never filed.
- **Uploaded** is the Inbox's dense list: every lecture the student has, however it arrived, and the syllabi filed here, each with what became of it.
- **Change moves a lecture to another class or day, or removes it, and the notes written from it go with it.** A lecture under the wrong class leaves a wrong note behind; the next run writes it again from where the recording now is. Remove asks once more first.
- **Audio, photos and slides are refused in one line.** Coast stores no bytes, and a student's own slides must not reach a classmate through the shared material table. Each is its own slice with its own storage decision.

**Out.** The paste fold on Today and its route `/settings/lecture`. No change to the Settings syllabus form, which still works. No batch undo. The date control is the browser's own, so on a laptop it reads 09/30/2026 where Coast says 30 Sep elsewhere.

**Limits.** A request is at most 2 MB, the server's ceiling on every body, and ten files; over it the page says so. A Word file whose text inflates past 20 MB is refused unread. Photos will need the ceiling raised for this route.

**Cost.** The dashboard runs one more query (85): the page's list, in one statement.
