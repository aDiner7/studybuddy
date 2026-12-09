---
title: "YU student mail is Google Workspace, not Microsoft"
date: 2026-08-28
status: accepted
owner: Ari
---


**Finding, from DNS:**

    mail.yu.edu  ->  aspmx.l.google.com                  (Google Workspace)
    yu.edu       ->  yu-edu.mail.protection.outlook.com  (Microsoft)

Students are on Google, staff on Microsoft. Canvas SSO redirects through
`login.microsoftonline.com`, which led me to assume the mailbox was Exchange and
send Ari to Outlook's forwarding settings — where it failed with
`OwaUserHasNoMailboxAndNoLicenseAssignedException`. The error was correct: there
is no Exchange mailbox behind a student address. Identity provider and mail
provider are different questions.

**Consequence:** the planned Outlook→Gmail forwarding rule is unnecessary. The
school mailbox is read directly, so school mail is never copied into the personal
account.
