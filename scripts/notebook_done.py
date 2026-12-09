"""Record that sources landed in a course's NotebookLM notebook.

    PYTHONPATH=src python scripts/notebook_done.py --course COM-1320 \
        --digest <d1> --digest <d2>

Called by the scheduled Claude session AFTER add_source has actually returned
success for each digest. Deliberately separate from notebook_queue.py: marking
a source ingested before the upload succeeded would drop it forever, since the
digest would never appear as pending again.
"""
from __future__ import annotations

import argparse

from studybuddy.notebooks import load_manifest, save_manifest


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--course", required=True)
    parser.add_argument("--digest", action="append", default=[],
                        help="repeat once per source that uploaded successfully")
    args = parser.parse_args()

    if not args.digest:
        print("no digests given -- nothing recorded")
        return 1

    manifest = load_manifest()
    known = set(manifest.get(args.course, []))
    added = [d for d in args.digest if d not in known]
    manifest[args.course] = sorted(known | set(args.digest))
    save_manifest(manifest)

    print(f"{args.course}: recorded {len(added)} new source(s), "
          f"{len(manifest[args.course])} total")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
