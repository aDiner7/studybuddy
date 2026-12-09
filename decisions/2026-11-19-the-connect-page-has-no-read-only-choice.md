---
title: The connect page has no Read only choice
date: 2026-11-19
status: accepted
owner: Ari
---

# The connect page has no Read only choice

## Context

The consent page (`/oauth/authorize`) offered "Read only" or "Read and write", with Read only pre-picked for
every agent (harness spec 2026-11-04, rule 2: read-only is a first-class connect option). Muse was pre-picked
Read and write on 2026-11-16. A read-only agent cannot save setup, write notes or run the night, so the choice
only ever produced failed setups; a friend set up on 2026-11-19 was left read-only. Ari, 2026-11-19, asked why
the page is needed: the page stays, because its Connect press is what stops a stranger's agent being connected
to a signed-in student's account by a link, and it names the account and the host the key goes to. Ari: remove
the choice.

## Decision

- **The consent page has no access choice.** It asks one question: Connect or Cancel. Connecting grants read and
  write (`scopes.FULL`), for every agent, Muse or not. This supersedes rule 2 of the 2026-11-04 harness spec
  and the Muse-only pre-pick of decision 2026-11-16.
- **An explicit `access=read` on the authorize request still narrows the grant.** No page sends it; it can only
  narrow the student's own grant, and the scope tests use it.
- **Settings still narrows a connection** (`scopes.set_scopes`), so a student who wants a read-only agent has it.
- Existing grants are not changed: a student connected read-only stays so until they reconnect or widen it in
  Settings. Muse's setup script tells them to remove Coast and add it again on `scope_denied`.

## Costs

- Least privilege by default is gone: every connected agent can write to the student's Coast account (never to
  Canvas). The press, the account line and the host line remain the checks.
