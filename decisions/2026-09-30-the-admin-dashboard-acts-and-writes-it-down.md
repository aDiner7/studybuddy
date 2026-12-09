---
title: The admin dashboard acts, and writes down what it did
date: 2026-09-30
status: accepted
owner: Ari
---

# The admin dashboard acts, and writes down what it did

Slice 2 of [The admin dashboard looks before it acts](2026-09-30-the-admin-dashboard-looks-before-it-acts.md). The list still changes nothing; an account's page now can.

**Decision.** Ari approved the plan on 2026-09-30.

- **Six actions on an account's page.** Give time (a comp to a date), extend a trial, end access, sign out everywhere, send a message, delete. A box on `/admin` sends a message to every account.
- **Nothing happens on the first press.** It opens a page that says in words what will happen; only that page's button acts. A link never acts.
- **Delete needs the account's email typed, exactly.** It is the deletion Settings already runs: the Canvas token destroyed, Google revoked, agents disconnected, the rows removed.
- **End access is read-only now**, and the existing clean-up deletes the account thirty days on unless it is given time. Ari asked for both this and Delete.
- **Extend a trial keeps it a trial.** Only a no-card trial with no other payment is moved; an account that paid or was comped is refused and told so. An ended trial is switched back on.
- **Sign out everywhere** ends the browser sessions and disconnects the agents and the recordings helper.
- **Time is given to the account opened, by its id.** Two sign-ins can share an email and the comp command takes the older; the page does not.
- **The admin cannot end or delete their own account here.**
- **Every act is logged, once** (`admin_actions`, migration 0060): who, what, which account, when. The log keeps the account by id alone and never a message's text, so a deleted account leaves its number and nothing else. `/admin/log` shows the last 200.
- **The new doors are the billing role's**, as slice 1's are: ending access, extending a trial, the message and the log. Time is the existing comp door. Signing out and deleting add no door: they run the code the student's own Settings runs (`oauth.revoke_all`, `helper.revoke_all`, `account.delete_account`, the session rows) under that account's scope. The web role still cannot write an Inbox message.

**Stripe stays out.** Coast holds no Stripe key, so ending or deleting an account does not cancel a subscription. Where an account's latest payment was a real charge, the confirm page says to cancel it in Stripe. Ari chose to add the key once, in slice 3, with the free-month approval and after Codex reviews it.

**Out.** No undo for a message. No bulk actions. No second admin role: the admin list is the gate.
