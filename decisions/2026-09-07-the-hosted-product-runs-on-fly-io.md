---
title: The hosted product runs on Fly.io, with Fly Postgres and Cloudflare R2
date: 2026-09-07
status: accepted
owner: Ari
---

Ari, 2026-09-07, ruling on the hosting question the hosted decision left
open. Coast's server runs on Fly.io: one app for the web and connector, one
worker app for the nightly jobs and compiles, Fly Postgres for the
database, Cloudflare R2 for files and backups, Sentry for errors. The
worker image carries Tectonic and whisper.cpp. Secrets live in Fly's
secret store, and the token-encryption key lives there and nowhere else.

Why not a Hetzner box: cheaper, more work, and the time is the scarce
thing. Fly's cost at cohort scale is tens of dollars a month.

Extends `2026-09-07-coast-is-hosted-and-the-student-keeps-only-the-connector.md`.
