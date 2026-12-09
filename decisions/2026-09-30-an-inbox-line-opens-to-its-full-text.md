---
title: An Inbox line opens to its full text
date: 2026-09-30
status: accepted
owner: Ari
---

# An Inbox line opens to its full text

Adds to [The Inbox is a dense list](2026-09-30-the-inbox-is-a-dense-list.md). The one-line row still holds; this says what a click on it does.

**Context.** A row cut its text to one line, and a Canvas announcement was also cut at 220 characters on the server. Ari, 2026-09-30: the message is cut off and there is no way to read it.

**Decision.**

- **An email or Canvas line opens in place.** The subject and its cut line are the summary of a `<details>`; a click, Enter or Space opens it, with no script. Open, the subject wraps and the whole text is under it. A second click closes it.
- **A Canvas line opens to the whole announcement** as plain words, the same stripping and escaping the short line gets. The professor's HTML is still never shown.
- **An email line opens to the whole of the agent's line about it.** Coast never holds an email's body ([the student's agent reports the inbox](2026-09-13-the-students-agent-reports-the-inbox-and-coast-shows-it.md)); Open goes to the message itself.
- **Coast's own messages and warnings are unchanged**: they already wrap.
- **No motion on open.**

**Out.** Today's three-line glance does not open; the Inbox is where a line is read. No separate message page.
