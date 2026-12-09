---
title: The public pages take their who-does-what lines from one claims table
date: 2026-11-22
status: accepted
owner: Ari
---

Builds on [The public site sells Coast in three equal chats](2026-11-22-the-site-sells-coast-in-three-equal-chats.md),
item 4 (who reads what is said exactly).

**Context.** Eight Codex passes on the three-chats copy, then two on its follow-up, each found more lines that
credited Coast with the AI's work or promised ChatGPT and Claude what only Muse does. The guard that read the
copy back (`test_coast_is_credited_only_with_what_it_reads`) became a claim reader over every representation,
and Codex kept finding English it could not parse: subject lists, pronoun antecedents, negation scope,
progressives. Ari chose, 2026-11-22, to build the claims table proposed for that ("Build claims table"), with
the recommended scope.

## Decision

1. **One table of fields.** `coast_server/claims.py` holds the recurring claim lines as rows of fields, not
   free text: actor (`coast`, `ai` or `muse`), the subject it is said with, (verb, object) clauses, when it
   happens, and whether the trigger follows; the words are built from them. `TRIGGER` ("on its nightly run or when you ask") is said once there; a page that
   needs the phrase alone writes `{{trigger}}`. Variant wordings ("from your AI's nightly run or when you ask")
   stay hand-written under the claim reader.
2. **Pages ask for rows.** `site.html`, `site.md` and `how-it-works.html` use `{{claim:key}}` slots, filled
   when served (`site._fill`, `site.markdown`); `connector.py` and `answer.py` call `claims.text` and
   `claims.TRIGGER`. An unknown key raises. The landing page and its Markdown twin ask for the same rows.
3. **A wrong row does not load.** `SAYS` lists, for each actor, every verb it may use and every object it
   may use that verb of; an object is one listed phrase, or several joined by "and" or a comma. Coast reads,
   pulls in, sees, gives, plans or checks, and only of Canvas, its classes, deadlines and readings, the job
   boards and study time; the AI reads only its own Drive, mail and lectures, and its working verbs (prepares,
   writes, does, finds, helps you put together) carry `TRIGGER`; only Muse "can also message". Each verb also
   says whether it may be said "every night" and whether it takes the trigger, so "Every night Muse…" or
   "Coast checks… when you ask" does not load; each object phrase is true on its own; a row ends in nothing or
   a full stop. There are no word lists left to slip past: a
   new phrase on a page is a new entry in `SAYS`, read by a person. Chosen by Ari after reviews 4 to 8 kept
   finding synonyms a forbidden-word list missed ("Build rows as fields"); review 9 found free-text objects
   could still carry a verb, so objects became a closed list too, and review 10 the same of the modifiers. `tests/server/test_claims.py` holds every
   wrong row reviews 4 to 10 found, as fields, and checks every row is said on a page and no source page also
   spells a row's words or the trigger by hand.
4. **Scope: bare claim lines only.** Headlines, story-card voice and the hero's example chats stay
   hand-written, and the claim reader in `tests/server/test_site.py` still checks them.
5. **Pages:** `/`, `/index.md`, `/how-it-works`, `/connector` and `/canvas-ai-for-students` with its Markdown
   twin. `/docs` and `/llms.txt` have no row's words today. `/vs/aiapply`, the shared-notes page and the terms page adopt the table after
   the session fixing their copy lands.

## Not changed here

- `scripts/site_sync.sh` copies `site.html` from the coast-site-design repository over `static/site.html`.
  That repository still has the hand-written lines, so a sync before it adopts the slots (and a fill step for
  its own preview) would undo the table on `/`; `test_claims` would go red rather than ship it.

Rendered text is unchanged except where a row now carries its trigger: the FAQ's "Your AI finds
internships… applications, on its nightly run or when you ask." and `/connector`'s description.
