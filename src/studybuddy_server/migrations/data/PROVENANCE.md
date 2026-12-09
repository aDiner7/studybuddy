# canvas_schools.csv — provenance

Seed data for the `universities` table (migration `0138_seed_universities`).

- **Source:** built from IPEDS HD2024 (active, degree-granting US institutions),
  plus VU Amsterdam added by hand. 1705 rows.
- **How each row was verified:** the candidate Canvas origin was probed with an
  unauthenticated `GET /api/v1/users/self`. A row is kept only when that returned
  `401` carrying Canvas's own `WWW-Authenticate realm="canvas-lms"` or
  `X-Canvas-Meta n=api_show` — the same proof `canvas_probe.verify_canvas` uses
  for the self-serve "my school isn't listed" flow (decision 2026-10-23).
- **Ambiguity excluded:** origins claimed by more than one unrelated institution
  were dropped (kept in the source build's `ambiguous.csv`, not shipped here).
- **Columns:** `name`, `canvas_url` (the verified origin), `domain` (the
  institution's web domain, informational only), `timezone` (IANA), `confidence`
  (`high` = origin confirmed directly; `medium` = derived from the IPEDS domain
  and probed). The source build also carried `state`, `institutions`, `unitids`
  and `evidence`; those are dropped here — only what the seed migration needs.

## Why `email_domains` is NOT seeded

The migration inserts these schools with an **empty** `email_domains` array and
nothing in this file feeds that column. `email_domains` drives sign-in door
matching (`0025_email_domains`, and the COALESCE lookups in `app.py`): a student
with no bound school is routed to the university whose `email_domains` matches
their email domain. Seeding ~1700 schools must not change which Canvas any
existing student signs in to or matches, so these rows stay invisible to that
lookup. A school earns an `email_domains` entry only by a deliberate, separate
decision — never from this bulk seed.
