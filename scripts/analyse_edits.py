"""Explain the edits the sweep detected: why, and what to do instead.

    PYTHONPATH=src python scripts/analyse_edits.py --list
    PYTHONPATH=src python scripts/analyse_edits.py --apply answers.json

Deciding WHY an edit was made needs a model. The sweep is a headless launchd
process with no API key, so it detects and banks the edit unexplained; this
drains that backlog. Same split as the NotebookLM queue in stage 7, for the
same reason.

Two ways to drain it:

  --list   prints one prompt per unexplained edit, for a Claude Code session
           to answer. Nothing here needs network or a key.
  --apply  reads {"<draft>": {"why","instead","scope","confidence"}, ...}
           and attaches those answers to the matching edits.

If ANTHROPIC_API_KEY is ever funded, --auto does both in one pass.

Exit 0 = nothing pending, 10 = something changed, 1 = error.
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from studybuddy.feedback import (analysis_prompt, apply_analysis,  # noqa: E402
                                   load_lessons, pending, save_lessons)

LESSONS_FILE = ROOT / "data" / "lessons.json"


def _auto(unexplained: list) -> dict:
    """Answer every pending edit with the API, when a key is actually set."""
    key = (os.environ.get("ANTHROPIC_API_KEY") or "").strip()
    if not key:
        raise SystemExit(
            "ANTHROPIC_API_KEY is empty, so nothing here can decide why an "
            "edit was made. Use --list and answer in a Claude Code session.")
    import anthropic
    client = anthropic.Anthropic(api_key=key)
    answers = {}
    for lesson in unexplained:
        reply = client.messages.create(
            model="claude-opus-5", max_tokens=400,
            messages=[{"role": "user", "content": analysis_prompt(lesson)}])
        text = reply.content[0].text.strip()
        # The model is asked for JSON; a fenced block is the common near-miss.
        if text.startswith("```"):
            text = text.split("\n", 1)[1].rsplit("```", 1)[0]
        answers[lesson.draft] = json.loads(text)
    return answers


def main(argv: list[str]) -> int:
    lessons = load_lessons(LESSONS_FILE)
    unexplained = pending(lessons)
    if not unexplained:
        print("every detected edit already has a reason")
        return 0

    if "--list" in argv:
        for lesson in unexplained:
            print(f"\n===== {lesson.draft} ({lesson.course}, {lesson.when})")
            print(analysis_prompt(lesson))
        print(f"\n{len(unexplained)} edit(s) awaiting a reason. Answer them, "
              "then: scripts/analyse_edits.py --apply answers.json")
        return 10

    if "--auto" in argv:
        answers = _auto(unexplained)
    elif "--apply" in argv:
        answers = json.loads(Path(argv[argv.index("--apply") + 1]).read_text())
    else:
        print(__doc__)
        return 0

    by_draft = {l.draft: l for l in unexplained}
    updated, applied = [], 0
    for lesson in lessons:
        raw = answers.get(lesson.draft)
        if raw is not None and lesson.draft in by_draft and not lesson.analysed:
            lesson = apply_analysis(lesson, raw)
            applied += 1
        updated.append(lesson)
    save_lessons(updated, LESSONS_FILE)
    for lesson in updated:
        if lesson.analysed and lesson.draft in answers:
            print(f"  {lesson.draft}: [{lesson.scope or '?'}] {lesson.instead}")
    print(f"{applied} edit(s) explained")
    return 10 if applied else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
