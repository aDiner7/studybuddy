---
title: The container runs as an unprivileged user
date: 2026-09-17
status: accepted
owner: Ari
---

Ari, 2026-09-17. Supersedes item 4 of this morning's
`2026-09-17-the-security-pass-limits-by-visitor-locks-the-image-and-caps-recordings.md`
("Not done: the container still runs as root"). Items 1 to 3 there stand.

The image now creates a `coast` user (uid 10001, with a home directory) and
both processes run as it. A hole in the app is then a hole in one
unprivileged user, not the machine.

What held it back was `latex.py`: it confines Tectonic with
`bwrap --unshare-all --proc /proc`, which as non-root needs the kernel to let
an ordinary user create namespaces and mount `/proc` inside one. Ari checked
both on a production machine:

- `/proc/sys/user/max_user_namespaces` reads 3716.
- `bwrap` run as `nobody` through `setpriv`, with the same unshare, `/dev`,
  `/proc`, tmpfs and read-only binds, got as far as `execvp`. It then failed
  to start `/bin/echo` only because the test command left out `/lib64`, where
  the ELF loader lives; `latex.py` binds it. Every namespace and mount step,
  the part in question, succeeded.

What the user needs that root had for free: a home directory, which is
Chromium's for the diagram renderer, and ownership of `/var/cache/tectonic`,
which a compile writes to. Everything else the app writes goes to the temp
directory, the port is 8000, the release command touches only the database,
and there are no volumes whose ownership could disagree. `fly ssh console`
is still root.

Not verified until the first deploy: an actual LaTeX draft and an actual
diagram rendered as `coast`. Check one of each after deploying; if either
fails, revert the commit and the image is root again.
