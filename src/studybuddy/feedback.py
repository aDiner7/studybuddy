"""Learning from the edits Ari makes to a staged draft.

The loop: the tool writes a draft and SNAPSHOTS exactly what it wrote. Ari
edits the file. The next sweep compares the file against that snapshot -- the
difference is his correction, by construction, because nothing else writes it.
The correction is stored as a lesson and injected into the next brief for that
course, so the session drafting the next assignment sees what he changed last
time before it writes anything.

A lesson is an ANALYSIS, not a diff. Ari asked for why a thing was changed
and what it was changed to, so a banked lesson carries `why`, `instead` and
`scope`, and the raw removed/added lines survive only as the evidence those
claims are checkable against.

Deciding why requires a model. The sweep is a headless launchd process with
no API key (ANTHROPIC_API_KEY is present but empty, and a Max-plan key is not
an API key), so it DETECTS and QUEUES; the analysis is applied by a session
that has a model. That is the same split stage 7 already uses for the
NotebookLM queue, for the same reason.

An unanalysed edit is never rendered into a brief. A raw diff pasted into the
next brief is the thing Ari specifically said he did not want.

Three failure modes this design avoids:

  - reacting to our OWN writes: a snapshot is taken at write time, so the
    tool's output is never mistaken for a correction. That includes the FIRST
    DRAFT: the brief is snapshotted empty at staging and a session fills it
    later, and that fill moves the snapshot on rather than banking a lesson.
    Four first drafts were banked as Ari's corrections on 2026-09-02 before
    this held. A header repair by homework_prep patches the snapshot too.
  - recording the same edit forever: the snapshot is refreshed once an edit is
    banked, so each change is banked exactly once
  - unbounded growth: lessons are capped per course, newest kept
"""
from __future__ import annotations

import difflib
import json
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

MAX_LESSONS_PER_COURSE = 12
# Long enough to carry a real sentence, short enough that a stored lesson
# cannot become a copy of the whole draft.
MAX_LINE = 300
MAX_LINES_KEPT = 12


# What an edit was about. A closed list, because an open one drifts into a
# hundred near-synonyms that cannot be grouped or counted.
SCOPES = ("structure", "tone", "length", "accuracy", "formatting", "argument")


@dataclass(frozen=True)
class Lesson:
    """One analysed correction.

    `why` and `instead` are the point; `removed`/`added` are the evidence and
    exist so a claim about Ari's intent can be checked against what he
    actually did rather than taken on trust.
    """
    course: str
    draft: str
    when: str
    tags: tuple[str, ...]
    removed: tuple[str, ...] = field(default=())
    added: tuple[str, ...] = field(default=())
    why: str = ""
    instead: str = ""
    scope: str = ""
    confidence: str = ""

    @property
    def analysed(self) -> bool:
        """Whether this carries a reason, not just a difference."""
        return bool(self.why and self.instead)

    def as_dict(self) -> dict:
        return {"course": self.course, "draft": self.draft, "when": self.when,
                "tags": list(self.tags), "removed": list(self.removed),
                "added": list(self.added), "why": self.why,
                "instead": self.instead, "scope": self.scope,
                "confidence": self.confidence}

    @staticmethod
    def from_dict(raw: dict) -> "Lesson":
        return Lesson(
            course=raw.get("course", ""), draft=raw.get("draft", ""),
            when=raw.get("when", ""), tags=tuple(raw.get("tags", ())),
            removed=tuple(raw.get("removed", ())),
            added=tuple(raw.get("added", ())),
            why=raw.get("why", ""), instead=raw.get("instead", ""),
            scope=raw.get("scope", ""), confidence=raw.get("confidence", ""))


def course_of(draft: Path) -> str:
    """`POL-1301-991.md` -> `POL-1301`.

    The course code itself contains a hyphen, so only the LAST segment is the
    Canvas assignment id. Splitting on the first hyphen yields "POL", which
    matches no course and silently files every lesson where nothing reads it.
    """
    parts = draft.stem.split("-")
    return "-".join(parts[:-1]) if len(parts) > 1 else draft.stem


def snapshot_path(draft: Path) -> Path:
    """Where the tool's own last output for this draft is kept.

    A dot-directory beside the drafts, not a sibling file: a stray `.md` in
    data/drafts would be picked up as a draft in its own right.
    """
    return draft.parent / ".snapshots" / f"{draft.name}.txt"


def record_snapshot(draft: Path, text: str | None = None) -> None:
    """Bank what the tool just wrote, so later edits are attributable to Ari."""
    snap = snapshot_path(draft)
    snap.parent.mkdir(parents=True, exist_ok=True)
    snap.write_text(text if text is not None else draft.read_text())


def patch_snapshot(draft: Path, old: str, new: str) -> None:
    """Apply a header repair the tool made in place to the snapshot as well.

    NOT a re-snapshot: that would swallow any edit Ari made since. The same
    substitution on both files leaves his edit exactly where it was.
    """
    snap = snapshot_path(draft)
    if snap.exists():
        snap.write_text(snap.read_text().replace(old, new, 1))


def first_draft_written(draft: Path) -> bool:
    """Move the snapshot forward once the tool has written the first draft.

    The brief is snapshotted at staging with the Draft section still empty.
    A session then fills it. That fill is the tool's own write, so the
    snapshot is refreshed here and nothing is banked -- and from now on the
    difference IS Ari's. True when it moved, so a caller can say so.
    """
    from studybuddy.homework import draft_is_ready
    snap = snapshot_path(draft)
    if not snap.exists() or not draft.exists():
        return False
    if not _undrafted_brief(snap.read_text()) or not draft_is_ready(draft.read_text()):
        return False
    record_snapshot(draft)
    return True


def _undrafted_brief(text: str) -> bool:
    """A staged brief whose Draft section is still the placeholder.

    Requires the heading: a file with none is not a brief at all, and the
    tests drive this module with plain text.
    """
    from studybuddy.homework import DRAFT_HEADING, draft_is_ready
    return DRAFT_HEADING in text and not draft_is_ready(text)


def classify(removed: list[str], added: list[str]) -> tuple[str, ...]:
    """A coarse shape for the edit. Deliberately shallow.

    These are HEURISTICS over line counts and markers, not an understanding of
    the writing. They exist to make a list of lessons skimmable; the evidence
    that matters is the removed and added lines themselves.
    """
    tags: list[str] = []
    r, a = len("".join(removed)), len("".join(added))
    if removed and not added:
        tags.append("cut")
    elif added and not removed:
        tags.append("added")
    elif r > a * 2:
        tags.append("shortened")
    elif a > r * 2:
        tags.append("expanded")
    else:
        tags.append("rewritten")
    if any(line.lstrip().startswith("#") for line in removed):
        tags.append("section-removed")
    if any(line.lstrip().startswith("#") for line in added):
        tags.append("section-added")
    return tuple(tags)


def _trim(lines: list[str]) -> tuple[str, ...]:
    kept = [line[:MAX_LINE] for line in lines if line.strip()][:MAX_LINES_KEPT]
    return tuple(kept)


def edit_since_snapshot(draft: Path, now: datetime | None = None) -> Lesson | None:
    """Ari's change to this draft since the tool last wrote it, or None.

    None means one of: no snapshot (never written by the tool), the file is
    unchanged, or the change is whitespace only.
    """
    snap = snapshot_path(draft)
    if not snap.exists() or not draft.exists():
        return None
    before, after = snap.read_text(), draft.read_text()
    if before == after:
        return None
    # The snapshot still holds the EMPTY brief: whatever changed is the
    # session writing the first draft, which is the tool's own write. Four
    # of those were banked in one day as "what Ari changed", each carrying
    # the tool's words under his name. first_draft_written() moves the
    # snapshot on; this only refuses to call the write an edit.
    if _undrafted_brief(before):
        return None
    removed, added = [], []
    for line in difflib.unified_diff(before.splitlines(), after.splitlines(),
                                     lineterm="", n=0):
        if line.startswith("---") or line.startswith("+++") or line.startswith("@@"):
            continue
        if line.startswith("-"):
            removed.append(line[1:])
        elif line.startswith("+"):
            added.append(line[1:])
    if not any(l.strip() for l in removed + added):
        return None
    stamp = (now or datetime.now()).strftime("%Y-%m-%d %H:%M")
    return Lesson(course=course_of(draft), draft=draft.name, when=stamp,
                  tags=classify(removed, added),
                  removed=_trim(removed), added=_trim(added))


def load_lessons(path: Path) -> list[Lesson]:
    if not path.exists():
        return []
    try:
        raw = json.loads(path.read_text())
    except json.JSONDecodeError:
        # A corrupt store must not stop a sweep; losing feedback is recoverable,
        # a crashed nightly run is not.
        return []
    return [Lesson.from_dict(item) for item in raw.get("lessons", [])]


def save_lessons(lessons: list[Lesson], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(
        {"lessons": [lesson.as_dict() for lesson in lessons]}, indent=2) + "\n")


def add_lesson(lesson: Lesson, path: Path) -> list[Lesson]:
    """Bank a lesson, keeping the newest per course within the cap."""
    lessons = load_lessons(path) + [lesson]
    same = [l for l in lessons if l.course == lesson.course]
    if len(same) > MAX_LESSONS_PER_COURSE:
        drop = set(id(l) for l in same[:len(same) - MAX_LESSONS_PER_COURSE])
        lessons = [l for l in lessons if id(l) not in drop]
    save_lessons(lessons, path)
    return lessons


def lessons_for(course: str, path: Path, limit: int = 3) -> list[Lesson]:
    """The most recent corrections for a course, newest last."""
    return [l for l in load_lessons(path) if l.course == course][-limit:]


def lessons_section(lessons: list[Lesson]) -> str:
    """The corrections, rendered as reasons rather than as a diff.

    UNANALYSED lessons are skipped, not shown raw. Pasting removed/added lines
    into a brief is exactly what Ari asked this to stop doing: he wants why it
    changed and what it became, and a diff answers neither.
    """
    ready = [l for l in lessons if l.analysed]
    if not ready:
        return ""
    out = ["## What Ari changed in earlier drafts for this course", "",
           "His own corrections to what the tool wrote, and what they were "
           "about. Apply these before drafting.", ""]
    for lesson in reversed(ready):
        head = f"**{lesson.scope or 'general'}**"
        if lesson.confidence:
            head += f" ({lesson.confidence} confidence)"
        out.append(head)
        out.append(f"- Why he changed it: {lesson.why}")
        out.append(f"- Do instead: {lesson.instead}")
        # One line of evidence so the claim is checkable, not the whole diff.
        if lesson.added:
            out.append(f"- His wording: {lesson.added[0]}")
        elif lesson.removed:
            out.append(f"- He cut: {lesson.removed[0]}")
        out.append("")
    return "\n".join(out)


def pending(lessons: list[Lesson]) -> list[Lesson]:
    """Edits detected but not yet explained."""
    return [l for l in lessons if not l.analysed]


def analysis_prompt(lesson: Lesson) -> str:
    """What to ask a model about one edit.

    Asks for the RULE, not a description of the diff -- "he cut the last
    paragraph" is a restatement; "he cuts summarising conclusions because the
    argument already landed" is something the next draft can act on. Low
    confidence is explicitly allowed: one small edit often does not justify a
    rule, and inventing one teaches the next draft something false.
    """
    return "\n".join([
        f"A student edited a homework draft the tool wrote for {lesson.course}.",
        "",
        "Lines he removed:",
        *([f"  - {line}" for line in lesson.removed] or ["  (none)"]),
        "",
        "Lines he added:",
        *([f"  + {line}" for line in lesson.added] or ["  (none)"]),
        "",
        "Answer as JSON with exactly these keys:",
        '  "why"        - why he made this change, in one sentence',
        '  "instead"    - the rule the next draft should follow, imperative',
        f'  "scope"      - one of: {", ".join(SCOPES)}',
        '  "confidence" - high, medium or low',
        "",
        "Give the rule, not a description of the diff. If the edit is too "
        "small or ambiguous to support a rule, say so in `why` and set "
        "confidence to low -- inventing a rule teaches the next draft "
        "something false.",
    ])


def apply_analysis(lesson: Lesson, raw: dict) -> Lesson:
    """Attach an analysis to a detected edit, validating what came back."""
    scope = str(raw.get("scope", "")).strip().lower()
    confidence = str(raw.get("confidence", "")).strip().lower()
    return Lesson(
        course=lesson.course, draft=lesson.draft, when=lesson.when,
        tags=lesson.tags, removed=lesson.removed, added=lesson.added,
        why=str(raw.get("why", "")).strip(),
        instead=str(raw.get("instead", "")).strip(),
        # An unknown scope is dropped rather than stored: a free-text scope
        # defeats the point of a closed list.
        scope=scope if scope in SCOPES else "",
        confidence=confidence if confidence in ("high", "medium", "low") else "")
