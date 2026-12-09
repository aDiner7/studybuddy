---
title: canvas-agent gets its own GBrain, scoped to docs and decisions
date: 2026-08-31
status: accepted
owner: Ari
---

## Decision

canvas-agent runs its own GBrain at `GBRAIN_HOME=~/.gbrain-canvas`,
declared as the MCP server `canvas-gbrain` in this repo's `.mcp.json`. It indexes
`docs/`, `decisions/`, and `tasks/` — nothing else.

## Context

The Canvas work started as an idea logged in the QuickBill company brain
(`00-inbox/2026-08-18-thought-dump-triage.md`, section "Cowork for school"). On
2026-08-27 it became a standalone repo with its own Git history. That left it with
code but no memory: every session re-derived the same API findings and the same
locked decisions from files it had to be told to read.

Three brains now exist and must not cross:

| Brain | Home | Holds |
|---|---|---|
| personal | `~/.gbrain` | Ari's own notes |
| QuickBill | `~/.gbrain-quickbill` | company/customer knowledge |
| canvas | `~/.gbrain-canvas` | this project's decisions and API findings |

## Why docs-only, and not the whole repo

canvas-agent is a code repository, not a knowledge vault like QuickBillBrain. The
value of a brain here is "what did we decide, and what did the Canvas/Google APIs
actually turn out to do" — not the source that implements it, which Git already
holds and grep already answers.

Indexing wider would actively hurt retrieval:

- `tools/jsrunner/node_modules/` contains dozens of vendored READMEs. They would
  outnumber the real content and answer queries with third-party documentation.
- `data/` is regenerated on every sweep. Indexed, it would be stale within hours,
  and it carries coursework and personal schedule detail that has no reason to
  sit in a second database.
- `CLAUDE.md` and `README.md` are instructions to an agent. An instruction
  retrieved as evidence is a category error.

## Secrets

This repo holds live Google OAuth tokens: `.env`, `credentials.json`,
`token.json`, `token-drive.json`, `token-school.json`. All are Git-ignored, and
`gbrain sync` reads from Git — so the gitignore alone should suffice. `sync.sh`
excludes them explicitly anyway. The asymmetry justifies the redundancy: a
redundant flag costs nothing, and one gitignore regression would otherwise write
live tokens into a database that no one thinks to audit.

## Consequences

- Brain-first retrieval works in this repo without loading the QuickBill vault.
- `00-inbox/` is now the review gate here as it is in QuickBillBrain: excluded
  from sync, so an agent-written note cannot answer a query until promoted.
- QuickBillBrain's `scripts/broker-gbrain-tiers.py` guard is registered against
  that project and tiers gbrain calls read/propose/act. It is not installed here.
  If this repo grows autonomous brain writes, that gap needs revisiting.

## Embeddings: `config set` cannot enable them, and `init --force` is not enough

Recorded because both wrong turns look right and cost a rebuild each.

`gbrain init` prompts for an embedding provider with a **60-second timeout** that defaults
to `0) none`. A pasted command that does not answer it silently produces a keyless brain
(`embedding_disabled: true`). Two things then do *not* fix it:

- `gbrain config set embedding_model ...` is refused by design. Embedding dimensions size
  the schema at creation, so setting the field afterward would be a silent no-op. gbrain
  rejects it rather than write one, and offers no `--force`.
- `gbrain init --force --embedding-model ollama:nomic-embed-text` also fails. The keyless
  install had already created a `vector(1024)` column; PGLite ships pgvector as embedded
  WASM and cannot `ALTER` a vector column's type.

The path that works:

```sh
gbrain reinit-pglite --embedding-model ollama:nomic-embed-text --embedding-dimensions 768 --yes
./scripts/sync.sh   # reinit's own re-sync fails: the fresh source has no local_path
```

`--yes` is required in any non-TTY context. `reinit-pglite` writes `brain.pglite.bak`
first, so rollback is one `mv`. Losing the index costs nothing regardless — it rebuilds
from Markdown in seconds, which is the whole reason Markdown is authoritative.

Verified after the rebuild: `gbrain query "how should study sessions be scheduled around
the sabbath"` returns `tasks/ai-leverage-plan` at 0.90 against content that says "Shabbat",
never "sabbath" — semantic retrieval, not keyword matching.

## The brain contains no credentials — verified, not assumed

After the rebuild, every string value in `credentials.json`, `token.json`,
`token-drive.json`, and `token-school.json`, plus every `.env` value over 12 characters,
was searched for in the raw PGLite files. Zero hits each. The Google client-secret prefix
(`GOCSPX`), access-token prefix (`ya29.`), and PEM header were also absent.

`refresh_token` and `client_secret` *do* appear as words in the index. They are prose:
`docs/DECISIONS.md` explains that unattended auth works because the token carries a
refresh token. Documentation about credentials is not credentials.
