"""Course content that is not a file: Canvas Pages, and quiz metadata.

The material collector only ever looked at FILES. A professor who writes a
worked example directly into a Canvas Page, as ECO-1010 did four times, posts
content that no fetch ever saw and no note ever covered -- while the tool
reported the course fully written up, because every FILE was.

Quiz QUESTIONS are deliberately not here. Canvas serves them only during an
attempt and returns 403 to a student otherwise, so what is recorded is the
metadata a student can actually see. Recording the title and question count
truthfully is worth more than an empty file that looks like coverage.
"""
from __future__ import annotations

import re
from html import unescape

# Long enough to be content rather than a stub like "See the attached deck".
MIN_PAGE_CHARS = 120

# A page can be BELOW that and still be assigned work: ECO-1010's "How To:
# Linear Curves" is nothing but a link to an outside tutorial, and the
# syllabus lists calculating the slope of a linear function as a required
# skill. Dropping it for being short would lose an assigned resource, so a
# short page that carries a link is kept and labelled as a pointer.
#
# Read from the HREF, not from the visible text. The real page happens to
# show its URL as the link text, but a page reading "click here" carries the
# same assigned resource and would otherwise be dropped in silence.
HREF = re.compile(r'href="(https?://[^"]+)"', re.I)

# Canvas injects its own stylesheet and script into every page body.
CHROME = re.compile(r"instructure-uploads\.s3\.amazonaws\.com|/dp_app\.(css|js)", re.I)


def html_to_text(body: str) -> str:
    """Readable text from a Canvas HTML body, keeping list and row breaks."""
    text = re.sub(r"<(script|style)[^>]*>.*?</\1>", " ", body or "", flags=re.S | re.I)
    text = re.sub(r"<br\s*/?>", "\n", text, flags=re.I)
    text = re.sub(r"</(p|div|li|tr|h[1-6])>", "\n", text, flags=re.I)
    text = re.sub(r"</t[dh]>", "\t", text, flags=re.I)
    text = re.sub(r"<li[^>]*>", "  - ", text, flags=re.I)
    text = unescape(re.sub(r"<[^>]+>", "", text))
    text = text.replace("\xa0", " ")
    lines = [re.sub(r"[ \t]+$", "", ln.strip()) for ln in text.splitlines()]
    return "\n".join(ln for ln in lines if ln)


def page_documents(client, course_id: str) -> list[tuple[str, str]]:
    """(filename, text) for every Canvas Page with real content."""
    from .canvas_client import CanvasError, CanvasPermissionError

    documents: list[tuple[str, str]] = []
    try:
        listing = list(client.paginate(f"/api/v1/courses/{course_id}/pages"))
    except (CanvasError, CanvasPermissionError):
        return documents
    for page in listing:
        try:
            full = client.get(f"/api/v1/courses/{course_id}/pages/{page['url']}")
        except (CanvasError, CanvasPermissionError):
            continue
        body = full.get("body") or ""
        text = html_to_text(body)
        links = [u for u in HREF.findall(body) if not CHROME.search(u)]
        pointer = len(text) < MIN_PAGE_CHARS
        if pointer and not links:
            continue
        title = (full.get("title") or page.get("url") or "page").strip()
        header = (f"# Canvas Page: {title}\n"
                  f"# updated {full.get('updated_at') or 'unknown'}\n"
                  f"# not a file -- this content exists only as a Canvas page\n")
        if pointer:
            header += ("# POINTER: this page holds no text of its own, only the "
                       "link(s) below.\n")
            text = "\n".join(f"- {url}" for url in links)
        documents.append((f"{_safe(title)} (page).txt", header + "\n" + text))
    return documents


def quiz_documents(client, course_id: str) -> list[tuple[str, str]]:
    """(filename, text) for the course's quizzes -- metadata only.

    One file for all of them, because a quiz whose questions cannot be read is
    a pointer, not a document, and one pointer per file would read on the
    dashboard as a pile of covered material that nobody can actually study.
    """
    from .canvas_client import CanvasError, CanvasPermissionError

    try:
        quizzes = list(client.paginate(f"/api/v1/courses/{course_id}/quizzes"))
    except (CanvasError, CanvasPermissionError):
        return []
    if not quizzes:
        return []

    lines = ["# Canvas quizzes",
             "# Canvas serves quiz QUESTIONS only during an attempt and returns",
             "# 403 otherwise, so the questions below are NOT recorded -- only",
             "# what a student can see without opening the quiz.",
             ""]
    for quiz in sorted(quizzes, key=lambda q: str(q.get("title") or "")):
        description = html_to_text(quiz.get("description") or "")
        lines.append(f"{quiz.get('title')}")
        lines.append(f"    type: {quiz.get('quiz_type')}   "
                     f"questions: {quiz.get('question_count')}   "
                     f"points: {quiz.get('points_possible')}")
        if quiz.get("due_at"):
            lines.append(f"    due: {quiz['due_at']}")
        if description:
            for line in description.splitlines():
                lines.append(f"    {line}")
        lines.append("")
    return [("Canvas quizzes (metadata).txt", "\n".join(lines))]


def _safe(name: str) -> str:
    """A filename that keeps the title readable but cannot escape its folder."""
    return re.sub(r"[/\\:]+", "-", name).strip() or "untitled"


_CODE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._ -]{0,63}")


def path_code(course: dict) -> str:
    """The course code as a folder or file-name segment, or the course id.

    An instructor types the code into Canvas course settings with no
    character limit, and four writers build paths from it. A code that is
    not a bare segment -- a separator, a leading dot, `..`, over 64 chars --
    would let the nightly sweep write outside data/ (security review
    2026-09-11), so it is replaced by the id, which is always safe."""
    code = course.get("course_code") or ""
    if _CODE.fullmatch(code) and ".." not in code:
        return code
    return str(course["id"])
