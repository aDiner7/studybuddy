---
title: "Personal access token, not OAuth"
date: 2026-08-27
status: accepted
owner: Ari
---


**Decision:** Authenticate with a Canvas personal access token.

**Why:** Canvas developer keys are created by institution admins and scoped to
that institution, so any hosted multi-school product needs per-campus admin
approval. A personal token works today with zero approvals.

**Cost:** Not directly portable to other users. If this is ever sold, the model
is local-first bring-your-own-token, not hosted SaaS.
