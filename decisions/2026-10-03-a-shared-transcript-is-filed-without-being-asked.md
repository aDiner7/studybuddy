---
title: A lecture transcript shared to Claude is filed without being asked
date: 2026-10-03
status: accepted
owner: Ari
---

Ari, 2026-10-03, asking how recording lectures gets smoother now that the
student works in Claude: "go a", the share-to-Claude option.

**Decision.** A lecture transcript shared into the student's Claude (Voice
Memos, Share, Claude) is the ask for notes, even with nothing typed beside it.
The agent takes the class from `get_calendar`, the one that ended last before
the share, names the chapter for the lecture's subject, writes it through
`notes_brief` and `submit_handed_notes`, and says in one line where it filed
it. It asks the student only when two classes fit or none does.

**Not changed.** No new tool and no stored transcript: `submit_lecture` stays
turned down, as in
`2026-10-02-the-connector-gains-two-tools-for-a-page-in-the-students-claude.md`.
This amends only its one instruction sentence. Send to Coast stays for a phone
with no Claude open.

**Untried.** Whether a 75-minute transcript fits in one Claude message, and
whether the Voice Memos share sheet offers Claude, are checked on Ari's phone
before students are told. Codex pass owed after 2026-10-04.
