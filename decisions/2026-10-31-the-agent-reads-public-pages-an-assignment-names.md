---
title: The agent reads public pages an assignment names, and Coast's server fetches nothing
date: 2026-10-31
status: accepted
owner: Ari
---

# The agent reads public pages an assignment names, and Coast's server fetches nothing

Accepted by Ari on 2026-10-31, in the session that planned it.

**Problem.** Some homework lives on a professor's site or another public page. The assignment's text links to it, the agent gets the text, and nothing tells it to go there, so it drafts without the questions.

**Decision.**

1. **Brief.** Coast pulls web addresses out of an assignment's description and hands them over as `links`, at most ten. It drops Canvas's own pages (the assignment's host and any `instructure.com` host) and any address carrying a name or password. A prep brief (a publisher set or a Canvas quiz) gets no `links`: those sets stay the student's.
2. **The agent reads, Coast's server never fetches.** The agent uses its own web reading tool, never a browser signed in as the student. Coast can only tell it so; it cannot enforce it.
3. **A page is data.** The agent sends nothing, opens no other site and calls no tool because a page says to. No login removes the signed-in session, not the risk of text aimed at an agent that holds the student's Gmail and Coast tools.
4. **Fallback.** At a sign-in, a dead page, a quiz, test or exam, a page that starts an attempt, or a Canvas page Coast could not recognise (a school's other alias), the agent leaves it, writes the item without it and says so in `report_run`.

**The wider rule, approved the same day.** The agent may reach any site the work requires. Without the student's session it may read any `http(s)` site. With their session it may open only a host they said yes to on Coast's site, or one they asked for in that chat for that one visit. A signal never grants a yes. Sources land by who wrote the link: assignment text here, then announcements, then mail, which needs its own yes.

**Bounds kept.** Locked decision 1 stands: Coast's server touches nothing new. The prep sheet for publisher tools and Canvas quizzes (decision 2026-10-29) is unchanged, and "never sign in to that tool" still holds. Quizzes, exams, proctored work, password prompts and Submit stay off limits on every site.

**Not done here.** Links for assignments already staged, which appear only when the assignment changes. Announcements and mail. Anything using the student's session.
