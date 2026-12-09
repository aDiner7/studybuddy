---
title: The connector has a guide at /docs, and Coast is for 13 and older
date: 2026-11-03
status: accepted
owner: Ari
---

# The connector has a guide at /docs, and Coast is for 13 and older

## Context

Claude's Connectors Directory asks for a documentation page, and OpenAI's app directory forbids
sending it personal data from children under 13. Coast had neither a docs page (`/docs` was a 404)
nor an age rule. The terms also still said every draft shows the course's AI-use rule, which stopped
being true when Coast stopped reading AI policies
(`2026-10-13-coast-no-longer-reads-the-ai-policy.md`).

## Decision

- `/docs` is a public page: what Coast is, how to set it up in Claude or ChatGPT, example requests,
  every connector tool in plain words with whether it reads or changes the student's account, what
  Coast never does, and privacy, support and removal. A test fails when a tool ships without its line,
  so the page cannot drift from the tools the connector lists. It is linked in the site footer and
  the sitemap.
- Coast is for students aged 13 and older. The terms say so; the privacy policy says Coast is not
  meant for children under 13, does not knowingly collect their information, and deletes an account
  it learns belongs to one.
- The terms now say the course's AI rule is the student's to know and follow, Coast does not read it,
  and every draft is for the student to rewrite.
- Both documents' effective dates move to 2026-11-03.
