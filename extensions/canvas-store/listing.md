# Chrome Web Store listing: StudyBuddy for Canvas

Not shipped inside the extension (the package is `extensions/canvas/`). Ari submits from his developer account.

**Name:** StudyBuddy for Canvas

**Summary (132 characters max):** Sends StudyBuddy your Canvas classes, slides and assignments once a day, read with your own sign-in.

**Category:** Education

**Description:**
StudyBuddy turns your Canvas courses into notes, quizzes and drafts while you sleep. This extension is how StudyBuddy
reads your Canvas: once a day it lists your classes, slides and assignments, signed in as you, and sends what
is new to your StudyBuddy account.

- No access token to make, nothing to copy: connect once from StudyBuddy and it runs by itself.
- It reads only what you can already see in Canvas, and changes nothing there.
- It never sees your Canvas password; it uses the sign-in your browser already has.
- What it sends is private to your StudyBuddy account.

You need a StudyBuddy account (app.studybuddy.example) to use it.

**Single purpose:** Send the signed-in student's own Canvas course listing and course files to their StudyBuddy account
once a day.

**Permission justifications:**
- `storage`: keeps the student's StudyBuddy connection, their school's Canvas address and the last send's result.
- `alarms`: wakes once an hour to see whether a day has passed since the last send.
- Host `app.studybuddy.example` (the only host asked for at install): sends the listing and files to StudyBuddy; the content
  script there receives the connection from StudyBuddy's Connect page and tells StudyBuddy's pages the extension is
  installed.
- Optional host `https://*/*`: never granted as a whole. At Connect the extension asks, from a press on its own
  Allow page, for exactly two patterns: the student's own school's Canvas (for example
  `https://yu.instructure.com/*`, or a school's own domain such as `https://canvas.vu.nl/*`) and
  `https://*.inscloudgate.net/*`, where Canvas serves course files. It reads that school's Canvas API as the
  signed-in student and downloads their course files. A school's address is not known until the student
  connects, so it cannot be listed in the manifest.

**Data use disclosures:** collects website content (course listings, files) and authentication information
(StudyBuddy's own connection key, never the Canvas password); sent only to StudyBuddy, not sold, not used for anything
but the single purpose. Privacy policy: https://app.studybuddy.example/privacy

**Screenshots (1280x800):** Connect Chrome to StudyBuddy?; the page after Connect naming the classes; the popup up
to date; the Allow page naming the school. In the site's white look as of 0.3.3 (2026-11-09), made from the sandbox
with made-up classes and a made-up address; kept outside the repo, in `../studybuddy-for-canvas-store/`.

**Icon:** `extensions/canvas/icons/icon128.png`.
