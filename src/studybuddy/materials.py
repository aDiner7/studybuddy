"""Finding newly posted lecture material.

Slides arrive either as course files or as `File` items inside modules -- and on
some courses the Files tab is denied with 403 while the same PDF is reachable
through a module, so both routes are tried.

This module only FINDS and FETCHES. Notes, cliff notes and quizzes are generated
in-session by Claude Code rather than by an unattended API call: that keeps the
running cost at zero, which matters for a tool whose entire purpose is to cost
less than it saves. See docs/DECISIONS.md.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, datetime, timedelta

# Extensions a lecture deck actually arrives as. .xlsx is here because a
# worked example is sometimes a spreadsheet -- ECO-1010 posted its monopoly
# example that way, and it was skipped silently for not being a deck.
MATERIAL_SUFFIXES = (".pdf", ".pptx", ".ppt", ".key", ".docx", ".xlsx")

# Names that are course admin rather than lecture content.
NOT_MATERIAL = re.compile(
    r"syllab|roster|greensheet|logo|banner|rubric|template|"
    r"gradebook|attendance|permission|consent",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class Material:
    file_id: str
    course_code: str
    name: str
    url: str
    updated_at: str | None


class LectureNames:
    """Which names can be lecture material. The url check stays in
    is_lecture_material: a content_details preview has no download URL yet,
    and must still be able to say 'this one is worth fetching'."""

    @staticmethod
    def might_be(file_object: dict) -> bool:
        if file_object.get("locked_for_user"):
            return False
        name = (file_object.get("display_name") or "").strip()
        if not name.lower().endswith(MATERIAL_SUFFIXES):
            return False
        return not NOT_MATERIAL.search(name)


def is_lecture_material(file_object: dict) -> bool:
    """Whether a Canvas file looks like lecture content we can actually fetch.

    Locked and empty-url files are excluded here rather than at download, for
    the same reason as syllabus sourcing: Canvas LISTS files it will not serve,
    and handing one to requests raises MissingSchema.
    """
    if not (file_object.get("url") or "").strip():
        return False
    return LectureNames.might_be(file_object)


def new_materials(by_course: dict[str, list[dict]], seen: set[str]) -> list[Material]:
    """Lecture material not reported before, across every course.

    A file re-uploaded under a new id IS reported again. That is deliberate: the
    content may have been revised, and silently skipping it would hide a
    corrected deck.
    """
    found: list[Material] = []
    for course_code, files in by_course.items():
        for file_object in files:
            if not is_lecture_material(file_object):
                continue
            if str(file_object["id"]) in seen:
                continue
            found.append(Material(
                file_id=str(file_object["id"]),
                course_code=course_code,
                name=file_object.get("display_name") or "",
                url=file_object.get("url") or "",
                updated_at=file_object.get("updated_at"),
            ))
    return found


_NAME_DATE = re.compile(r"^(\d{2})[_-](\d{2})[_-](\d{2})[_-]")


def date_from_name(name: str) -> str:
    """`26_02_10_03-Arrays.pdf` -> `2026-02-10`, or "".

    A fallback for material Canvas can no longer serve -- a concluded course
    disappears from the API, taking its upload timestamps with it, and the
    instructor's own yy_mm_dd prefix is then the only date left. Inference,
    not a Canvas fact, which is why it is a separate function and not folded
    into the Material dataclass.
    """
    found = _NAME_DATE.match(name.strip())
    if not found:
        return ""
    year, month, day = (int(part) for part in found.groups())
    if not (1 <= month <= 12 and 1 <= day <= 31):
        return ""
    return f"20{year:02d}-{month:02d}-{day:02d}"


def posted_date(material: Material) -> str:
    """The day Canvas says the material was posted, as an ISO date, or "".

    This is the date a READER wants: `week_bucket` rounds to the Monday, which
    is right for grouping a digest and wrong on a lecture card.
    """
    if not material.updated_at:
        return date_from_name(material.name)
    try:
        return datetime.fromisoformat(
            material.updated_at.replace("Z", "+00:00")).date().isoformat()
    except ValueError:
        return date_from_name(material.name)


def week_bucket(material: Material) -> str:
    """Monday of the week the material was posted, for a weekly digest."""
    if not material.updated_at:
        return "unknown"
    try:
        when = datetime.fromisoformat(
            material.updated_at.replace("Z", "+00:00")
        ).date()
    except ValueError:
        return "unknown"
    return (when - timedelta(days=when.weekday())).isoformat()


def collect(client, courses) -> dict[str, list[dict]]:
    """Every file reachable for each course, via Files then modules.

    Mirrors syllabus sourcing: the Files tab is denied outright on some courses,
    and on others simply holds nothing while a module holds the slides.
    """
    from .canvas_client import CanvasError, CanvasPermissionError, ModuleFiles
    from .coursework import path_code

    by_course: dict[str, list[dict]] = {}
    for course in courses:
        code = path_code(course)
        files: list[dict] = []
        try:
            files = client.files(course["id"])
        except (CanvasError, CanvasPermissionError):
            files = []
        if not files:
            try:
                files = [
                    f for f in ModuleFiles.files(
                        client, client.modules(course["id"]), LectureNames.might_be)
                    if is_lecture_material(f)
                ]
            except (CanvasError, CanvasPermissionError):
                pass
        by_course[code] = files
    return by_course
