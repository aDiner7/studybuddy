---
title: "A GPA card shows the percentage each class needs"
date: 2026-09-03
status: accepted
owner: Ari
---

The Status tab gets a GPA card: term GPA if every class ended today,
cumulative GPA at that pace, the term GPA a typed-in target needs, and for
each class the percentage that reaches its next letter. `src/coast/gpa.py`
holds the arithmetic; `data/gpa.json` holds the scale, the points, the prior
record and the target.

**Relation to the 2026-09-02 removal.** That decision took out the grade
simulator and every SKIP verdict, and left the rule that nothing predicts a
grade. This card is a narrow exception, stated as such rather than a
reversal: it does arithmetic on the scores Canvas holds today and on a
target Ari typed, and it names thresholds. It estimates no future score,
ranks no assignment, and never says where to spend or withhold effort. The
"smallest single move" line is the one place it comes close, and it reports
which class is nearest a letter boundary -- a fact about the scale, not
advice about the work.

**Scale.** A course's own Canvas grading standard wins when the professor
has one enabled. Otherwise YU's default bands, which the Cowork session is
asked to confirm (`tasks/cowork-request-yu-grading-scale.md`). Until then
`scale` is empty and the card says "scale not confirmed": a guessed band
would put a wrong letter beside every class.

**Gaps are said, not filled.** A class with no Canvas score, no known
credits, or no letter is listed as not counted, by name. Ari's prior GPA and
credits are typed once, because Canvas does not expose the transcript.
