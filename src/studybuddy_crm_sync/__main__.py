"""CLI: ``python -m studybuddy_crm_sync [--dry-run] [--since ISO] [--limit N]``.

Also ``--check-fields`` to verify the configured custom fields exist on
Twenty's Person object before a first real run.

Exit status: 0 on a clean run (or all fields present), 1 if the run stopped
on a record or a field is missing, 2 on a configuration error. No secret is
printed on any path; `config.redact` scrubs messages before they are shown.
"""
from __future__ import annotations

import argparse
import sys

from . import config, sync


def _parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="studybuddy_crm_sync",
        description="Pull new StudyBuddy signups into the local Twenty CRM as People.",
    )
    p.add_argument("--dry-run", action="store_true",
                   help="read StudyBuddy and look records up in Twenty, but write nothing and do not move the cursor")
    p.add_argument("--since", metavar="ISO",
                   help="override the cursor: consider signups at or after this ISO 8601 instant")
    p.add_argument("--limit", type=int, default=500, metavar="N",
                   help="most signups to pull in one run (default 500)")
    p.add_argument("--state", metavar="PATH", help="cursor file (overrides STUDYBUDDY_CRM_STATE_PATH / default)")
    p.add_argument("--config", metavar="PATH", help="JSON config file for field names and values")
    p.add_argument("--check-fields", action="store_true",
                   help="report whether the configured Person fields exist in Twenty, then exit")
    p.add_argument("-v", "--verbose", action="store_true", help="print progress to stderr")
    return p


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
        cfg = config.load(args.config, state_override=args.state)
    except config.ConfigError as e:
        print(f"config error: {config.redact(e)}", file=sys.stderr)
        return 2

    if args.limit < 1:
        print("--limit must be at least 1", file=sys.stderr)
        return 2

    log = (lambda m: print(m, file=sys.stderr)) if args.verbose else (lambda _m: None)

    if args.check_fields:
        try:
            report = sync.check_fields(cfg)
        except Exception as e:  # noqa: BLE001 -- surface a redacted reason, never a secret
            print(f"error: {config.redact(e)}", file=sys.stderr)
            return 1
        missing = [name for name, ok in report.items() if not ok]
        for name, ok in report.items():
            print(f"  {'ok  ' if ok else 'MISSING'} {name}")
        if missing:
            print(f"{len(missing)} field(s) missing on Twenty Person: {', '.join(missing)}", file=sys.stderr)
            return 1
        print("all configured fields present")
        return 0

    try:
        result = sync.run(cfg, since=args.since, limit=args.limit, dry_run=args.dry_run, log=log)
    except (config.ConfigError, ValueError) as e:
        print(f"error: {config.redact(e)}", file=sys.stderr)
        return 2
    except Exception as e:  # noqa: BLE001 -- redact anything else before it reaches a terminal
        print(f"error: {config.redact(e)}", file=sys.stderr)
        return 1

    if args.dry_run:
        print(f"dry run: {result.would_create} to create, {result.would_update} to update "
              f"({result.seen} seen, cursor unchanged)")
    else:
        print(f"{result.created} created, {result.updated} updated "
              f"({result.seen} seen)")
    if result.stopped_at:
        print(f"stopped at {result.stopped_at}: {result.error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
