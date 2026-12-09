---
title: "Notes and quizzes are embedded in the dashboard, not linked"
date: 2026-08-28
status: accepted
owner: Ari
---


**The constraint that decided the design:** the previous section linked notes as
`file://` paths, which are useless on a phone — the whole point of the artifact.
So notes and quizzes are **embedded in the page**, full text, inside collapsible
`<details>`.

**Format** (`data/notes/<COURSE>/<week>-<slug>.md`): a small frontmatter block —
`course`, `week`, `title`, `kind` — then plain markdown. Deliberately plain so a
note stays readable and editable on its own, without the tool.

**A malformed note fails loudly.** `parse_note()` raises rather than
half-parsing, and the dashboard renders the filename and the reason in brass. A
note silently rendering as an empty card is worse than a visible failure at build
time, when it can still be fixed.

**Quizzes reveal their answers.** `Q:` / `A:` pairs become nested `<details>` —
question visible, answer hidden until tapped, which is what makes it a
self-check rather than a reading. **A question with no answer is kept**, marked
"No answer written yet", so an unfinished quiz is visible rather than silently
shortened.

**Proven on real content, not a fixture.** Fetched COM-1320's actual
`02.1-Intro-to-Git` deck, extracted its text, and wrote notes and a six-question
quiz from it in-session — exactly the workflow the design calls for. The page is
17.8 KB against a 16 MB limit, so many weeks of notes fit comfortably.

**A real bug the rebuild caught:** the collapse marker rendered as `content:"2"`
because a CSS unicode escape was mangled through two layers of string escaping.
Replaced with the literal `−`.

**Notes stay snapshot-only** — they are local files with no connector to read
them live, unlike the calendar. They refresh on the daily republish, which the
07:09 task performs.
