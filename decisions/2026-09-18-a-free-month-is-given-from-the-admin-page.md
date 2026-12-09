---
title: A free month is given from the admin page, not only the comp command
date: 2026-09-18
status: accepted
owner: Ari
---

Ari, 2026-09-18, wanting to give a teammate Coast with the month free
from his phone: the comp (hosted-behavior §11, `python -m
coast_server.comp`) needed a machine with `fly ssh console`, which a
phone is not.

**Decision.** `/admin/comp`, behind the same admin gate as the payout
ledger: an email, an optional expiry, one button. It calls the same
`billing.comp` the command does, a $0 entry with product `comp` through
`record_payment`, so nothing about states or expiry changed. The command
stays for a machine.

**What it refuses, as the command does.** An email nobody has signed in
with, with the address to send the student to: a comp is not held, it is
a typo until proven otherwise, so the student signs in at Coast with
Google first and is comped second. A date not in the future. A second
comp for the same month is one row, and the page says an existing later
expiry stands.

**Cost.** One more admin page to keep honest, gated by
`COAST_ADMIN_EMAILS` and the CSRF token like the ledger.
