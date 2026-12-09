---
title: The security pass limits by visitor, locks the image's packages, and caps recordings
date: 2026-09-17
status: accepted
owner: Ari
---

Ari, 2026-09-17. A pre-launch checklist run over `src/coast_server` (rate
limiting, validation, secrets, SQL, XSS, CSRF, uploads, sessions, headers,
CORS, HTTPS, dependencies) passed everywhere except the four things below.
Ari asked for all four; three are done here and one waits on a check only he
can run.

1. **The registration limit is keyed on `Fly-Client-IP`.** `/oauth/register`
   limited on `request.client.host`. uvicorn is started without trusting
   forwarded headers, so behind Fly's proxy that is the proxy for every
   visitor: twenty junk POSTs from anyone would have refused every student's
   Claude connector for an hour. Fly's proxy sets the header itself; its
   request-headers page prefers it to `X-Forwarded-For` for that reason,
   though it does not say in so many words that a client's own copy is
   dropped. An IPv6 visitor is keyed on their /64, since one machine holds
   all of it and per address would be no limit (an IPv4 address written
   `::ffff:1.2.3.4` is keyed as that IPv4 address, because its /64 is `::`
   for every such visitor); the limiter forgets keys
   whose window has passed once it holds ten thousand, so addresses alone
   cannot fill memory (both from the review of this change the same day).
   Off Fly the socket address is still the fallback. Inferred from uvicorn's
   defaults, not reproduced against production.
2. **The image installs `requirements-server.lock`, with hashes.** The ranges
   in `requirements-server.txt` let every deploy pull different versions than
   the tests ran against. The lock is compiled by `uv pip compile` for Python
   3.12 on x86-64 Linux (the command is its first line); the Dockerfile and
   `server-tests.yml` install it with `--require-hashes`, and
   `.github/workflows/audit.yml` runs `pip-audit` on it at every push and
   weekly. At writing: no known vulnerabilities. To take an upgrade, rerun the
   compile and commit the lock. The student zip still installs
   `requirements.txt`; this is the hosted image only.
3. **A student starts twelve recordings in any 24 hours.** Each recording was
   capped at 24 MB but their number was not, and each is a transcription on
   Ari's Groq key. Twelve is over twice a full day of classes. In memory, per
   process, like the two limiters beside it; the thirteenth gets a 429 and the
   page says it is today's limit.
4. **Not done: the container still runs as root.** A `USER` line is the fix,
   but `latex.py` confines Tectonic with `bwrap --unshare-all`, which as
   non-root needs unprivileged user namespaces, and whether Fly's kernel
   allows them cannot be checked from here. Wrong, it silently breaks every
   LaTeX draft. Ari checks on a machine first; if it works the Dockerfile gets
   a `coast` user owning `/var/cache/tectonic`, and if not this stays as is.
