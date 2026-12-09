---
title: Coast Careers puts a warm message before each application
date: 2026-10-12
status: accepted
owner: Ari
---

Ari, 2026-10-12, approving the warm-path plan with both recommendations
(`00-inbox/2026-10-12-careers-warm-path-plan.md`). It is step 2 of judging
Careers on interviews per hour (decision 2026-10-12).

**The decision.**

1. **Each application in the week is paired with the best person at its
   company** who has not been written to yet, in the order Coast already uses
   for messages. That message asks for a referral to that job, naming its
   title and giving its link.
2. **The application waits up to three days** (`HOLD_DAYS`):
   - when someone at the company was written to and has not replied, it waits
     from that message;
   - when the message is not yet sent, it waits from when the pack was written,
     so a message the student never sends does not hold the application longer;
   - a reply lets it go at once;
   - a held application makes room for the next one in the week.
3. **Where nobody at a company is known, the student is asked once who they
   know there** (a professor, an advisor or a club alum), and
   `careers_asked` records it. Each question counts as one minute of the
   student's time.
4. **Messages stay within `messages_week`,** in this order: follow-ups, then
   the paired messages, then the questions, then other new people.

**How it is judged.** Interviews per hour with a message before the
application against without (M1's `warm` split). If warm applications do not
do better after a few weeks of numbers, the hold comes out.
