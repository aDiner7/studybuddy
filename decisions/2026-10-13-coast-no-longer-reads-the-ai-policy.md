---
title: Coast no longer reads, stores, shows or hands on a course's AI policy
date: 2026-10-13
status: accepted
owner: Ari
---

Ari, 2026-10-13: "extracting the ai policy is fucking me and users. we need
to take it out." The symptom he named: agents refuse homework. A brief that
quoted "AI-written work is prohibited" made Claude and ChatGPT skip the item
or decline it, however the instructions argued past the quote. The overnight
alert already counted these skips (`alert.POLICY_WORDS`).

**The decision.** The student is responsible for knowing their course's AI
rule. Coast does not read it from the syllabus, store it, show it, or put it
in front of the agent.

- The syllabus extract has no `ai_policy_mode` or `ai_policy_quote`; the
  extraction prompt no longer asks for them. Extracts stored before keep the
  two keys in their payload and nothing reads them. Nothing is re-extracted:
  the cache is keyed on the text's hash.
- No homework brief, `list_work` row, `get_item` reply, `get_courses` row or
  server instruction carries a policy. A brief staged before this decision
  is handed out with its `policy` key removed.
- The evidence rule for the policy sentence, Jev's second reading, the
  `policy_compare` script, ChatGPT's writing kit and the "held as UNKNOWN"
  rule for a syllabus handed over in a chat are removed with it. A reading
  the agent sends is no longer refused for its policy sentence.
- Settings shows no policy line; the privacy page and the site no longer
  say Coast reads one.

**Source text passes whole.** What Coast stops doing is authoring or
highlighting a policy. The material itself is not edited: a syllabus item
carries the syllabus's own text, and a homework brief the assignment's own
prompt, even where they state a rule on AI. Cutting sentences out of them
would need the clause parser this decision removes. Only text Coast or its
agent wrote about a policy is held back: stored flags, and the policy block
at the top of notes written before this, which a mock paper's copy of those
notes leaves out.

**Kept.** The alert's count of skips that cite an AI policy: it measures
whether this worked (expected ~0 after deploy). Today's summary of a note
still skips an AI-policy block at its top, because notes written before
this carry one. Onboarding still tells the student that the course's AI
policy applies to what they submit.

**Supersedes.** Locked decision 4 in CLAUDE.md (policy-aware homework
modes), and: 2026-08-27 policy-aware homework modes; 2026-08-28 the policy
stays visible; 2026-09-15 the policy governs what the student submits;
2026-10-01 Jev reads the AI-policy sentence a second time; 2026-10-01 the
policy comparison reads every course; 2026-10-02 the night asks Jev for the
second reading; 2026-10-04 ChatGPT writes kits where AI is banned (the kit
only; the rest stands); 2026-10-04 uploads in a chat (only the UNKNOWN cap
for a handed syllabus); 2026-10-05 the call log keeps a refused policy
sentence; 2026-10-11 an AI policy after a list is read and flagged.

**Cost.** A student whose course bans AI gets a draft with no reminder of
that ban beside it. Coast never submits anything, and the student rewrites
every draft before handing it in, so the rule still applies where it
always applied: to what the student submits.
