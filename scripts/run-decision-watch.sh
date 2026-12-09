#!/bin/sh
# Fired by launchd the moment a file changes in iCloud Drive/StudyBuddy -- the
# folder the phone writes the Shabbat decision to. Same shape as
# run-recording-watch.sh, and for the same reason: a decision made on the
# phone should take effect now, not at the next sweep hours later.
#
# WatchPaths fires on ANY change to the directory, including the mirror this
# script writes back and iCloud's own metadata churn, so the run must be
# cheap and idempotent when nothing was decided. --only-if-decided is that:
# study_plan.py compares the phone file with the preferences and exits
# without planning when they already agree.
cd "$(dirname "$0")/.." || exit 1
export PYTHONPATH=src
LOG=data/cache/decision-watch.log

{
  echo "--- $(date '+%Y-%m-%d %H:%M:%S') watch fired"
  # A text file arrives whole, but iCloud can still deliver the metadata
  # before the bytes. A short settle is enough for a one-word file.
  sleep 3
  .venv/bin/python scripts/study_plan.py --only-if-decided --write
  echo "  study-plan exit $?"
} >> "$LOG" 2>&1
