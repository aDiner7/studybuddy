---
title: Careers searches for the people who decide at the student's best-fit jobs, not the newest
date: 2026-10-24
status: accepted
owner: Ari
---

Ari, 2026-10-24, after the first live week with `find_people`: its five companies were Accenture, LEGO, Coretek,
Parsons and Centene, the newest leads, none of them the SWE and data internships he wants. He chose: "pick companies
from my best-fit jobs (strong fit or marked Right for you), not the newest leads."

This supersedes "at most five companies a read, newest job first" in point 1 of
`2026-10-24-careers-finds-the-people-who-decide.md`, and nothing else in it.

## What is decided

1. **Only best-fit jobs ask for a search**: a job the student marked Right for you (`label` true), or one Jev scored
   a strong fit (`cut.fit` strong) and the student has not marked No. An unsorted, partial or weak lead asks for
   nothing.
2. **Marked jobs come first**, then strong fits, newest first within each; still five companies a read.
3. A company's `for_jobs` lists only its best-fit jobs.

## What it costs

A student who never marks jobs and whose leads Jev has not sorted gets no searches until a sort runs.
