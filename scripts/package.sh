#!/usr/bin/env bash
# Retired 2026-10-01. This built the zip a new student received: the tracked
# tree at one commit plus the shared OAuth client, credentials.json. The
# local build is retired and that client is deleted, so a zip built today
# would ship a Google sign-in that cannot work.
# See decisions/2026-10-01-the-local-build-is-retired.md.
# The last working text: git show 048e793:scripts/package.sh
echo "package.sh is retired (2026-10-01): the local build is no longer distributed." >&2
echo "See decisions/2026-10-01-the-local-build-is-retired.md." >&2
exit 1
