---
title: Recordings stay a local helper that posts the transcript; Coast never stores audio
date: 2026-09-07
status: accepted
owner: Ari
---

Ari, 2026-09-07. On the hosted product, lecture recordings are handled by
a small helper the student runs on their own machine: it watches one
folder, transcribes each new file locally with whisper.cpp, matches it to
a class by time as the local build does, and posts the transcript and the
match to Coast. Coast stores the transcript and never the audio. The
helper is the one optional local piece; without it nothing else changes.

Server-side transcription is not offered. Through a speech API it costs
more per student than the semester price (2026-09-07 cost figures); on a
GPU worker it is an ops job. If the cohort uses the helper enough, a
priced server add-on is a new decision.

Extends the hosted decision and the 2026-09-02 recordings-inbox decision.
