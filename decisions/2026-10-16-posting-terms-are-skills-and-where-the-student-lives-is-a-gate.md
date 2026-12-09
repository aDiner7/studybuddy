---
title: A posting's candidate terms are skills, and where the student lives is a gate
date: 2026-10-16
status: accepted
owner: Ari
---

Ari, 2026-10-16, from live briefs of that day. Jev's posting cut
(`2026-10-15-jev-reads-the-posting-and-the-writer-judges-the-fit.md`) gave
three tailored-resume briefs a `missing` list of words no draft could be
refused for: "Proficiency", "APIs" (GuidePoint, AI & Data Science Intern);
"Qualifications", "Exposure", "Strong", "Eastern", "Central", "Remote"
(GuidePoint, Application Security Intern); "PhD", "MSc", "BSc",
"DataScience", "ML", "Physics", "Graph", "Large-scale" (Wurl, Data Science
Intern). An honest draft saying "strong" or "remote" was refused by
`check_facts`. And both GuidePoint postings say they are "not available for
candidates living in" eight states, New York among them; Jev passed them for
a student in New York, because no question asked.

**Supersedes** point 2 of 2026-10-15 in which words are proposed, and adds a
fifth Noul to point 1. Select rather than generate stands; so does the rest.

**The decision.**

1. **Candidate terms are skills, not sentence words** (`careers.posting_terms`).
   A paragraph is read a sentence at a time, and only a sentence that asks
   for something; a bullet under a requirements heading, or a line labelled
   as one ("Requirements: Excel, Python"), is read whole. A capitalised word
   is a candidate inside a sentence ("platforms such as Snowflake"), as a
   list's first item ("Excel, Python") or in an item of three words or fewer
   ("Python experience required"); never as the word a longer sentence opens
   with ("Strong analytical and written communication skills"). A line
   labelled Field, Education, Degree or Major is not read, and a clause naming
   a degree gives only technical-looking words, until a later clause asks for
   something else ("a bachelor's degree and experience with SQL and Tableau"
   keeps Tableau): the degree is `degree_ok`'s to judge. Technical-looking
   words (SQL, LLM, DAST, JavaScript) are kept as before.
2. **One list of words never refused for** (`careers._generic`): the words a
   requirement opens or qualifies with (proficiency, exposure, strong,
   qualifications, working, rapid, comfortable), degree abbreviations, the places and
   time zones postings name (remote, Eastern, Central, U.S.) and a named set of
   describing compounds (large-scale, hands-on, real-time, fast-paced), also
   when written with a space or another dash ("Hands on", "Real Time"). Named
   whole, not by ending: an ending also ends a skill (Test-driven,
   Object-oriented, Single-Sign-On, TensorFlow-lite). It is applied where terms are proposed, where
   `posting_missing` builds the brief's list, and where `check_facts`
   refuses: so a cut stored before today, and a brief staged before today,
   stop refusing these words without being read again. Only when proposing
   are the resume headings of `_PLAIN` and a few vague words (API, APIs,
   problem, solving) also left out: a cut that lists one is still enforced,
   since an API can be asked for (Codex on PR 265). LLM, ML and AI are on no
   list; Jev judges them.
3. **Where the student lives is a gate** (`lives_ok`, a fifth Noul in
   `jev.posting_questions`). Coast holds no home address, so the search's
   places (`profile.search()`, already in the request) are taken as where
   the student lives; "remote" or "anywhere" only is yes. In
   `scorer.verdict_posting` it is a doubt like the other `_ok` gates: a hide
   when Jev is sure (≥ HIDE), a check when unsure (≥ CHECK). Codex (PR 265)
   objected that a search's places are where the student wants to work, not
   where they live: a student in Pennsylvania searching "New York; Remote" is
   hidden from a remote posting closed to New York. Kept as Ari asked, since
   Coast has no other place for the student; if that case shows up, the
   answer is a home state in the search, not a softer gate.
4. **Nothing is bumped.** `JEV_CUT_VERSION` stays `jev-latest/cut-v1`, and
   `lives_ok` defaults to 1 on a stored cut, as `degree_ok` did on
   2026-10-09: a bump would re-ask every stored posting and drop its reading
   from the page until then. The cost: a Jev cut stored before this deploy
   has no residency answer and stays "pass" until its posting or search
   changes. For the two GuidePoint leads, Ari re-reads them by hand (below).
5. **The yes threshold for a term stays 0.5.** Live probabilities were not
   measured (asking would be a metered call), and the stand-in in tests
   answers 0.9 or 0.1, so a higher bar would be a guess that could drop a
   real skill. With the rules above the live lists are short enough that
   Jev's mistakes cost little; revisit with measured answers.

**To re-read the stored GuidePoint cuts** (Ari, on prod; each re-read is one
TypeSafe request, about $0.0001): set `cut_version` and `cut_tried_version`
to NULL on those leads; the next call to `stage_fit` asks Jev again, now with
`lives_ok`. A tailored resume or answers item already staged for them is not
taken back by a later hide; delete a queued one by hand if it is still there.

**Not proved here**: that Jev reads the GuidePoint residency sentence as a
no for New York. The tests use the TypeSafe stand-in; a live check of the
three postings (about $0.0003) waits for Ari's yes.
