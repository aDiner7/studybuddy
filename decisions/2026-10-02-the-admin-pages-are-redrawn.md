---
title: The admin pages are redrawn, and stay plain
date: 2026-10-02
status: accepted
owner: Ari
---

# The admin pages are redrawn, and stay plain

Amends the look of [The admin dashboard looks before it acts](2026-09-30-the-admin-dashboard-looks-before-it-acts.md) and [The admin dashboard acts, and writes down what it did](2026-09-30-the-admin-dashboard-acts-and-writes-it-down.md). What the pages can do, who may open them, what they never show and every confirm page are unchanged.

**Context.** On 2026-10-02 Ari asked for the admin page to be a bit easier to use and to look a bit better. The four pages were joined by small text links, the counts were one run-on line, why an account needed a look was not on its row, the two message boxes sat far under the checkboxes they belong to, and Delete sat in the same stack as Sign out.

**Decision.** Ari chose each of the three on 2026-10-02.

- **Plain pages, a row of links.** The pages stay outside the dashboard's frame, as the first decision says: no rail, no extra query. Every admin page opens on the same row: back to Coast, then Accounts, Referral payouts and Log, the current one marked. Referral payouts wears the admin pages' styles for the first time. The dashboard's rail (as Careers has) was offered and turned down: it costs a query a page and Ari asked for "a bit".
- **The list is dense, filtered by the server.** The counts are figures over their names; the funnel is one line. Above the list sit All, Needs a look, Trial, Paying, Comped and Ended, each with its count, as links (`?show=`), beside the search; a filter and a search hold together. An account is one kind, as the revenue line counts it. Why an account needs a look is on its own row in brass, and still listed on top under Needs attention. Under 1100px the counts and the last sign-in are hidden; on a phone a row is the email, the reason and the plan. Nothing is scrolled sideways to.
- **One message box under the list**, with two buttons: to the accounts ticked, or to every account. The two routes and their two confirm pages stay; nothing sends on one press. This replaces "a box on `/admin` sends a message to every account" in the second decision.
- **An account's page is in groups.** What it shows: Plan and money, Connections, Activity. What it can do: Time (give time, extend a trial), Message, Access (sign out everywhere, end access), then Delete alone under a rule with a sentence saying the next page asks for the email. Delete is further from the other buttons than it was, never nearer.

**Out.** No new action, no new query, no script beyond the tick count the page already had. The confirm pages and `/admin/comp` are as they were.
