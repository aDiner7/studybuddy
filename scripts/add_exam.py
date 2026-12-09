"""Register the three mock papers for a staged exam, validating as it writes.

    PYTHONPATH=src python scripts/add_exam.py \
        --course ECO-1010 --title "Exam 2" \
        --moderate-url https://... --hard-url https://... \
        --extra-hard-url https://... \
        --moderate-file /tmp/moderate.txt --hard-file /tmp/hard.txt \
        --extra-hard-file /tmp/extra-hard.txt

Each file must be in the QUESTIONS / ANSWERS shape the quizzes use, and every
question must have an answer: "with solutions" is the requirement, and a paper
Ari cannot mark against never gets a link on the board. The text is copied
into data/exams/ so the repo holds the papers and not just three links.

Exit 0 = registered, 2 = refused (and why), 1 = error.
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from exam_prep import EXAM_DIR, REGISTRY, read_registry, write_registry  # noqa: E402
from studybuddy.exams import LEVELS, Exam, exam_key, parse_brief  # noqa: E402
from studybuddy.notes import parse_quiz  # noqa: E402


def refuse(message: str) -> int:
    print(f"add_exam: {message}", file=sys.stderr)
    return 2


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--course", required=True)
    parser.add_argument("--title", required=True)
    for level in LEVELS:
        parser.add_argument(f"--{level}-url", required=True)
        parser.add_argument(f"--{level}-file", required=True, type=Path)
    args = parser.parse_args(argv)

    def arg(level: str, what: str) -> str:
        # argparse stores `--extra-hard-url` as `extra_hard_url`.
        return getattr(args, f"{level.replace('-', '_')}_{what}")

    key = exam_key(Exam(course=args.course, title=args.title,
                        on=datetime.min.date(), kind="exam"))
    brief_path = EXAM_DIR / f"{key}.md"
    if not brief_path.exists():
        return refuse(f"no brief at {brief_path} -- run exam_prep.py first, or "
                      "check --course and --title against the staged file")
    fields = parse_brief(brief_path.read_text())

    texts: dict[str, str] = {}
    for level in LEVELS:
        text = arg(level, "file").read_text()
        items = parse_quiz(text)
        if not items:
            return refuse(f"{level} paper has no QUESTIONS / ANSWERS sections")
        unanswered = [q.question for q in items if not q.answer.strip()]
        if unanswered:
            return refuse(f"{level} paper has {len(unanswered)} question(s) with "
                          f"no answer, first: {unanswered[0][:60]!r}")
        texts[level] = text

    for level, text in texts.items():
        (EXAM_DIR / f"{key}-{level}.txt").write_text(text)

    registry = read_registry()
    registry["exams"][key] = {
        "course": args.course,
        "title": args.title,
        "date": fields.get("date", ""),
        "kind": fields.get("kind", ""),
        "cumulative": {"true": True, "false": False}.get(fields.get("cumulative", "")),
        "covers": fields.get("covers") or None,
        **{level: arg(level, "url") for level in LEVELS},
        "sources_hash": fields.get("sources_hash", ""),
        "stale": False,
        "generated": datetime.now().replace(microsecond=0).isoformat(),
    }
    write_registry(registry)
    print(f"registered {key} in {REGISTRY.name}")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as exc:  # noqa: BLE001
        print(f"add_exam: {exc}", file=sys.stderr)
        sys.exit(1)
