---
title: The Inbox tells the referrer when a friend joins, pays, and pays a third time
date: 2026-09-30
status: accepted
owner: Ari
---

# The Inbox tells the referrer when a friend joins, pays, and pays a third time

Extends [Earn is its own tab](2026-09-30-earn-is-its-own-tab-and-an-ended-account-is-prompted-on-every-tab.md) and [One Inbox](2026-09-30-one-inbox.md).

**Context.** A referrer only learned a friend had used their link by opening Earn. Ari asked on 2026-09-30 for the Inbox to say so, and approved three lines.

**Decision.**

- **Three lines From Coast.** "<friend> signed up with your link. You get $10 or a free month when they start paying."; "<friend> started paying. You earned $10" (or "a free month"); "<friend> made a third payment. You earned ..." The paying lines open Earn.
- **Worked out on each load from the friends Earn lists**, as the token and syllabus warnings are, not stored: no table, no migration, no query added, and the web role still cannot write a message (0053). Each line has Done, keyed `ref:<friend key>-joined|paid1|paid3`.
- **The friend is masked**, as on Earn, and the key is a hash of the friend's id, so the page never carries the id itself.
- **Only what was earned is announced.** The joined line goes once the friend pays. A reward voided by a refund, or never earned (the same Canvas user or Stripe customer), produces no paying line.

**Out.** No email or push: the referrer sees it the next time they open Coast. No dates on the lines.

**Sandbox.** The fake Canvas gave every student the same Canvas user id, so the referral guard read every friend as the referrer and no reward was ever earned once both had linked Canvas. Each fake link is now a different Canvas person.
