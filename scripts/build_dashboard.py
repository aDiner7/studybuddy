"""Build a self-contained dashboard from local data.

    PYTHONPATH=src python scripts/build_dashboard.py [--open]

Writes data/cache/dashboard.html: one file, no server, no external requests, no
auth surface. It is regenerated from the extracts and Canvas on every run, so it
cannot drift from the data -- and it works with the laptop offline.

Sections that have no data say so and say WHY, rather than rendering an empty
box that looks like a bug.
"""
from __future__ import annotations

import html
import json
import re
from email.utils import parsedate_to_datetime
import os
import sys
from datetime import date, datetime
from pathlib import Path

from studybuddy.platform import open_file
from studybuddy.calendar_sync import CurrentCourse, class_events
from studybuddy.dashboard import (course_key, display_name, due_countdown,
    due_tier, is_due_soon, previous_class,
    credit_summary, day_deadlines, day_schedule, next_up, short_room,
    upcoming_deadlines,
    week_schedule,
)
from studybuddy.attendance import (allowance_in, attended_percent,
                                     estimated_absences, remaining)
from studybuddy.deadlines import deadline_events, split_source
from studybuddy.gpa import (GradePoints, cumulative, letter_for, max_cumulative,
                       next_letter, points_for, term_gpa)
from studybuddy.syllabus_score import points_score, syllabus_score
from studybuddy.mail import (
    by_importance, clean_subject, dedupe, gmail_link, read_digest, sender_name,
)
from studybuddy.exams import LEVELS
from studybuddy.extract.syllabus import EXTRACT_DIR, load_extract
from studybuddy.lectures import week_of
from studybuddy.notes import (group_by_course, last_covered, lecture_rank,
                                note_blocks, parse_note, parse_quiz,
                                recording_tag)
from studybuddy.review import (due_reviews, upcoming_review, week_groups,
                          week_number, week_title)

sys.path.insert(0, str(Path(__file__).resolve().parent))
from pending_notes import pending as pending_material  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]

DISCARD_FILE = ROOT / "data" / "cache" / "discarded-recordings.json"
DISCARD_SHOWN_DAYS = 14


def discarded_recordings() -> list[dict]:
    try:
        return list(json.loads(DISCARD_FILE.read_text())["discarded"])
    except (OSError, ValueError, KeyError, TypeError):
        return []
CREDITS_FILE = ROOT / "data" / "course-credits.json"
GPA_FILE = ROOT / "data" / "gpa.json"
INSTRUCTORS_FILE = ROOT / "data" / "course-instructors.json"
SYLLABUS_TEXT_DIR = ROOT / "data" / "cache" / "syllabus_text"


def homework_drafts(today: date | None = None,
                    submitted: set[str] | frozenset[str] = frozenset()) -> list[dict]:
    """Uploaded homework drafts still worth opening, soonest deadline first.

    Written by scripts/upload_drafts.py. A draft that has not been uploaded has
    no entry and simply does not appear -- the section is evidence of work that
    exists in Drive, not a to-do list of work that might.

    A draft clears itself once its deadline has passed or its assignment is
    submitted on Canvas (`submitted` is the set of Canvas URLs handed in):
    either way there is nothing left to do with it. The registry entry and
    the Doc are kept; only the row goes, on the same day Due next drops the
    deadline. Due today still shows, and an undated draft has no deadline to
    pass.
    """
    path = Path(os.environ.get("HOMEWORK_DOCS_PATH",
                               ROOT / "data" / "homework-docs.json"))
    if not path.exists():
        return []
    try:
        entries = json.loads(path.read_text()).get("drafts", {})
    except json.JSONDecodeError:
        return []
    rows = [r for r in entries.values()
            if r.get("canvas") not in submitted and not _due_passed(r, today)]
    # Soonest deadline first, undated last -- the same order Due next uses, so
    # the two lists on one page cannot disagree about what is urgent. Sorted on
    # due_iso (a real timestamp) rather than the display string: the display
    # form begins with a weekday once reformatted, and sorting on that would
    # order the page alphabetically by day name.
    rows.sort(key=lambda r: (not r.get("due_iso"), r.get("due_iso") or ""))
    return rows


def _due_passed(row: dict, today: date | None) -> bool:
    """Whether the draft's deadline fell before today. Undated never passes."""
    if today is None:
        return False
    try:
        return datetime.fromisoformat(row.get("due_iso") or "").date() < today
    except ValueError:
        return False


EXAM_REGISTRY = ROOT / "data" / "exam-docs.json"


def mock_exams() -> list[dict]:
    """Registered mock papers, soonest exam first. Written by add_exam.py."""
    path = Path(os.environ.get("STUDYBUDDY_EXAM_REGISTRY", EXAM_REGISTRY))
    try:
        entries = json.loads(path.read_text()).get("exams") or {}
    except (OSError, ValueError):
        return []
    return sorted(entries.values(), key=lambda r: r.get("date") or "9999")


def exam_rows(rows: list[dict]) -> tuple[list[str], dict[str, int]]:
    """Three papers per exam, as rows for the Review card, with a count per
    course for its tabs.

    The coverage line is the part that earns the space: "Chapters 5-7" is
    what to revise, and "coverage not stated" is a prompt to ask the
    professor before spending an evening on the wrong half of the course.
    A stale row says so -- the papers were written before a lecture that is
    on the exam, and the next session rewrites them.
    """
    items: list[str] = []
    counts: dict[str, int] = {}
    for row in rows:
        code = row.get("course", "")
        counts[code] = counts.get(code, 0) + 1
        try:
            when = f"{date.fromisoformat(row.get('date') or ''):%a %d %b}"
        except ValueError:
            when = "no date"
        if row.get("covers"):
            coverage = row["covers"]
            if row.get("cumulative") is True:
                coverage += ", cumulative"
        elif row.get("cumulative") is True:
            coverage = "cumulative"
        elif row.get("cumulative") is False:
            coverage = "not cumulative"
        else:
            coverage = "coverage not stated — assumed everything since the last exam"
        note = ""
        if row.get("stale"):
            note = ("<p class=vmemo>There is new material since these were "
                    "written; the next session rewrites them.</p>")
        # The three papers as text actions, the shape every Classes row uses.
        links = "".join(
            f"<a href='{esc(row.get(level, ''))}' target=_blank "
            f"rel='noopener noreferrer'>{level.replace('-', ' ')}</a>"
            # "easy": papers registered before the tiers changed on
            # 2026-09-04 keep their links until the brief is re-staged.
            for level in ("easy", *LEVELS) if row.get(level))
        items.append(
            f"<div class='wk c-{esc(code)}'>"
            + card_head(code, row.get("title", "(untitled)"), when)
            + f"<div class=wksum><p>{esc(coverage)}</p>{note}</div>"
            f"<div class=wkact>{links}</div></div>")
    return items, counts


def course_docs() -> dict:
    """Course code -> its combined "every lecture" Doc, when one is uploaded.

    Separate from the per-week links: this is the print-before-a-final
    document, and it only appears once someone has actually uploaded one.
    """
    # Overridable so a test never has to write the real registry. The first
    # version of that test clobbered it, losing the documented empty state.
    path = Path(os.environ.get("COURSE_DOCS_PATH",
                               ROOT / "data" / "course-docs.json"))
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text()).get("docs", {})
    except json.JSONDecodeError:
        return {}


def week_docs() -> dict:
    """`COURSE/<monday>` -> that week's "lectures of the week" Doc, when
    uploaded. Its own registry rather than note frontmatter: a week Doc
    belongs to several notes."""
    path = Path(os.environ.get("WEEK_DOCS_PATH",
                               ROOT / "data" / "week-docs.json"))
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text()).get("docs", {})
    except json.JSONDecodeError:
        return {}


def course_credits() -> dict:
    """Course code -> credits, or {} when the file is missing or malformed."""
    try:
        return json.loads(CREDITS_FILE.read_text()).get("credits") or {}
    except (OSError, ValueError, AttributeError):
        return {}


def credit_groups() -> dict:
    """Units that count as ONE grade on the GPA -- YU's morning session."""
    try:
        return json.loads(CREDITS_FILE.read_text()).get("groups") or {}
    except (OSError, ValueError, AttributeError):
        return {}


def instructor_overrides() -> dict:
    """Hand-entered professors, or {} when the file is missing or malformed.

    An entry here WINS over the derived one: it is both the way to fill a
    course with no syllabus and the way to correct a bad match.
    """
    try:
        raw = json.loads(INSTRUCTORS_FILE.read_text()).get("instructors") or {}
    except (OSError, ValueError, AttributeError):
        return {}
    return {code: entry for code, entry in raw.items()
            if isinstance(entry, dict) and entry.get("email")}


def syllabus_text(full_code: str) -> str:
    """Every scrap of this course's own text that might name its professor.

    Both stores are read because neither is complete: the extracted syllabus
    is absent for most courses, and POL-1101's address lives only in a course
    material file. Keyed on the BARE code for syllabus_text (which drops the
    section) and the full code for material (which keeps it).
    """
    bare = "-".join(full_code.split("-")[:2])
    parts = []
    for path in (sorted(SYLLABUS_TEXT_DIR.glob(f"{bare}*.txt"))
                 + sorted((MATERIAL_DIR / full_code).glob("*.txt"))):
        try:
            parts.append(path.read_text(errors="ignore"))
        except OSError:
            continue
    return "\n".join(parts)
# DASHBOARD_OUT lets a test build into its own file: the suite's tests each
# build the page and read it back, and two of them (or two sessions) sharing
# this one path raced each other into flakes.
OUT = Path(os.environ.get("DASHBOARD_OUT", ROOT / "data" / "cache" / "dashboard.html"))
NOTES_DIR = ROOT / "data" / "notes"
DRAFT_DIR = ROOT / "data" / "drafts"


def needs_you_by_canvas() -> dict[str, str]:
    """Canvas URL -> what the assignment needs from Ari before anyone can start.

    Read off the staged briefs, where a drafting session writes
    `- **Needs you:** ...` when it finds an assignment only Ari can begin -- a
    proposal asking what HE wants to research. Keyed on the Canvas URL because
    that is the one field a deadline event and a brief both carry. Drafted or
    not: the note is about the assignment, and "you had to pick this" stays
    true after the pick.
    """
    from studybuddy.homework import brief_fields, needs_you
    folder = Path(os.environ.get("HOMEWORK_DRAFT_DIR", DRAFT_DIR))
    found: dict[str, str] = {}
    for path in sorted(folder.glob("*.md")) if folder.exists() else []:
        text = path.read_text()
        reason, url = needs_you(text), brief_fields(text).get("Canvas", "")
        if reason and url:
            found[url] = reason
    return found


def needs_note(reason: str) -> str:
    """The line under a deadline's title when the assignment waits on Ari.

    One sentence, in the words the session wrote. Rendered once here and once
    in LIVE_JS, because the live pass replaces the baked rows.
    """
    return f"<div class=needs>Needs you to begin: {esc(reason)}.</div>"


NO_REASON_RECORDED = ("staged but not drafted yet, no reason recorded. Tell a "
                      "session to draft it, or say what it is waiting on")


def not_drafted_by_canvas(known: dict[str, str]) -> dict[str, str]:
    """Canvas URL -> why nothing was drafted: `known` (the reasons Canvas
    gave, from `undraftable_reason`) plus a generic line for every STAGED
    brief that is neither drafted nor flagged `Needs you`.

    Ari's rule: an assignment that was not drafted says why on the dashboard.
    `needs_you_by_canvas` covers the briefs a session looked at and flagged;
    this covers the ones nobody looked at. Three FYWR briefs sat that way for
    a day and their deadlines showed as if nothing was owed.

    A known reason WINS over the generic one. homework_prep leaves a brief
    staged by an earlier run in place when its assignment later turns
    undraftable, and "no reason recorded" would then bury the real reason.
    """
    from studybuddy.homework import brief_fields, draft_is_ready, needs_you
    folder = Path(os.environ.get("HOMEWORK_DRAFT_DIR", DRAFT_DIR))
    found = dict(known)
    for path in sorted(folder.glob("*.md")) if folder.exists() else []:
        text = path.read_text()
        url = brief_fields(text).get("Canvas", "")
        if url and not draft_is_ready(text) and not needs_you(text):
            found.setdefault(url, NO_REASON_RECORDED)
    return found


def not_drafted_note(reason: str) -> str:
    """The line under a deadline nothing was drafted for. Same class as the
    needs-you note, so the two read as one kind of thing: why there is no
    draft. Mirrored in LIVE_JS."""
    return f"<div class=needs>Not drafted: {esc(reason)}.</div>"


DRAFTED = "<span class=drafted>Draft ready</span>"
DRAFTS_NOTE = ("Drafts, not submissions. Nothing here has been handed in — open "
               "the draft, check it against the Canvas page, and submit it "
               "yourself.")


def drafts_by_canvas(rows: list[dict]) -> dict[str, dict]:
    """Canvas URL -> the uploaded draft for that assignment.

    Only a row with something in Drive counts: a registry row waiting on Ari
    has no Doc, and its note comes from needs_you_by_canvas(). A row with no
    Canvas URL keys on its Doc URL, which matches no deadline and so always
    renders as its own row. Order is homework_drafts()'s -- dated first,
    undated last -- and the rows no deadline claims are appended in it.
    """
    out: dict[str, dict] = {}
    for r in rows:
        if not (r.get("doc") or r.get("sheet") or r.get("pdf") or r.get("source")):
            continue
        key = (r.get("canvas") or r.get("doc") or r.get("sheet") or r.get("pdf")
               or r.get("source"))
        out[key] = {"doc": r.get("doc", ""), "sheet": r.get("sheet", ""),
                    "pdf": r.get("pdf", ""), "tex": r.get("tex", ""),
                    "source": r.get("source", ""),
                    "source_name": r.get("source_name", ""),
                    "title": r.get("title") or "(untitled)",
                    "course": r.get("course", ""),
                    "due_iso": r.get("due_iso", ""), "canvas": r.get("canvas", "")}
    return out


def draft_links(d: dict | None) -> str:
    """`workbook · open draft`, or "" when nothing is uploaded.

    The workbook (or the PDF of a LaTeX draft) first: on that assignment it
    IS the submission, and the Doc beside it is only the working and the
    caveats. Mirrored by draftLinks() in LIVE_JS.
    """
    if not d:
        return ""
    links = []
    if d.get("source"):
        links.append(f"<a class='src draft' href='{esc(d['source'])}' target=_blank "
                     f"rel='noopener noreferrer'>{esc(d.get('source_name') or 'file')}</a>")
    if d.get("pdf"):
        links.append(f"<a class='src draft' href='{esc(d['pdf'])}' target=_blank "
                     "rel='noopener noreferrer'>PDF</a>")
    if d.get("tex"):
        links.append(f"<a class='src draft' href='{esc(d['tex'])}' target=_blank "
                     "rel='noopener noreferrer'>.tex</a>")
    if d.get("sheet"):
        links.append(f"<a class='src draft' href='{esc(d['sheet'])}' target=_blank "
                     "rel='noopener noreferrer'>workbook</a>")
    if d.get("doc"):
        links.append(f"<a class='src draft' href='{esc(d['doc'])}' target=_blank "
                     "rel='noopener noreferrer'>open draft</a>")
    return " · ".join(links)


def claim_drafts(events: list, drafts: dict[str, dict]) -> dict[str, str]:
    """Event uid -> registry key of the draft it claims. Each draft at most once.

    Two passes. First by Canvas URL, the one field a deadline and the
    registry both carry: an event WITH a URL claims the draft under it or
    nothing, because the URL is the assignment's identity and a draft under
    another URL is another assignment's. Then the events written before
    links existed, which have no URL: each claims a draft of the same
    course, title and due date, and only when the match is one-to-one:
    two candidate drafts, or two such events on one day, leave the rows
    undrafted rather than guess, and the draft renders as its own row.
    Resolved over EVERY upcoming deadline, not the ten the card shows: an
    owner past the tenth row still owns its draft. Mirrored by
    claimDrafts() in LIVE_JS.
    """
    claimed: dict[str, str] = {}
    taken: set[str] = set()
    unlinked: dict[tuple, list] = {}
    for event in events:
        url = split_source(event.description)[1]
        if url:
            if url in drafts and url not in taken:
                claimed[event.uid] = url
                taken.add(url)
        else:
            key = (code_of(event), event.summary.split("— ", 1)[-1],
                   event.start.date().isoformat())
            unlinked.setdefault(key, []).append(event)
    for (code, title, day), twins in unlinked.items():
        found = [key for key, d in drafts.items()
                 if key not in taken and d.get("course") == code
                 and d.get("title") == title and (d.get("due_iso") or "")[:10] == day]
        if len(twins) == 1 and len(found) == 1:
            claimed[twins[0].uid] = found[0]
            taken.add(found[0])
    return claimed


def deadline_row(event, today: date, needs: dict[str, str],
                 undrafted: dict[str, str], chat: dict[str, str],
                 d: dict | None = None) -> str:
    """One Assignments row for a calendar deadline: when / what / who / where.

    Inside the week the row becomes a red block and carries the countdown in
    words beside the date. A draft uploaded for the assignment (matched on
    the Canvas URL, the one field a deadline and the registry both carry)
    puts `Draft ready` after the title and the draft's links first in the
    where column; `d` is that draft, from claim_drafts(), or None.
    Mirrored in LIVE_JS: the live pass REPLACES these rows, so
    a rule applied here alone would survive exactly until the calendar
    answered.
    """
    code = code_of(event)
    title = event.summary.split("— ", 1)[-1]
    soon = is_due_soon(event.start.date(), today)
    tier = due_tier(event.start.date(), today)
    url = split_source(event.description)[1]
    # An event with no link borrows its draft's Canvas URL, so the row still
    # offers the page and the chat link.
    description = event.description
    if not url and d and d.get("canvas"):
        description = f"{event.description or ''}\n{d['canvas']}"
        url = d["canvas"]
    where = " · ".join(part for part in (
        draft_links(d),
        due_where(description, title, named(code), code, chat.get(url, ""))
    ) if part)
    return (f"<div class='row c-{esc(code)}{f' soon due-{tier}' if soon else ''}'>"
            f"<div class=when>{event.start:%a %d %b}</div>"
            + (f"<div class=cd>{esc(due_countdown(event.start.date(), today))}"
               f"</div>" if soon else "")
            + f"<div class=what>{esc(title)}{DRAFTED if d else ''}"
            + (needs_note(needs[url]) if url in needs else
               not_drafted_note(undrafted[url]) if url in undrafted else "")
            + "</div>"
            f"<div class=who>{esc(named(code))}</div>"
            f"<div class=where>{where}</div></div>")


def draft_row(d: dict, chat: str = "") -> str:
    """An uploaded draft no deadline row claimed: undated in Canvas, or with
    no calendar event. Same shape as deadline_row(), so the reader learns one
    row; `no date` rather than an empty column, because a blank date reads
    as a bug. Mirrored by draftRow() in LIVE_JS.
    """
    code = d.get("course", "")
    title = d.get("title") or "(untitled)"
    try:
        when = f"{datetime.fromisoformat(d.get('due_iso') or ''):%a %d %b}"
    except ValueError:
        when = "no date"
    desc = f"\n{d['canvas']}" if d.get("canvas") else ""
    where = " · ".join(part for part in (
        draft_links(d), due_where(desc, title, named(code), code, chat)) if part)
    return (f"<div class='row c-{esc(code)}'>"
            f"<div class=when>{esc(when)}</div>"
            f"<div class=what>{esc(title)}{DRAFTED}</div>"
            f"<div class=who>{esc(named(code))}</div>"
            f"<div class=where>{where}</div></div>")
MATERIAL_DIR = ROOT / "data" / "cache" / "material"
TOKEN_STATUS = ROOT / "data" / "cache" / "canvas-token.json"


def token_notice(today, path: Path = TOKEN_STATUS) -> str:
    """The one failure that takes every Canvas stage down at once.

    rotate_token.py writes when the token dies and why renewal failed, if it
    did. Silent while renewal is working: the token is always more than a
    week out then. Loud, at the top of the page, the moment it is not.
    """
    try:
        status = json.loads(path.read_text())
    except (OSError, ValueError):
        return ""
    error = status.get("error")
    unreachable = status.get("unreachable")
    expires = status.get("expires_at")
    left = None
    if expires:
        left = (datetime.fromisoformat(expires.replace("Z", "+00:00")).date() - today).days
    if not error and (left is None or left > 7):
        if unreachable:
            # The network, not the token. Cached data, no alarm, no new token.
            return (f"<div class='note'>Canvas was unreachable at the last check "
                    f"({esc(unreachable)}), so every Canvas stage ran on cached data.</div>")
        return ""
    fix = ("Run <code>./scripts/set_canvas_token.sh</code> to paste a new one; "
           "until then every Canvas stage runs on stale data.")
    if left is not None and left < 0:
        what = f"Canvas token expired on {esc(expires[:10])}."
    elif left is not None:
        when = "today" if left == 0 else "tomorrow" if left == 1 else f"in {left} days"
        what = (f"Canvas token expires {when} ({esc(expires[:10])}) and StudyBuddy could "
                f"not renew it" + (f": {esc(error or unreachable)}" if error or unreachable else "") + ".")
    else:
        what = f"Canvas token check failed: {esc(error)}."
    return f"<div class='note alarm' role=alert>{what} {fix}</div>"


FONTS = ""     # the system sans, since the no-boxes skin of 2026-09-13; no webfont


def _tico(body: str) -> str:
    """One nav icon. Outlines on currentColor, so the checked tab's ink
    colour carries the icon too (Ari, 2026-09-15: the phone bar is icons
    over names). Hidden above 720px, where the nav is words."""
    return ("<svg class=tico viewBox='0 0 24 24' fill=none stroke=currentColor stroke-width=1.6 "
            "stroke-linecap=round stroke-linejoin=round aria-hidden=true>" + body + "</svg>")


TABICON = {
    "now": _tico("<path d='M3.2 10.4 12 3.3l8.8 7.1V20a1 1 0 0 1-1 1h-4.6v-6.1H8.8V21H4.2a1 1 0 0 1-1-1z'/>"),
    "week": _tico("<rect x='3.4' y='5.2' width='17.2' height='15.6' rx='2.6'/>"
                  "<path d='M3.4 10.1h17.2M8.4 3.2v4M15.6 3.2v4'/>"),
    "work": _tico("<rect x='4.2' y='4.6' width='15.6' height='16.2' rx='3'/>"
                  "<path d='M9 4.6V3.9a.8.8 0 0 1 .8-.8h4.4a.8.8 0 0 1 .8.8v.7'/>"
                  "<path d='m8.7 13.2 2.4 2.4 4.4-4.7'/>"),
    "review": _tico("<rect x='3.2' y='6.4' width='13.4' height='14.4' rx='2.8'/>"
                    "<path d='M7.4 3.2h9a4.4 4.4 0 0 1 4.4 4.4v9'/>"),
    "classes": _tico("<path d='M12 6.7C10.4 5.2 8.5 4.5 6 4.4a1 1 0 0 0-1 1v12.2a1 1 0 0 0 1 1"
                     "c2.5.1 4.4.8 6 2.3 1.6-1.5 3.5-2.2 6-2.3a1 1 0 0 0 1-1V5.4a1 1 0 0 0-1-1"
                     "c-2.5.1-4.4.8-6 2.3z'/><path d='M12 6.7v14.2'/>"),
    "status": _tico("<path d='M5 20.4V12.2'/><path d='M12 20.4V4.6'/><path d='M19 20.4v-5.6'/>"),
}

CSS = """
:root{
  --ground:#f5f5f7; --surface:#fff; --sunk:#f2f2f7;
  --ink:#000; --dim:#6c6c70; --line:#c6c6c8;
  --accent:#0040dd; --brass:#c93400; --clear:#20803a;
  /* The Apple-like surfaces. A hairline rather than a drawn border, and two
     shadows: one at rest, one under the pointer. Both carry an offset and a
     blur, so the card reads as lifted rather than haloed. */
  --hairline:rgba(0,0,0,.08); --track:rgba(120,120,128,.12);
  --shadow-1:0 1px 1px rgba(0,0,0,.03),0 1px 3px rgba(0,0,0,.05);
  --shadow-2:0 2px 6px rgba(0,0,0,.05),0 12px 28px -10px rgba(0,0,0,.14);
  --pill:#fff; --blur:20px; --grain:.035; --grain-blend:multiply;
  /* The Next-class fill. Lit from the top in light; in dark the same accent
     is a pale blue that white type cannot read on (2.8:1), so the dark fill
     is the accent pulled toward black: 6.4:1 at the top, 8.9:1 below. */
  --next-top:color-mix(in srgb,var(--accent) 86%,#fff); --next-bot:var(--accent);
  color-scheme:light;
  --dur:260ms; --dur-s:180ms; --ease-out:cubic-bezier(.22,1,.36,1);
  /* The urgent red, and the wash behind it. Ari, 2026-09-07: the old
     near-white washes did not pop in light mode, so each wash is a real
     fill now and the text is pulled toward black to pay for it: 6.0:1
     on the wash, 9.5:1 on white. The secondary grey inside these blocks
     is re-pointed in .row.soon, because --dim falls to 3.1:1 here. */
  --urgent:#8e0009; --urgent-wash:#ffb9c0; --urgent-edge:#e8808a;
  /* The two cooler tiers of the same block: one or two days out, then the
     rest of the week. Red, orange, yellow; each text colour is measured
     above 4.5:1 on its wash in both themes (5.5:1 and 7.3:1 here). */
  --near:#8a2a00; --near-wash:#ffc09a; --near-edge:#e8905a;
  --week:#5e3d00; --week-wash:#ffdc6e; --week-edge:#d9ae2e;
  --soon-dim:#46464b;
  /* One per class, by position in the sorted class list. Apple's
     ACCESSIBLE variants, not the vivid ones: measured as text on
     white, systemGreen is 2.22:1 and systemOrange 2.20:1, both far
     under the 4.5:1 floor. These clear it in both themes. */
  --c1:#0040dd; --c2:#20803a; --c3:#3634a3; --c4:#c93400;
  --c5:#d30f45; --c6:#8944ab; --c7:#0071a4; --c8:#d70015;
  --sans:-apple-system,BlinkMacSystemFont,"Inter","Segoe UI",Roboto,sans-serif;
  --mono:"IBM Plex Mono",ui-monospace,SFMono-Regular,monospace;
  --display:var(--sans);
  accent-color:var(--accent);
}
:root:not([data-theme="light"]){@media(prefers-color-scheme:dark){
  --ground:#000; --surface:#1c1c1e; --sunk:#2c2c2e;
  --ink:#fff; --dim:#98989f; --line:#38383a; --soon-dim:#98989f;
  --accent:#409cff; --brass:#ffb340; --clear:#30db5b;
  --urgent:#ff6961; --urgent-wash:#2a1416; --urgent-edge:#5c2b2f;
  --near:#ff8f5c; --near-wash:#2a1911; --near-edge:#5c3826;
  --week:#ffb340; --week-wash:#2a2010; --week-edge:#5c4520;
  --c1:#409cff; --c2:#30db5b; --c3:#7d7aff; --c4:#ffb340;
  --c5:#ff6482; --c6:#da8fff; --c7:#5de6ff; --c8:#ff6961;
  --hairline:rgba(255,255,255,.09); --track:rgba(120,120,128,.24);
  --shadow-1:0 0 0 1px rgba(255,255,255,.04),0 1px 2px rgba(0,0,0,.6);
  --shadow-2:0 0 0 1px rgba(255,255,255,.05),0 14px 32px -12px rgba(0,0,0,.9);
  --pill:#636366; --grain:.06; --grain-blend:screen;
  --next-top:color-mix(in srgb,var(--accent) 62%,#000);
  --next-bot:color-mix(in srgb,var(--accent) 48%,#000); color-scheme:dark;
}}
:root[data-theme="dark"]{
  --ground:#000; --surface:#1c1c1e; --sunk:#2c2c2e;
  --ink:#fff; --dim:#98989f; --line:#38383a; --soon-dim:#98989f;
  --accent:#409cff; --brass:#ffb340; --clear:#30db5b;
  --urgent:#ff6961; --urgent-wash:#2a1416; --urgent-edge:#5c2b2f;
  --near:#ff8f5c; --near-wash:#2a1911; --near-edge:#5c3826;
  --week:#ffb340; --week-wash:#2a2010; --week-edge:#5c4520;
  --c1:#409cff; --c2:#30db5b; --c3:#7d7aff; --c4:#ffb340;
  --c5:#ff6482; --c6:#da8fff; --c7:#5de6ff; --c8:#ff6961;
  --hairline:rgba(255,255,255,.09); --track:rgba(120,120,128,.24);
  --shadow-1:0 0 0 1px rgba(255,255,255,.04),0 1px 2px rgba(0,0,0,.6);
  --shadow-2:0 0 0 1px rgba(255,255,255,.05),0 14px 32px -12px rgba(0,0,0,.9);
  --pill:#636366; --grain:.06; --grain-blend:screen;
  --next-top:color-mix(in srgb,var(--accent) 62%,#000);
  --next-bot:color-mix(in srgb,var(--accent) 48%,#000); color-scheme:dark;
}
/* The professor sits under the class name, not beside it: the row's first
   column is already the narrowest and a name on the same line pushed the
   attendance figure out of alignment. Dim and smaller -- it is a reference,
   not a heading, and it must not compete with the class it belongs to.
   Colour comes from the token so it inverts with the theme. */
/* The attendance share, next to the class name in the syllabus's own
   units: the same pill as `Draft ready` on the Assignments card (styled
   there), in the absence figure's tone -- green with absences in hand,
   brass when they are not, the accent when no limit is stated. */
.attpct.clear{color:var(--clear)}
.attpct.brass{color:var(--brass)}
.prof{display:block;font-size:.75rem;font-weight:400;color:var(--dim);
  text-decoration:none;letter-spacing:.01em;margin-top:2px}
.prof:hover,.prof:focus-visible{color:var(--accent);text-decoration:underline}
*{box-sizing:border-box}
body{margin:0;background:var(--ground);color:var(--ink);font-family:var(--sans);
  font-size:.9375rem;line-height:1.5;-webkit-font-smoothing:antialiased;
  text-rendering:optimizeLegibility}
/* The parts the browser draws still carry the design: the selection tint,
   the scrollbar and the underline offset come from the palette, not defaults. */
::selection{background:color-mix(in srgb,var(--accent) 22%,transparent)}
/* Text size. Apple's Dynamic Type, seven steps: the reader picks one
   and every role moves together, because every size below is in rem and
   this is the only multiplier. 100% keeps the browser's own base. Layout
   margins, radii and the grids stay in px on purpose, as Apple's do. */
html{font-size:calc(100% * var(--type,1));scrollbar-width:thin;scrollbar-color:var(--line) transparent}
a{text-underline-offset:2px}
/* Grain. A fixed, full-viewport layer of fractal noise at a few percent, so
   the flat surfaces read as material. inset:0 (never 100vw) so it can not
   widen the page beside a scrollbar; pointer-events:none keeps every control
   under it live. Off in print. */
body::before{content:"";position:fixed;inset:0;z-index:99;pointer-events:none;
  opacity:var(--grain);mix-blend-mode:var(--grain-blend);background-size:180px 180px;
  background-image:url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='180' height='180'%3E%3Cfilter id='n'%3E%3CfeTurbulence type='fractalNoise' baseFrequency='.85' numOctaves='3' stitchTiles='stitch'/%3E%3CfeColorMatrix type='saturate' values='0'/%3E%3C/filter%3E%3Crect width='100%25' height='100%25' filter='url(%23n)'/%3E%3C/svg%3E")}
/* Off on a phone as well: blending a full-screen layer on every frame of a
   page transition is the one thing here a phone GPU would feel. */
@media print,(max-width:719px){body::before{display:none}}
/* viewport-fit=cover lets the page run under the notch, which is what makes
   env() report a real inset -- and also means the side insets must be
   honoured or a landscape iPhone clips the first characters of every line. */
.wrap{max-width:1000px;margin:0 auto;
  padding:26px max(18px,env(safe-area-inset-right)) 72px
          max(18px,env(safe-area-inset-left));
  display:flex;flex-direction:column;gap:26px}
header{display:flex;flex-direction:column;gap:3px}
.hrow{display:flex;align-items:center;justify-content:space-between;gap:12px}
/* The theme switch: one segmented control, the pressed segment lifted on
   the same surface the page nav uses. */
.theme{display:inline-flex;gap:2px;padding:2px;background:var(--sunk);
  border-radius:9px;flex:none}
.tbtn{font:inherit;font-size:.75rem;font-weight:500;color:var(--dim);
  background:transparent;border:0;border-radius:7px;padding:4px 9px;cursor:pointer}
.tbtn:hover{color:var(--ink)}
.tbtn[aria-pressed=true]{color:var(--ink);background:var(--surface);
  box-shadow:var(--shadow-1)}
.tbtn:focus-visible{outline:2px solid var(--accent);outline-offset:1px}
h1{font-family:var(--display);font-weight:600;font-size:1.75rem;margin:0;
  letter-spacing:-.02em;text-wrap:balance}
.term{font-family:var(--display);font-size:.9375rem;color:var(--dim);
  letter-spacing:-.005em}
.stamp{font-family:var(--mono);font-size:.75rem;color:var(--dim)}
/* The column wrappers stop being boxes at EVERY width: sections order by DOM
   position and the PAGE decides the layout. They were a fixed assignment of
   sections to a left or right column, which paging makes meaningless. */
.cols{display:contents}
section{display:flex;flex-direction:column;gap:9px}
.nowleft{gap:26px}   /* the page's own section spacing, on a phone */
h2{font-size:max(11px,.6875rem);text-transform:uppercase;letter-spacing:.08em;color:var(--dim);
  margin:0;font-weight:600}
h2 .cal{margin-left:8px;font-weight:500;text-transform:none;letter-spacing:0}
.card{background:var(--surface);border:1px solid var(--hairline);border-radius:14px;
  padding:14px 16px;display:flex;flex-direction:column;gap:2px;
  box-shadow:var(--shadow-1)}
/* The one coloured card. A gradient that lightens toward the top edge and a
   1px inner highlight on that edge: lit glass, not a flat blue rectangle. */
.next{background:linear-gradient(180deg,var(--next-top),var(--next-bot) 70%);border-color:color-mix(in srgb,var(--accent) 70%,#000);
  color:#fff;gap:4px;
  box-shadow:inset 0 1px 0 rgba(255,255,255,.28),var(--shadow-2)}
.next .big{font-family:var(--display);font-size:1.5625rem;font-weight:600;line-height:1.15;
  letter-spacing:-.015em}
.next .meta{font-size:.8125rem;opacity:.85}
/* ---- paging, on phones only ------------------------------------------------
   The board is one tall column on a phone -- several screens of scrolling to
   reach the class list. Below 720px it becomes five pages, switched from a
   row in the header directly under the build stamp and the live indicator,
   so the page you are on reads as part of the masthead rather than as a
   separate piece of furniture.

   It was phone-only, on the argument that the desktop two-column layout
   already worked. It did not: it was one long scroll of unrelated cards in
   two ragged columns, and reaching the class list still meant scrolling past
   everything else. Ari asked for the desktop to page too.

   It sat pinned to the bottom until Ari asked for it up here. That trades
   thumb reach for proximity to the status line; the buttons keep their 44px
   height so the target is unchanged, only the journey to it.

   CSS-only, like the class tabs: a control that cannot silently fail beats
   one that is merely elegant, and this one has to work on a phone I cannot
   test from here. */
.pgin{position:absolute;width:1px;height:1px;opacity:0;pointer-events:none}
#pg-now:checked~.cols section:not([data-page=now]),#pg-now:checked~section:not([data-page=now]){display:none}#pg-week:checked~.cols section:not([data-page=week]),#pg-week:checked~section:not([data-page=week]){display:none}#pg-work:checked~.cols section:not([data-page=work]),#pg-work:checked~section:not([data-page=work]){display:none}#pg-review:checked~.cols section:not([data-page=review]),#pg-review:checked~section:not([data-page=review]){display:none}#pg-classes:checked~.cols section:not([data-page=classes]),#pg-classes:checked~section:not([data-page=classes]){display:none}#pg-status:checked~.cols section:not([data-page=status]),#pg-status:checked~section:not([data-page=status]){display:none}
  /* At the TOP, under the status line, and sticky so the pages stay
     switchable without scrolling back up. Sticky rather than fixed: fixed
     would need the header height hard-coded to avoid covering it, and that
     number is wrong the moment the title wraps.
     The negative margin here bled it to the screen edges through .wrap's
     side padding. That is now dead on every width: the phone rule below
     (2026-09-03) floats it inset with rounded corners, and the desktop rule
     already reset the margin. Kept as the base so neither override needs
     to know about the other.
     Buttons hug their labels and sit CENTRED: right-aligned they read as
     off-centre against a full-width bar, which is what Ari saw. */
  .pgnav{display:flex;position:sticky;top:0;z-index:20;
    background:color-mix(in srgb,var(--surface) 72%,transparent);
    -webkit-backdrop-filter:saturate(180%) blur(var(--blur));
    backdrop-filter:saturate(180%) blur(var(--blur));
    border-bottom:1px solid var(--hairline);
    padding:7px 6px;
    margin:0 calc(-1 * max(18px,env(safe-area-inset-right))) 2px
             calc(-1 * max(18px,env(safe-area-inset-left)));
    flex-wrap:wrap;justify-content:center;gap:4px}
  /* 44px is Apple's minimum comfortable target; the old button was ~30px
     and 11px type, which is why it was hard to hit. No flex:1 now -- they
     hug their labels rather than splitting the width, which is what makes
     the row read as right-aligned instead of merely full. */
  .pgbtn{display:flex;align-items:center;justify-content:center;
    min-height:44px;padding:0 11px;cursor:pointer;font-family:var(--sans);
    font-size:.8125rem;font-weight:500;letter-spacing:-.01em;color:var(--dim);
    border-radius:9px;-webkit-tap-highlight-color:transparent}
  /* Six tabs since Review got its own. At 375px the mono labels wrapped
     onto a second row, which reads as two bars. Tighter type and padding
     bring the row to ~330px with Plex Mono loaded (measured: 7px padding
     and 11.5px came to exactly 375 and still wrapped), and nowrap means a
     wider font can only crowd the row, never split it. The 44px height,
     the hit target, is kept. */
  @media(max-width:430px){
    .pgnav{gap:2px;flex-wrap:nowrap}
    .pgbtn{padding:0 5px;font-size:max(11px,.7188rem);letter-spacing:0}
  }
  /* 2026-09-03: on a phone the bar no longer bleeds to the edge. Ari asked
     for rounded corners, and a corner only shows on a bar that is inset
     from the screen, so it floats 8px down with a hairline all round. The
     desktop rule below still overrides margin and radius for the wide bar. */
  @media(max-width:719px){
    .pgnav{margin:0 0 2px;top:8px;border:1px solid var(--hairline);border-radius:16px}
  }
  /* The nav is a SIBLING of the inputs (it has to be, to stay sticky), so
     plain `~` reaches it. This pairing is load-bearing and silent when
     broken: park the nav inside the header and the active tab simply stops
     highlighting, with no error anywhere. Verified in a 375px viewport. */
  #pg-now:checked~.pgnav .pgbtn:nth-of-type(1),#pg-week:checked~.pgnav .pgbtn:nth-of-type(2),#pg-work:checked~.pgnav .pgbtn:nth-of-type(3),#pg-review:checked~.pgnav .pgbtn:nth-of-type(4),#pg-classes:checked~.pgnav .pgbtn:nth-of-type(5),#pg-status:checked~.pgnav .pgbtn:nth-of-type(6){color:var(--ink);font-weight:600}
  /* On a phone the labels hug their text, so the highlight is a fill on the
     label itself. On a desktop the fill is the sliding pill, below. */
  @media(max-width:719px){#pg-now:checked~.pgnav .pgbtn:nth-of-type(1),#pg-week:checked~.pgnav .pgbtn:nth-of-type(2),#pg-work:checked~.pgnav .pgbtn:nth-of-type(3),#pg-review:checked~.pgnav .pgbtn:nth-of-type(4),#pg-classes:checked~.pgnav .pgbtn:nth-of-type(5),#pg-status:checked~.pgnav .pgbtn:nth-of-type(6){background:var(--track)}}
  /* The bar moved to the top, so the space once reserved for it at the
     bottom is dead -- it left a 96px gap under the last card. */
  .wrap{padding-top:14px}
  /* The ring on the label that owns the focused radio, not on all six. */
  #pg-now:focus-visible~.pgnav .pgbtn:nth-of-type(1),#pg-week:focus-visible~.pgnav .pgbtn:nth-of-type(2),#pg-work:focus-visible~.pgnav .pgbtn:nth-of-type(3),#pg-review:focus-visible~.pgnav .pgbtn:nth-of-type(4),#pg-classes:focus-visible~.pgnav .pgbtn:nth-of-type(5),#pg-status:focus-visible~.pgnav .pgbtn:nth-of-type(6){
    outline:2px solid var(--accent);outline-offset:-2px}
/* ---- the desktop page ---------------------------------------------------
   A page holds two or three sections. In one narrow column that wastes most
   of a desktop screen; side by side it reads as a board. .wrap is the grid
   because `display:contents` on the old wrappers makes every section a
   direct child of it.

   Classes spans both columns: the note reader inside sets its own 66ch
   measure, and squeezing that into half a screen is the squeeze this whole
   layout exists to undo. */
@media(min-width:720px){
  .wrap{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));
    align-items:start;column-gap:26px;row-gap:26px}
  header,section[data-page=classes]{grid-column:1/-1}
  /* The bar bleeds to the screen edge on a phone with negative margins tied
     to the safe-area inset. On a grid child that maths is wrong and the bar
     came out wider than the page. */
  /* A segmented control. Six equal cells on a recessed track, and ONE pill
     that slides between them: translateX in multiples of its own width, so
     the movement is a transform, never a relayout. The track and pill are
     the nav's own pseudo-elements -- no markup -- and the cells sit above
     them on their own layer. */
  .pgnav{margin:0 0 2px;border-radius:0 0 12px 12px;gap:0;flex-wrap:nowrap;
    --pgw:108px;padding:8px 6px}
  .pgbtn{flex:0 0 var(--pgw);padding:0;position:relative;z-index:1;min-height:40px}
  .pgnav::before,.pgnav::after{content:"";position:absolute;top:8px;bottom:8px;
    left:calc(50% - 3*var(--pgw));border-radius:10px}
  .pgnav::before{width:calc(6*var(--pgw));background:var(--track)}
  /* 2px inside its cell on every side; the stride stays one full cell, in
     px rather than %, because % would step by the pill's own narrower width. */
  .pgnav::after{width:calc(var(--pgw) - 4px);margin:2px 0 0 2px;
    height:calc(100% - 20px);border-radius:8px;background:var(--pill);
    box-shadow:var(--shadow-1)}
  #pg-week:checked~.pgnav::after{transform:translateX(var(--pgw))}
  #pg-work:checked~.pgnav::after{transform:translateX(calc(2*var(--pgw)))}
  #pg-review:checked~.pgnav::after{transform:translateX(calc(3*var(--pgw)))}
  #pg-classes:checked~.pgnav::after{transform:translateX(calc(4*var(--pgw)))}
  #pg-status:checked~.pgnav::after{transform:translateX(calc(5*var(--pgw)))}
  /* Today's page reads top to bottom on the left -- next class, the summary
     of its last session, then mail -- with the Today list alongside. Left
     to auto-placement the summary landed in the right column beside the
     next-class card, which is not "between" anything. */
  .nowleft{grid-column:1;gap:16px;align-self:stretch}
  section:has(#today){grid-column:2;align-self:stretch}
  /* Both columns end on the same line: whichever is shorter, its last
     card grows to meet the other. */
  #today,.nowleft>section:has(#mail),#mail{flex:1}
  /* Week, Assignments, Review and Classes: the classes down the left, the items beside them. The
     tab pills wrapped to five lines above each list on a desktop, so the
     first deadline sat below the fold of its own card. Each card takes
     the full row, the class list becomes a column, and the list gets the
     width a row needs. The phone keeps its horizontal bar. */
  section[data-page=work],section[data-page=review],section:has(#week){
    grid-column:1/-1}
  #due,#rv,#nt,#week{display:grid;grid-template-columns:250px minmax(0,1fr);
    column-gap:24px;align-items:start}
  /* min-width:0 on the column and normal wrapping in the label: a long
     name ("Introduction to International Relations") otherwise widens
     every label past the column, and the counts land over the list. */
  #due>.tabbar,#rv>.tabbar,#nt>.tabbar,#week>.tabbar{flex-direction:column;align-items:stretch;gap:2px;
    border-bottom:0;border-right:1px solid var(--line);padding:0 16px 0 0;
    margin:0;min-width:0;position:sticky;top:22px}   /* the page's own top padding; 70px cleared a sticky top nav that is now the rail (2026-09-16) */
  #due>.tabbar .tab,#rv>.tabbar .tab,#nt>.tabbar .tab,
  #week>.tabbar .tab{justify-content:space-between;
    align-items:baseline;padding:9px 10px;font-family:var(--sans);
    font-size:.875rem;font-weight:500;line-height:1.3;text-align:left}
  #due>.tabbar .tab .tabn,
  #rv>.tabbar .tab .tabn,#nt>.tabbar .tab .tabn,#week>.tabbar .tab .tabn{
    margin-left:10px;flex:none}
  #due>.list,#rv>.list,#nt>.list,#week>.list,#due>.note,
  #nt>.note{min-width:0;grid-column:2}
  /* Week: the class list needs less than the others (short names, no
     counts to align), and a class row stretched to 1100px reads worse
     than one capped near a line of text. */
  #week{grid-template-columns:200px minmax(0,1fr)}
  #week>.list{max-width:760px}
  /* Classes: the sort control sits under the class list rather than at
     the far end of a bar that no longer exists. */
  #nt>.tabbar .sortbtn{margin:10px 0 0;text-align:center}
}
/* ---- the wide desktop --------------------------------------------------
   At 1440px the 1000px board left 220px dead on each side, and a page of
   three sections in two columns left the second column empty below its
   first card: Today ran down the left with nothing beside it. Three columns
   at 1360px use the screen, and a page's sections fill them in order.

   The rules for which section spans two columns pick the section by the
   card it holds (:has), because sections carry only a page attribute. The
   week grid and the grades-and-attendance table are the tall ones on their pages;
   the study plan beside it is short. */
@media(min-width:1100px){
  .wrap{max-width:1360px;grid-template-columns:repeat(3,minmax(0,1fr));
    column-gap:22px;row-gap:22px;padding-top:12px}
  /* Status: the grades-and-attendance table takes two columns and the
     Settings card the third, beside it rather than beneath. The card keeps
     its own height: two to four short rows stretched to the table's edge
     was a tall empty box. The short Study plan card follows. */
  section[data-page=status]{grid-column:span 2}
  #settings{grid-column:span 1;align-self:start}
  /* The week keeps the full row here too: its class list needs the width,
     and the study plan reads fine underneath. */
  section:has(#week){grid-column:1/-1}
  /* Now: three equal columns left a short mail card beside a tall Today,
     with air under two of the three. Instead the next class runs wide
     across two columns with mail under it, and Today takes the third
     column for both rows -- the tall card gets the tall slot. */
  .nowleft{grid-column:1/3}
  section:has(#today){grid-column:3}
  /* dense, or Today lands under mail: auto-placement never steps back to
     the third column of the row the wide card left open. */
  .wrap{grid-auto-flow:row dense}
  /* Wide card, same measure: the last-class summary would otherwise run
     to 130 characters a line. */
  #pvbody .pvsum,#pvbody .pvnone{max-width:66ch}
  .next .big{font-size:1.875rem}
  /* Today on one line per class. On a phone the name gets its own line so
     a long one cannot push the room around; in a 430px desktop column the
     grid holds the three pieces apart by itself and every row still lines
     up on the same two edges. */
  #today .crow{display:grid;grid-template-columns:max-content minmax(0,1fr)
    max-content;grid-template-areas:"when what where";gap:0 12px;
    align-items:baseline;padding:13px 0}
  /* Today runs the full height of the two cards beside it rather than
     stopping at its last row, and the rows are spaced to use that height:
     larger type, taller rows, and the card itself stretched. Ari asked
     for it elongated. */
  section:has(#today){align-self:stretch}
  #today{flex:1;justify-content:space-evenly}
  #today .crow .what{font-size:1.0312rem}
  #today .crow .when,#today .crow .where{font-size:.8438rem}
  #today .crow .when{grid-area:when}
  #today .crow .what{grid-area:what;flex-basis:auto;margin-top:0;min-width:0}
  #today .crow .where{grid-area:where;margin-left:0}
}
/* ---- previous class -----------------------------------------------------
   A block of its own under the next-class card, in the same card shape as
   Today and School mail. No fold: the sentence is the whole point. */
.pvmeta{font-family:var(--mono);font-size:max(11px,.7188rem);opacity:.8}
.pvsum,.pvnone{font-size:.8438rem;line-height:1.55;margin:7px 0 0}
/* Provenance, not content: a note off Ari's own recording says so,
   quietly, under the takeaway it belongs to. */
.vmemo{font-family:var(--mono);font-size:max(11px,.6562rem);opacity:.75;margin:5px 0 0}
/* Today with no classes: the stretched card was a tall empty box beside
   the left stack, a whole column of nothing on an iPad. With no rows the
   section takes the full row as a short strip above the stack, and the
   stack gets the width. :has re-evaluates when the live re-render swaps
   the rows in, so a class arriving from the calendar restores the column. */
@media(min-width:720px){
  section:has(#today):not(:has(#today .crow)){grid-column:1/-1;order:1;
    align-self:start}
  section:has(#today):not(:has(#today .crow)) #today{flex:none}
  .wrap:has(#today):not(:has(#today .crow)) .nowleft{order:2;
    grid-column:1/-1;align-self:start}
}
.pvnone{opacity:.75;font-style:italic}
/* ---- school mail --------------------------------------------------------
   A summary, not an inbox. The classified messages get the category chip and
   full weight; everything else is counted behind a disclosure, because 20
   newsletters listed in full would bury the 2 that matter. */
.mrow{display:flex;gap:10px;align-items:baseline;padding:8px 0;
  border-bottom:1px solid var(--line)}
.mrow:last-child{border-bottom:0}
.mcat{font-family:var(--mono);font-size:max(11px,.5938rem);letter-spacing:.08em;
  padding:2px 6px;border-radius:5px;background:var(--sunk);color:var(--brass);
  border:1px solid var(--line);white-space:nowrap;flex-shrink:0}
.mtext{min-width:0}
.msub{font-weight:600;font-size:.875rem;line-height:1.4}
.mfrom{font-family:var(--mono);font-size:max(11px,.7188rem);color:var(--dim);margin-top:2px}
details.mrest{margin-top:4px;border-top:1px solid var(--line);padding-top:8px}
details.mrest>summary{cursor:pointer;font-size:.7812rem;color:var(--dim);
  list-style:none}
details.mrest>summary::-webkit-details-marker{display:none}
details.mrest>summary::after{content:" ›";display:inline-block}
details.mrest[open]>summary::after{transform:rotate(90deg)}
details.mrest>summary:hover{color:var(--ink)}
/* The classified rows carry a chip; the others are indented to line up with
   them rather than hanging left of the column. */
details.mrest .mrow{padding-left:2px}
.mstamp{font-family:var(--mono);font-size:max(11px,.6562rem);color:var(--dim);
  margin-top:9px;opacity:.75}
/* The button through to the message. Sits at the end of its row, styled
   like the Doc links so it reads as the same kind of offer. */
.mopen{margin-left:auto;align-self:center;flex:none;font-family:var(--mono);
  font-size:max(11px,.7188rem);text-decoration:none;color:var(--accent);
  border:1px solid var(--line);border-radius:7px;padding:4px 9px;
  background:var(--sunk);white-space:nowrap}
.mopen:hover{border-color:var(--accent)}
/* The absence figure. Green while there is room, brass at one left or none
   -- the point at which the next absence is the one that costs something. */
/* The GPA card's three figures: number, what it is, and the caveat. */
.gpaheads{display:flex;flex-wrap:wrap;gap:14px 28px;margin-bottom:10px}
.gpahead{display:flex;flex-direction:column;gap:2px;min-width:150px}
.gpanum{font-family:var(--display);font-size:1.75rem;font-weight:600;
  line-height:1;font-variant-numeric:tabular-nums}
.gpalbl{font-size:.7812rem;color:var(--ink)}
.gpasub{font-family:var(--sans);font-size:.75rem;color:var(--dim);line-height:1.35}
.row.member{padding-left:14px;opacity:.85}
.att{font-family:var(--mono);font-size:.7812rem;white-space:nowrap}
.att.clear{color:var(--clear)}
.att.brass{color:var(--brass);font-weight:600}
/* The absence figure leads the class's second detail line, at that line's
   size: the tone is the signal, not a larger number. */
.who .att{font-size:inherit;font-family:inherit}
/* The row's flex gap (12px) would put more air between a class's two detail
   lines than between its name and the first; pull the second line back up. */
.who+.who{margin-top:-7px}
/* The course a deadline belongs to, under its title. */
/* The print-before-a-final document. Deliberately a different shape from
   the weekly "Doc" links so it does not read as one more of them. */
.coursedoc{display:flex;flex-direction:column;gap:3px}
.alldoc{display:inline-block;align-self:flex-start;font-size:.8125rem;font-weight:500;
  text-decoration:none;border:1px solid var(--hairline);
  border-radius:8px;padding:6px 12px;color:var(--accent)}
.alldoc:hover{background:var(--sunk)}
.alldocnote{font-size:.75rem;color:var(--dim)}
.who{font-family:var(--sans);font-size:.8125rem;color:var(--dim);
  flex-basis:100%;margin-top:2px}
.row{display:flex;gap:12px;align-items:baseline;padding:9px 0;flex-wrap:wrap;
  border-bottom:1px solid var(--line)}
.row:last-child{border-bottom:0}
/* ---- due inside the week ------------------------------------------------
   A red BLOCK, not a red word: the row is what has to be noticed from across
   the room, so it takes a wash, a 3px edge and the full row width back from
   the card padding. The bar is on the inline-start edge so it survives RTL
   and never collides with the card border.

   Colour is never the only signal. Every urgent row carries .cd, a spelled
   countdown ("tomorrow", "in 3 days"), which is what makes this legible to
   anyone who cannot see the red and on a printed page. */
.row.soon{background:var(--urgent-wash);border-bottom-color:var(--urgent-edge);
  border-inline-start:3px solid var(--urgent);border-radius:6px;--dim:var(--soon-dim);
  margin-inline:-10px;padding-inline:10px 8px;padding-block:10px}
.row.soon+.row.soon{margin-top:4px}
/* The tiers re-point the block's own tokens, so every rule below reads the
   same three variables and only the hue changes: due today keeps the red,
   the next two days are red-orange, the rest of the week is orange. */
.row.soon.due-near{--urgent:var(--near);--urgent-wash:var(--near-wash);
  --urgent-edge:var(--near-edge)}
.row.soon.due-week{--urgent:var(--week);--urgent-wash:var(--week-wash);
  --urgent-edge:var(--week-edge)}
.row.soon .when{color:var(--urgent);font-weight:600}
.row.soon .what{color:var(--urgent)}
/* The countdown pill. Its border rather than a fill keeps the row's own wash
   visible behind it, so two reds do not stack into a muddy third. */
.cd{font-family:var(--mono);font-size:max(11px,.6875rem);letter-spacing:.02em;
  text-transform:uppercase;color:var(--urgent);border:1px solid var(--urgent);
  border-radius:5px;padding:1px 5px;white-space:nowrap;flex-shrink:0}
@media print{.row.soon{background:none;border-inline-start-width:4px}}
.when{font-family:var(--mono);font-variant-numeric:tabular-nums;font-size:.8125rem;
  color:var(--dim);white-space:nowrap}
.what{font-weight:600}
.needs{font-weight:400;font-size:.8125rem;color:var(--dim);margin-top:2px}
/* The note is long. Left to its own width it would wrap the whole title
   cell onto the next line; letting that one cell shrink keeps the title on
   the date's row and wraps the note under it instead. */
.what:has(.needs){flex:1 1 0;min-width:0}
.where{margin-left:auto;font-size:.8125rem;color:var(--dim);text-align:right}
/* ---- Assignments ----------------------------------------------------------
   One row per assignment, in the Classes list idiom: rows that bleed 12px and
   light up under the pointer, the course as plain dim sans, the links as
   text. The red block for a deadline inside the week is kept: it is the one
   colour on the page that is information rather than decoration. */
#due .row{padding:14px 12px;margin-inline:-12px;border-radius:12px;gap:10px 14px}
#due .row.soon{margin-inline:-12px;padding-inline:12px;border-radius:12px}
#due .row.soon+.row.soon{margin-top:6px}
#due .row .what{font-size:1rem;letter-spacing:-.01em}
#due .where{font-size:.8438rem}
#due .src{text-decoration:none;font-weight:500}
#due .src:hover{text-decoration:underline;text-underline-offset:3px}
/* `Draft ready`, in the countdown pill's shape but the accent's colour --
   named, not inherited, so a red .soon row does not turn it into a second
   countdown. Inline with the title, after it: it is a fact about the
   title, not a column. */
.drafted,.attpct{font-family:var(--mono);font-size:max(11px,.6875rem);font-weight:400;
  letter-spacing:.02em;text-transform:uppercase;color:var(--accent);
  border:1px solid currentColor;border-radius:5px;padding:1px 5px;
  margin-left:8px;vertical-align:2px;white-space:nowrap}
#due>.note.drafts{margin-top:10px}
@media(hover:hover){#due .row:not(.soon):hover{background:var(--track)}}
/* ---- calendar row -------------------------------------------------------
   Every entry the same shape: time and room on the first line, the class
   name on the second. The old row put the NAME between them and let the
   line wrap, so a long name pushed the room onto its own line and no two
   entries lined up. flex-basis:100% puts the name on its own line always,
   which is what makes it uniform rather than uniform-until-something-is-long.
   The room says "room not set" rather than collapsing, so the first line
   keeps its two columns whatever the data. */
.crow{display:flex;flex-wrap:wrap;align-items:baseline;gap:10px;padding:9px 0;
  border-bottom:1px solid var(--line)}
.crow:last-child{border-bottom:0}
.crow .when{font-family:var(--mono);font-variant-numeric:tabular-nums;
  font-size:.8125rem;color:var(--dim);white-space:nowrap}
.crow .where{margin-left:auto;font-size:.8125rem;color:var(--dim);text-align:right}
.crow .what{flex-basis:100%;font-weight:600;margin-top:1px}
/* A deadline due today, as a red block in the Today card: the same wash and
   edge as its row in Assignments, the hour in the time column and the Canvas
   link where the room would be. Outside every media block, so the phone
   gets the red too. */
#today .crow.drow{background:var(--urgent-wash);border-inline-start:3px solid var(--urgent);
  border-radius:6px;margin-inline:-10px;padding-inline:10px 8px;
  border-bottom-color:var(--urgent-edge)}
#today .crow.drow .when,#today .crow.drow .what,#today .crow.drow .where a{color:var(--urgent)}
#today .crow.drow .when{font-weight:600}
#today .crow.drow .what span{color:inherit!important}
.note{color:var(--dim);font-size:.8438rem;line-height:1.55}
/* The token alarm: the only note that takes the red block, because it is
   the one condition under which everything else on the page is stale. */
.note.alarm{color:var(--urgent);background:var(--urgent-wash);
  border-inline-start:3px solid var(--urgent);border-radius:6px;
  padding:10px 12px;margin:0 0 16px}
.note.alarm code{color:inherit}
.note code{font-family:var(--mono);font-size:.7812rem;background:var(--sunk);
  padding:1px 5px;border-radius:4px}
/* ---- the week ------------------------------------------------------------
   A day is a heading and a short list of full-width rows, the shape the
   Today card already uses (when / what / where), so the two pages read as
   one system. The rows replaced a cloud of inline mono pills at 11.5px:
   seven things per day at equal weight, and the busy days wrapping five or
   six of them while four free days each took a full row. See
   decisions/2026-09-04-week-view-is-a-day-agenda.md.

   `.list.week` as well: the grid is the filtered list inside the card, and
   `.list` (a flex column, declared later) would otherwise win. */
.week,.list.week{display:block}
.dayrow{padding:12px 0 6px;border-bottom:1px solid var(--line)}
.dayrow:last-child{border-bottom:0}
.dname{font-family:var(--sans);font-size:.8125rem;font-weight:600;line-height:1.3;
  letter-spacing:.02em;color:var(--ink);margin-bottom:4px}
.dayrow.today .dname{color:var(--accent)}
/* A row, not a pill: time | name | room. The time column is fixed so the
   names align down the day; minmax(0,1fr) on the name so a long one wraps
   inside the card instead of pushing it wider than the screen. */
.chip{display:grid;grid-template-columns:minmax(5.5ch,max-content) minmax(0,1fr) fit-content(40%);
  column-gap:12px;align-items:baseline;padding:8px 0;
  border-top:1px solid var(--hairline);font-family:var(--sans)}
/* The rule between rows survives the course filter: a hidden first row
   left the first VISIBLE one with a rule above it. Each row pulls its
   border up by its own width and the list clips it, so whichever row comes
   first loses it. */
.dlist{overflow:hidden}
.chip{margin-top:-1px}
/* nowrap, and a column that grows to fit: "due 18:45" is wider than a
   time, and split over two lines it read as two rows. */
.chip .t{font-family:var(--mono);font-variant-numeric:tabular-nums;
  font-size:.8125rem;color:var(--dim);white-space:nowrap}
.chip .n{font-size:.9375rem;font-weight:500;min-width:0;overflow-wrap:anywhere}
/* fit-content(40%) on the room column: a room code takes what it needs,
   an assignment title wraps at two fifths of the row instead of taking the
   row and squeezing the name to a letter a line. */
.chip .r{font-size:.8125rem;color:var(--dim);text-align:right}
/* On a phone a room code still fits beside the name; an assignment title
   does not, so a deadline's title drops under its name there. */
@media(max-width:420px){
  .chip.due .r{grid-column:2;text-align:left}
}
/* Free days: one quiet line per run of them, label and body inline. */
.dayrow.free{padding:8px 0}
.dayrow.free .dname,.dayrow.free .dlist{display:inline}
.dayrow.free .dname{margin:0 10px 0 0}
.dayrow.free .dlist{overflow:visible}
.free{color:var(--dim);font-size:.8125rem}
/* A deadline is not a place you go, so it does not look like a class row.
   Solid rule on the left in the tier colour: it reads as owed rather than
   scheduled. The title is the point of the row, so it sits in ink. */
.chip.due{border-left:3px solid var(--brass);padding-left:10px}
.chip.due .t{font-weight:600;color:var(--brass)}
.chip.due .r{color:var(--ink)}
/* Same tiers as the Assignments block: one deadline, one colour, in both views. */
.chip.due.due-now{border-left-color:var(--urgent)}
.chip.due.due-now .t{color:var(--urgent)}
.chip.due.due-near{border-left-color:var(--near)}
.chip.due.due-near .t{color:var(--near)}
.chip.due.due-week{border-left-color:var(--week)}
.chip.due.due-week .t{color:var(--week)}
/* ---- study plan ---------------------------------------------------------
   One plan, the one data/study-preferences.json asks for and the one
   scripts/study_plan.py writes. The rules for the removed Shabbat switch
   went with it. */
.chip.study{border-left:3px dashed var(--brass);padding-left:10px}
.chip.study .n,.chip.study .r{color:var(--brass)}
.sbwhy,.sbzero{color:var(--dim);font-size:.8125rem;
  line-height:1.55;max-width:66ch}
.sbn{font-size:.875rem;margin:9px 0 4px}
.sbnum{font-family:var(--mono);font-size:1.1875rem;font-weight:600;color:var(--ink)}
#sbbtn{display:inline-flex;align-items:center;gap:8px;
  font:inherit;font-size:.8125rem;color:var(--ink);background:var(--sunk);
  border:1px solid var(--line);border-radius:7px;padding:6px 11px;cursor:pointer}
#sbbtn:hover{border-color:var(--accent)}
.sbmark{width:1.05em;height:1.05em;flex:none;border:1px solid var(--dim);border-radius:4px;
  display:inline-block;box-sizing:border-box}
#sbbtn[aria-pressed=true] .sbmark{background:var(--accent);border-color:var(--accent)}
/* The offline page has no reset: without this, the display rules on
   #sbbtn and .swctl would show both controls before the store answers. */
[hidden]{display:none!important}
.swctl{display:flex;align-items:center;flex-wrap:wrap;gap:8px;
  font-size:.8125rem;color:var(--ink)}
.swseg{display:inline-flex;border:1px solid var(--line);border-radius:7px;overflow:hidden}
.swbtn{font:inherit;font-size:.8125rem;color:var(--ink);background:var(--sunk);border:0;
  border-left:1px solid var(--line);padding:6px 11px;cursor:pointer}
.swbtn:first-child{border-left:0}
.swbtn:hover{color:var(--accent)}
.swbtn[aria-pressed=true]{background:var(--accent);color:#fff}
/* ---- settings -----------------------------------------------------------
   One row per preference, label left and control right, a hairline between
   rows: the shape of an iOS Settings group. Rows wrap on a phone. */
.setrow{display:flex;align-items:center;justify-content:space-between;flex-wrap:wrap;
  gap:8px 16px;padding:10px 0;border-top:1px solid var(--hairline)}
.setrow:first-child{border-top:0;padding-top:4px}
.setrow:last-child{padding-bottom:4px}
.setlbl{font-weight:500;color:var(--ink)}
/* The text-size slider, between a small A and a large A as on the iPhone's
   Text Size screen. The track is the browser's, tinted by accent-color. */
.tsz{display:inline-flex;align-items:center;gap:10px;flex:1 1 200px;max-width:280px}
.tsz input{flex:1;min-width:120px;margin:0;cursor:pointer}
.tsz input:focus-visible{outline:2px solid var(--accent);outline-offset:3px;border-radius:3px}
.tsz-a,.tsz-A{font-weight:600;color:var(--dim);line-height:1}
.tsz-a{font-size:.75rem}.tsz-A{font-size:1.25rem}
/* ---- the Classes list ----------------------------------------------------
   One row per lecture week, stacked, one surface. No boxes inside the row:
   the week and the title, the takeaway as plain prose, then three text
   actions. The row bleeds 12px past the text so the hover wash reads as
   the row lighting up rather than a box appearing. Monochrome by decision:
   ink, dim and the one accent; the course sidebar keeps the tints. */
.wk{border-top:1px solid var(--line);padding:16px 12px;margin-inline:-12px;
  border-radius:12px;display:flex;flex-direction:column;gap:8px}
.wk:first-child{border-top:0}
.wkhead{display:flex;flex-direction:column;gap:3px}
.ntitle{font-family:var(--display);font-size:1.0625rem;font-weight:600;line-height:1.3;
  letter-spacing:-.01em}
.nmeta{display:flex;gap:10px;flex-wrap:wrap;align-items:baseline;
  font-family:var(--mono);font-size:.75rem;color:var(--dim)}
/* The course name shows on the All tab only; a course's own tab already
   names it in the sidebar. Plain dim sans: the tint lives in the sidebar. */
.ncourse{display:none;font-family:var(--sans);font-size:.8125rem;color:var(--dim)}
#nt-0:checked~.list .ncourse,#rv-0:checked~.list .ncourse{display:inline}
/* The one sentence to carry out of the week, as prose. */
.wksum{margin:0;max-width:66ch}
.wksum p{margin:0;font-size:.9375rem;line-height:1.6;color:var(--ink)}
.tkl+p{margin-top:3px}
/* Three text actions, one line. */
.wkact{display:flex;gap:18px;flex-wrap:wrap;align-items:baseline;margin-top:2px}
.wkact a,details.rdr>summary{display:inline-block;font-family:var(--sans);
  font-size:.8438rem;font-weight:500;text-decoration:none;color:var(--accent);
  padding:2px 0}
.wkact a:hover,details.rdr>summary:hover{text-decoration:underline;text-underline-offset:3px}
@media(hover:hover){.wk:hover{background:var(--track)}}
/* From 720px the week sits in its own column on the left, the rest on the
   right, so the eye runs down one edge of dates and one edge of titles. */
@media(min-width:720px){
  .wk:not(.coursedoc){display:grid;grid-template-columns:140px minmax(0,1fr);column-gap:20px;
    row-gap:8px;align-items:start}
  .wkhead,.nmeta{display:contents}
  .nweek{grid-column:1;grid-row:1;padding-top:3px;white-space:normal}
  .ntitle{grid-column:2;grid-row:1}
  .wksum,.wkact,.wk>.vmemo{grid-column:2}
  #nt-0:checked~.list .ncourse,#rv-0:checked~.list .ncourse{
    display:block;grid-column:2;margin-top:-6px}
  .wk>.qs{grid-column:2}
}
/* ---- CSS-only tabs -------------------------------------------------------
   Radios drive which panel shows. No JavaScript: interaction inside a
   published artifact cannot be verified from here, so a control that cannot
   silently fail beats one that is merely elegant. Radio+label is keyboard
   accessible for free. */
.tabin,.sortin{position:absolute;width:1px;height:1px;opacity:0;
  pointer-events:none;margin:0}
.tabbar{display:flex;gap:6px;flex-wrap:wrap;align-items:center;
  border-bottom:1px solid var(--line);padding-bottom:9px;margin-bottom:2px}
.tab{display:inline-flex;gap:6px;align-items:center;cursor:pointer;
  font-family:var(--sans);font-size:.7812rem;font-weight:500;padding:5px 10px;
  border-radius:8px;border:1px solid transparent;color:var(--dim)}
.tab:hover{color:var(--ink)}
.tabn{font-size:max(11px,.6562rem);padding:0 5px;border-radius:20px;background:var(--sunk);
  border:1px solid var(--line)}
/* A course with nothing yet is dimmed rather than hidden: the tab still says
   the course exists. */
.tabn.zero{opacity:.45}
.hcount{font-weight:400;letter-spacing:0;text-transform:none;color:var(--dim)}
/* Per-radio focus rings for the class tabs are generated with the tabs in
   tab_filter(); the sort toggle and the Shabbat button ring themselves. */
#sbbtn:focus-visible,.sortin:focus-visible~.tabbar .sortbtn{
  outline:2px solid var(--accent);outline-offset:2px}
/* ---- sort ---------------------------------------------------------------
   column-reverse rather than reordering in Python: the order is a VIEW
   choice, so it belongs in the view and costs no rebuild. */
.sortbtn{margin-left:auto;cursor:pointer;font-family:var(--mono);font-size:max(11px,.7188rem);
  color:var(--accent);padding:5px 9px;border-radius:7px;
  border:1px solid var(--line);background:var(--sunk);white-space:nowrap}
.sortbtn::after{content:"newest first ↓"}
.sortin:checked~.tabbar .sortbtn::after{content:"oldest first ↑"}
.list{display:flex;flex-direction:column}
.sortin:checked~.list{flex-direction:column-reverse}
/* The divider sits between rows; reversing must not strand it at the wrong end.
   :first-child still refers to DOM order, which is why both are re-hung. */
.sortin:checked~.list>.wk:first-child{border-top:1px solid var(--line)}
.sortin:checked~.list>.wk:last-child{border-top:0}
/* ---- the note reader ----------------------------------------------------
   Research-led, and each rule below traces to one finding:

   MEASURE  Bringhurst 45-75 characters, Ruder 50-60, Dyson & Haselgrove
            ~55 for speed AND comprehension. Body text is capped in `ch`,
            which is the unit that actually means "characters".
   CONTRAST Prose gets full --ink, not the muted --dim the summary uses.
            Dimmed body text is fine for a caption and hostile for reading.
   CHUNKING Headings sit on a generous top margin so the eye segments the
            note into sections without needing rules or boxes.
   CONTIGUITY  The figure is IN the prose flow, directly under the takeaway
            it maps -- not behind a control on another surface. */
details.rdr{margin:0;min-width:0}
details.rdr[open]{flex-basis:100%}      /* opened, it takes a full line */
details.rdr>summary{cursor:pointer;list-style:none}
details.rdr>summary::-webkit-details-marker{display:none}
details.rdr[open]>summary{margin-bottom:16px}
/* Two labels, one shown; and a drawn chevron that turns when the note opens. */
details.rdr>summary .cl,details.rdr[open]>summary .rd{display:none}
details.rdr[open]>summary .cl{display:inline}
details.rdr>summary::after{content:"";display:inline-block;width:12px;height:12px;
  margin-left:4px;vertical-align:-1px;background:currentColor;
  -webkit-mask:url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 12 12'%3E%3Cpath d='M4.5 2.5 8 6l-3.5 3.5' fill='none' stroke='%23000' stroke-width='1.5' stroke-linecap='round' stroke-linejoin='round'/%3E%3C/svg%3E") center/contain no-repeat;
  mask:url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 12 12'%3E%3Cpath d='M4.5 2.5 8 6l-3.5 3.5' fill='none' stroke='%23000' stroke-width='1.5' stroke-linecap='round' stroke-linejoin='round'/%3E%3C/svg%3E") center/contain no-repeat}
details.rdr[open]>summary::after{content:"";transform:rotate(90deg)}
/* On All the hidden course-doc rows are the list's first children, so the
   first lecture row would keep a top rule with nothing above it. */
.sortin:not(:checked)~#nt-0:checked~.list>.coursedoc:first-child+.wk{border-top:0}
/* The measure caps the TEXT, not the container -- putting max-width on
   .nbody trapped the diagram at 66ch too, which is the exact squeeze that
   made the old one unreadable. */
.nbody{color:var(--ink);font-size:.9688rem;line-height:1.68}
.np,.nl,.nc,.selftest{max-width:66ch}
.np{margin:0 0 1.05em}
/* Headings carry the chunk boundary. Small caps and letter-spacing rather
   than size: a large heading inside a card competes with the card title. */
.nh{font-family:var(--mono);font-size:max(11px,.7188rem);text-transform:uppercase;
  letter-spacing:.11em;color:var(--dim);margin:2.1em 0 .75em;font-weight:600}
.nh:first-child{margin-top:0}
.nl{margin:0 0 1.05em;padding-left:1.15em}
.nl li{margin-bottom:.42em}
.nl li::marker{color:var(--dim)}
/* A formula is not prose: monospaced, on its own ground, and allowed to
   scroll rather than wrap into nonsense. */
.nc{font-family:var(--mono);font-size:.8125rem;line-height:1.5;margin:0 0 1.15em;
  padding:11px 13px;background:var(--sunk);border:1px solid var(--hairline);
  border-radius:7px;overflow-x:auto;white-space:pre}
/* The state word on a pending or discarded row: "Waiting", "Too faint". */
.tkl{display:block;font-family:var(--sans);font-size:.75rem;font-weight:500;color:var(--dim)}
/* The diagram, in the flow. Full card width even though the prose is capped
   at 66ch -- the measure limit is for READING, and constraining a diagram to
   it is what made the old one unreadable. */
/* A flex or grid child will not shrink below its content unless min-width is
   0, so without this the diagram widens the card and the whole PAGE scrolls
   sideways. The figure must scroll inside its own box instead. */
/* In a COLUMN flex container the items stretch to the container width, but
   an item whose min-content is wider overflows instead of scrolling. Every
   box between the column and the diagram must therefore be allowed to shrink
   -- missing ONE of them (details.rdr, .wk, .list) is enough to push the
   whole page sideways. */
.cols,.cols>*,section,.card,.tabbar,.list,.wk,details.rdr,.nbody,.nfig{
  min-width:0;max-width:100%}
.nfig{margin:0 0 1.5em;padding:0}
.nfig pre.mermaid{overflow-x:auto;-webkit-overflow-scrolling:touch;margin:0;
  max-width:100%;padding:14px;background:var(--sunk);
  border:1px solid var(--line);border-radius:9px}
.nfig svg{max-width:100%;height:auto}
.nfig figcaption{font-size:.75rem;color:var(--dim);margin-top:7px;
  font-style:italic}
/* Self-test: questions visible, answers hidden. Seeing both is a reread, and
   a reread is the study method the evidence likes least. */
.selftest{margin-top:1.9em;border-top:1px solid var(--line);padding-top:13px}
.selftest .q{margin-top:8px}
/* The quiz on Review: the same quiet list as the Classes rows. Question in
   ink, a drawn chevron at the end, the answer unfolding under it on a
   hairline. Seeing the answer with the question is not a test. */
.qs{display:flex;flex-direction:column;max-width:66ch}
.qs>details.q{border-top:1px solid var(--hairline);padding:4px 0;margin:0}
.qs>details.q:first-child{border-top:0}
details.q>summary{cursor:pointer;font-weight:500;padding:8px 0;font-size:.9375rem;
  line-height:1.45;color:var(--ink)}
details.q>summary:hover{color:var(--accent)}
details.q>summary::after{content:"";flex:none;width:12px;height:12px;margin-left:auto;
  align-self:center;background:currentColor;color:var(--dim);
  -webkit-mask:url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 12 12'%3E%3Cpath d='M4.5 2.5 8 6l-3.5 3.5' fill='none' stroke='%23000' stroke-width='1.5' stroke-linecap='round' stroke-linejoin='round'/%3E%3C/svg%3E") center/contain no-repeat;
  mask:url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 12 12'%3E%3Cpath d='M4.5 2.5 8 6l-3.5 3.5' fill='none' stroke='%23000' stroke-width='1.5' stroke-linecap='round' stroke-linejoin='round'/%3E%3C/svg%3E") center/contain no-repeat}
details.q[open]>summary::after{content:"";transform:rotate(90deg)}
.qa{color:var(--dim);font-size:.875rem;line-height:1.6;padding:2px 0 9px 15px;
  border-left:1px solid var(--hairline);margin-top:3px}
details{border-top:1px solid var(--line);padding:9px 0}
details:first-of-type{border-top:0}
summary{cursor:pointer;list-style:none;display:flex;gap:10px;align-items:baseline}
summary::-webkit-details-marker{display:none}
summary::after{content:"+";margin-left:auto;color:var(--dim);font-family:var(--mono)}
details[open] summary::after{content:"−"}
.nweek{font-family:var(--mono);font-size:max(11px,.7188rem);color:var(--dim)}
a{color:var(--accent)}
a:focus-visible,summary:focus-visible{outline:2px solid var(--accent);outline-offset:2px}
/* ---- motion ---------------------------------------------------------------
   One idea: a page ARRIVES. The paging radios flip a section from display:none
   to flex, and the browser restarts every animation-name on it and its
   descendants at that moment -- so the arrival is CSS only, triggered by the
   same control that already works without JavaScript. Direct children of the
   paging containers only: .nowleft is a section holding sections, and
   matching both would run the rise twice.

   The rows inside follow 30ms apart, capped at the ninth, so a long list is
   a single gesture rather than a slow curtain. fill-mode:both, or the rows
   with a delay flash at full opacity before their first frame.

   The pill under the active tab moves as a transform of its own width. State
   changes that carry meaning -- the active tab's colour, a hover -- keep a
   short colour transition under reduced motion; only the movement goes. */
@keyframes rise{from{opacity:0;transform:translateY(8px)}to{opacity:1;transform:none}}
@keyframes rise-s{from{opacity:0;transform:translateY(4px)}to{opacity:1;transform:none}}
.pgbtn,.tab,.card,.chip,.wkact a,details.rdr>summary,.mopen,.alldoc,#sbbtn,.sortbtn{
  transition:color var(--dur-s),background-color var(--dur-s),
    border-color var(--dur-s),box-shadow var(--dur-s)}
@media(prefers-reduced-motion:no-preference){
  .cols>section,.wrap>section{animation:rise var(--dur) var(--ease-out) both}
  #today>.crow,#mail .mrow,.list>.row,.list>.wk,.dayrow>*{
    animation:rise-s var(--dur) var(--ease-out) both}
  :is(#today,#mail,.list)>:nth-child(2),.dayrow:nth-child(2)>*{animation-delay:30ms}
  :is(#today,#mail,.list)>:nth-child(3),.dayrow:nth-child(3)>*{animation-delay:60ms}
  :is(#today,#mail,.list)>:nth-child(4),.dayrow:nth-child(4)>*{animation-delay:90ms}
  :is(#today,#mail,.list)>:nth-child(5),.dayrow:nth-child(5)>*{animation-delay:120ms}
  :is(#today,#mail,.list)>:nth-child(6),.dayrow:nth-child(6)>*{animation-delay:150ms}
  :is(#today,#mail,.list)>:nth-child(7),.dayrow:nth-child(7)>*{animation-delay:180ms}
  :is(#today,#mail,.list)>:nth-child(8),.dayrow:nth-child(8)>*{animation-delay:210ms}
  :is(#today,#mail,.list)>:nth-child(n+9),.dayrow:nth-child(n+9)>*{animation-delay:240ms}
  .pgnav::after{transition:transform var(--dur) var(--ease-out)}
  .card,.chip,.tab,.wkact a,details.rdr>summary,.mopen,.alldoc,#sbbtn{
    transition:color var(--dur-s),background-color var(--dur-s),
      border-color var(--dur-s),box-shadow var(--dur-s),
      transform var(--dur-s) var(--ease-out)}
  @media(hover:hover){
    .card:hover{transform:translateY(-1px);box-shadow:var(--shadow-2)}
    .next:hover{box-shadow:inset 0 1px 0 rgba(255,255,255,.28),var(--shadow-2)}
    .chip:hover,.tab:hover,.mopen:hover,.alldoc:hover,#sbbtn:hover{transform:translateY(-1px)}
  }
  .wk,#due .row{transition:background-color var(--dur-s)}
  details.rdr>summary::after{transition:transform var(--dur-s) var(--ease-out)}
  details.rdr[open]>.nbody,details.rdr[open]>.qs{animation:rise-s var(--dur) var(--ease-out) both}
  details.q>summary::after{transition:transform var(--dur-s) var(--ease-out)}
  details.q[open]>.qa{animation:rise-s var(--dur) var(--ease-out) both}
}
/* State changes that carry meaning survive reduced motion: the hover colour
   on the nav, and a press on any chip-shaped control. */
@media(hover:hover){.pgbtn:hover{color:var(--ink)}}
.tab,.chip,summary,.wkact a,.mopen,.alldoc,.sortbtn,#sbbtn,.src,.prof{
  -webkit-tap-highlight-color:transparent}
.tab:active,.wkact a:active,.mopen:active,.alldoc:active,.sortbtn:active,
#sbbtn:active,summary:active{opacity:.6}
@media(prefers-reduced-motion:no-preference){
  details.mrest>summary::after{transition:transform var(--dur-s)}
}
/* The generic details rule would pad the reader down 9px and hang a "+" on it. */
details.rdr{padding:0;border-top:0}
/* Dim once, never twice: dimmed text at reduced opacity fell under 4.5:1.
   And nothing under 11px, Apple's floor. */
.mstamp{opacity:1}
.tabn.zero{opacity:.7}
.mcat,.mstamp,.vmemo,.tabn{font-size:max(11px,.6875rem)}
/* The link out to the assignment on Canvas, in the deadline's detail line.
   Underlined rather than coloured alone: the line already sits in --dim and
   a colour change there is too quiet to read as a control. */
.src{color:var(--accent);text-decoration:underline;white-space:nowrap}
.src:hover{text-decoration-thickness:2px}

/* =====================================================================
   Skin (2026-09-09). One block, appended after the base stylesheet so the
   base's layout rules stay exactly as tested. Ramp-style neutrals with a
   deep green accent, Instrument Sans, no shadows, no grain, no entrance
   motion, and the reading-research palette: warm near-cream ground, cool
   accent, red reserved for what is due today. Every small text role clears
   WCAG AA (4.5:1) on the surface it sits on. Selected page and course
   labels keep the base's heavier weight as their emphasis.

   The first rule is a layout fix: the Canvas notice is a bare div under
   .wrap, and in the wide grid dense packing pulled the Today card up
   beside the header, above the nav. Spanning it restores the order.
   ===================================================================== */
.wrap>.note{grid-column:1/-1}

/* ---- the skin: no boxes (DESIGN.md, 2026-09-13) ----------------------
   Appended after the base rules as overrides, the pattern of 2026-09-09:
   the markup, the CSS-only tabs, sort, theme and text-size controls are
   untouched. The base still draws cards, pills, a gradient band and mono
   labels; everything below takes them away. Structure comes from spacing,
   hairlines and two weights; a warm ground and one flat dark; one accent;
   red only for a deadline; a course is a dot beside an ink name. ---- */
:root{
  --ground:#faf9f6; --surface:#faf9f6; --sunk:rgba(28,27,25,.05); --track:transparent;
  --ink:#1c1b19; --dim:rgba(28,27,25,.55); --soon-dim:rgba(28,27,25,.55); --faint:rgba(28,27,25,.38);
  --line:rgba(28,27,25,.09); --hairline:rgba(28,27,25,.09); --rule:rgba(28,27,25,.16); --smoke:rgba(28,27,25,.2);
  --green:#1a7a4a; --accent:#1e88d0; --clear:#1f8a55; --brass:#9a6200;
  --urgent:#c0392b; --urgent-ink:#fff; --urgent-wash:#fde8e4; --urgent-edge:#c0392b;
  --near:#c0392b; --near-wash:#fde8e4; --near-edge:#c0392b;
  --week:#9a6200; --week-wash:transparent; --week-edge:#9a6200;
  --c1:#3a55d8; --c2:#1f9a5f; --c3:#d19a2b; --c4:#e0703f; --c5:#d94f86; --c6:#2aa3c8; --c7:#8b5cf6; --c8:#5f7fb8;
  --wash:rgba(28,27,25,.045);
  --shadow-1:none; --shadow-2:none; --pill:transparent; --blur:0px; --grain:0;
  --next-top:transparent; --next-bot:transparent;
  --sans:-apple-system,BlinkMacSystemFont,"SF Pro Text","Helvetica Neue","Segoe UI",Roboto,sans-serif;
  --mono:var(--sans); --display:var(--sans);
}
:root:not([data-theme="light"]){@media(prefers-color-scheme:dark){
  --ground:#151514; --surface:#151514; --sunk:rgba(236,235,230,.06); --track:transparent;
  --ink:#ecebe6; --dim:rgba(236,235,230,.5); --soon-dim:rgba(236,235,230,.5); --faint:rgba(236,235,230,.34);
  --line:rgba(236,235,230,.09); --hairline:rgba(236,235,230,.09); --rule:rgba(236,235,230,.16); --smoke:rgba(236,235,230,.25);
  --green:#5fd39a; --accent:#7cc4ff; --clear:#5fd39a; --brass:#f0b95a;
  --urgent:#ff8078; --urgent-ink:#151514; --urgent-wash:#3d1e1b; --urgent-edge:#ff8078;
  --near:#ff8078; --near-wash:#3d1e1b; --near-edge:#ff8078;
  --week:#f0b95a; --week-wash:transparent; --week-edge:#f0b95a;
  --c1:#8f9bff; --c2:#5fd39a; --c3:#f0c060; --c4:#ff9a6a; --c5:#ff7fae; --c6:#6fd0ea; --c7:#b59cff; --c8:#9fb4d8;
  --wash:rgba(236,235,230,.06);
  --shadow-1:none; --shadow-2:none; --pill:transparent; --grain:0;
  --next-top:transparent; --next-bot:transparent;
}}
:root[data-theme="dark"]{
  --ground:#151514; --surface:#151514; --sunk:rgba(236,235,230,.06); --track:transparent;
  --ink:#ecebe6; --dim:rgba(236,235,230,.5); --soon-dim:rgba(236,235,230,.5); --faint:rgba(236,235,230,.34);
  --line:rgba(236,235,230,.09); --hairline:rgba(236,235,230,.09); --rule:rgba(236,235,230,.16); --smoke:rgba(236,235,230,.25);
  --green:#5fd39a; --accent:#7cc4ff; --clear:#5fd39a; --brass:#f0b95a;
  --urgent:#ff8078; --urgent-ink:#151514; --urgent-wash:#3d1e1b; --urgent-edge:#ff8078;
  --near:#ff8078; --near-wash:#3d1e1b; --near-edge:#ff8078;
  --week:#f0b95a; --week-wash:transparent; --week-edge:#f0b95a;
  --c1:#8f9bff; --c2:#5fd39a; --c3:#f0c060; --c4:#ff9a6a; --c5:#ff7fae; --c6:#6fd0ea; --c7:#b59cff; --c8:#9fb4d8;
  --wash:rgba(236,235,230,.06);
  --shadow-1:none; --shadow-2:none; --pill:transparent; --grain:0;
  --next-top:transparent; --next-bot:transparent;
}

/* ---- surfaces: none. ------------------------------------------------- */
body::before{display:none}
body{font-size:.9375rem;line-height:1.5;font-variant-numeric:tabular-nums;font-feature-settings:"tnum" 1;
  background:var(--ground)}
/* Life: the course tint is the block a class occupies, in Today and the week. */
.crow:has([style*="--c1"]),.next:has([style*="--c1"]){--tint:var(--c1)}.crow:has([style*="--c2"]),.next:has([style*="--c2"]){--tint:var(--c2)}
.crow:has([style*="--c3"]),.next:has([style*="--c3"]){--tint:var(--c3)}.crow:has([style*="--c4"]),.next:has([style*="--c4"]){--tint:var(--c4)}
.crow:has([style*="--c5"]),.next:has([style*="--c5"]){--tint:var(--c5)}.crow:has([style*="--c6"]),.next:has([style*="--c6"]){--tint:var(--c6)}
.crow:has([style*="--c7"]),.next:has([style*="--c7"]){--tint:var(--c7)}.crow:has([style*="--c8"]),.next:has([style*="--c8"]){--tint:var(--c8)}
#today .crow:not(.drow),.chip:not(.due):not(.study){background:color-mix(in srgb,var(--tint,var(--dim)) 13%,transparent);
  border:0;border-left:3px solid var(--tint,var(--dim));border-radius:0 6px 6px 0;padding:8px 12px;margin:3px 0}
.chip:not(.due):not(.study) .n::before{display:none}
.dlist{overflow:visible}
#due .row:not(.soon):hover,.wk:hover,.mrow:hover{background:var(--wash)}
@media(prefers-reduced-motion:no-preference){
  .pgbtn,.tab,.tbtn,.swbtn,a,#due .row,.wk,.mrow{transition:color .18s,background-color .18s,border-color .18s}
  .tab:active,.pgbtn:active{transform:scale(.98)}
}
a{color:var(--accent);text-decoration:none;text-underline-offset:2px}
a:hover{text-decoration:underline}
.card,.next,.wk,.linkbox{background:none;border:0;border-radius:0;padding:0;box-shadow:none}
.card:hover,.next:hover,.wk:hover,#due .row:not(.soon):hover{transform:none;box-shadow:none;background:none;border-color:transparent}
.chip:hover,.tab:hover,.mopen:hover,.alldoc:hover,#sbbtn:hover{transform:none}
.cols>section,.wrap>section,#today>.crow,#mail .mrow,.list>.row,.list>.wk,.dayrow>*,
details.rdr[open]>.nbody,details.rdr[open]>.qs,details.q[open]>.qa{animation:none}
.wrap{max-width:1440px;gap:44px;row-gap:44px;padding-top:22px}
section{gap:0}
.nowleft{gap:44px}

/* ---- the top: term and stamp on one line; the brand lives on the rail -- */
header{flex-direction:row;align-items:baseline;flex-wrap:wrap;gap:0 14px}
h1{font-size:1.0625rem;font-weight:600;letter-spacing:-.01em}
.term{font-size:.9375rem;color:var(--dim)}
.stamp{font-family:var(--sans);font-size:.8125rem;color:var(--faint);flex-basis:100%;margin-top:2px}
/* The nav: a rail down the left of a desktop screen, the six sections as a
   bottom bar on a phone (Ari, 2026-09-15/16, after Canvas). Either way each
   button is an icon over its name; the checked radio's button is ink and
   600, its icon a heavier stroke, and on the rail the accent marks its
   left edge. The nav stays a SIBLING of the radios so `~` reaches it. */
.pgnav,.pgnav.scrolled{background:none;-webkit-backdrop-filter:none;backdrop-filter:none;position:static;
  border:0;border-radius:0!important;padding:0;margin:0;display:block;top:auto;left:auto;right:auto}
.pgnav::before,.pgnav::after{display:none}
.pgnav .brand{display:none;font-size:1.0625rem;font-weight:600;letter-spacing:-.01em;color:var(--ink);text-align:center}
.tico{display:block;width:25px;height:25px}
.pgbtn{display:flex;flex-direction:column;align-items:center;gap:4px;flex:none;min-height:0;margin:0;
  font-size:max(11px,.6875rem);font-weight:400;line-height:1.1;letter-spacing:-.01em;color:var(--dim);
  padding:8px 4px;border:0;border-left:2px solid transparent;border-right:2px solid transparent;
  border-radius:0;background:none!important;box-shadow:none}
#pg-now:checked~.pgnav .pgbtn:nth-of-type(1),#pg-week:checked~.pgnav .pgbtn:nth-of-type(2),
#pg-work:checked~.pgnav .pgbtn:nth-of-type(3),#pg-review:checked~.pgnav .pgbtn:nth-of-type(4),
#pg-classes:checked~.pgnav .pgbtn:nth-of-type(5),#pg-status:checked~.pgnav .pgbtn:nth-of-type(6){
  color:var(--ink);font-weight:600;box-shadow:none;background:none}
#pg-now:checked~.pgnav .pgbtn:nth-of-type(1) .tico,#pg-week:checked~.pgnav .pgbtn:nth-of-type(2) .tico,
#pg-work:checked~.pgnav .pgbtn:nth-of-type(3) .tico,#pg-review:checked~.pgnav .pgbtn:nth-of-type(4) .tico,
#pg-classes:checked~.pgnav .pgbtn:nth-of-type(5) .tico,#pg-status:checked~.pgnav .pgbtn:nth-of-type(6) .tico{stroke-width:2.1}
/* On a phone the .tabs box leaves the top for the bottom of the screen,
   where a thumb is. Fixed, not sticky -- it stays put while the page
   scrolls under it. */
@media(max-width:719px){
  .pgnav,.pgnav.scrolled{display:contents}   /* not a zero-height item taking .wrap's 44px gap */
  .pgnav .tabs{display:flex;position:fixed;left:0;right:0;bottom:0;z-index:40;background:var(--ground);
    border-top:1px solid var(--rule);justify-content:space-around;
    padding:7px max(4px,env(safe-area-inset-left)) calc(7px + env(safe-area-inset-bottom)) max(4px,env(safe-area-inset-right))}
  .pgnav .pgbtn{flex:1 1 0;min-height:46px;padding:2px;border:0}
  .wrap{padding-bottom:calc(84px + env(safe-area-inset-bottom))}   /* the bar covers the page's end otherwise */
}
/* On a desktop the rail: fixed to the left edge, the brand at the top, a
   hairline on its right; the page keeps clear of it with its padding. */
@media(min-width:720px){
  :root{--railw:80px}
  .pgnav,.pgnav.scrolled{position:fixed;left:0;top:0;bottom:0;z-index:40;width:calc(var(--railw) + env(safe-area-inset-left));
    display:flex;flex-direction:column;align-items:stretch;justify-content:flex-start;overflow-y:auto;
    padding:20px 0 14px env(safe-area-inset-left);
    background:var(--ground);border-right:1px solid var(--hairline)}   /* the base rule centres; a rail starts at the top */
  .pgnav .brand{display:block;margin-bottom:24px}
  .pgnav .tabs{display:flex;flex-direction:column;gap:2px}
  #pg-now:checked~.pgnav .pgbtn:nth-of-type(1),#pg-week:checked~.pgnav .pgbtn:nth-of-type(2),
  #pg-work:checked~.pgnav .pgbtn:nth-of-type(3),#pg-review:checked~.pgnav .pgbtn:nth-of-type(4),
  #pg-classes:checked~.pgnav .pgbtn:nth-of-type(5),#pg-status:checked~.pgnav .pgbtn:nth-of-type(6){border-left-color:var(--accent)}
  header .hrow{display:none}
  /* Centred in the space to the right of the rail, not in the whole
     screen: the left margin is the rail's width or half the slack past
     1440px, whichever is more. Padded alike on both sides. */
  .wrap{max-width:1440px;margin-left:max(calc(var(--railw) + env(safe-area-inset-left)),calc((100vw + var(--railw) + env(safe-area-inset-left) - 1440px) / 2));margin-right:0;padding-left:40px;padding-right:40px}
}
/* 8. Paper has no rail: the page prints from its left margin. */
@media print{.pgnav,.pgnav.scrolled{display:none}.wrap{padding-left:18px}}
@media(min-width:1100px){.wrap{column-gap:64px;row-gap:44px;padding-top:22px}}
@media(min-width:720px)and(max-width:1099px){.wrap{column-gap:48px;row-gap:44px}}

/* ---- a section: a heading with its note at the right, on a rule ------- */
h2{display:flex;align-items:baseline;justify-content:space-between;gap:16px;
  font-size:1.125rem;font-weight:600;text-transform:none;letter-spacing:-.01em;color:var(--ink);
  padding-bottom:9px;border-bottom:1px solid var(--rule);margin-bottom:2px}
h2 .hcount,h2 .cal{font-size:.8125rem;font-weight:400;color:var(--dim);margin-left:auto;text-transform:none;letter-spacing:0}
h2 .cal{color:var(--accent)}
.nh{font-family:var(--sans);font-size:.9375rem;text-transform:none;letter-spacing:0;color:var(--ink);font-weight:600}
h3,h4,.ntitle,.what,.chip .n,.dname,.crow .what,#due .row .what,.msub,b,strong{font-weight:600}
.note{color:var(--dim);font-size:.9375rem;line-height:1.5;padding-top:13px}
.note.alarm{color:var(--urgent);background:var(--urgent-wash);border-inline-start:3px solid var(--urgent);
  border-radius:0 6px 6px 0;padding:10px 14px}
.wrap>.note{padding-top:0}
.when,.crow .when,.chip .t,.pvmeta,.vmemo,.mfrom,.mstamp,.att,.nmeta,.nweek,.where,.who,summary::after{font-family:var(--sans)}
.nc,.note code{font-family:ui-monospace,SFMono-Regular,Menlo,monospace;font-size:.8125rem;border-radius:4px;background:var(--sunk)}

/* ---- next class: the page's heading, not a band ----------------------- */
section:has(.next)>h2{display:none}
.next{color:var(--ink);gap:8px;background:color-mix(in srgb,var(--tint,var(--accent)) 14%,transparent);
  border-left:4px solid var(--tint,var(--accent));border-radius:0 12px 12px 0;padding:26px 28px}
.next .big{font-size:2.75rem;font-weight:700;letter-spacing:-.03em;line-height:1.05;color:var(--tint,var(--ink))}
.next .meta{color:var(--ink);opacity:1;font-size:1.0625rem;margin-top:0}
.next .meta::before{content:"Next class  ";color:var(--tint,var(--ink));font-weight:600;white-space:pre}
#pvlabel{font-size:.9375rem;border:0;padding:0;margin:18px 0 4px}
.pvmeta{font-size:.8125rem;color:var(--dim);opacity:1}
.pvsum,.pvnone{font-size:.9375rem;font-style:normal;line-height:1.55;max-width:60ch;margin:4px 0 0}
.pvnone{color:var(--dim);opacity:1}
.vmemo{font-size:.75rem;color:var(--faint);opacity:1}

/* ---- rows: ink names, dim facts, a hairline between ------------------- */
.crow,.row,#due .row,.mrow,.wk,.dayrow{border-radius:0;margin:0;background:none}
.crow,.row,#due .row{padding:11px 0;border-bottom:1px solid var(--line);gap:4px 20px}
.crow .when,.crow .where,.when,.where,#due .where{font-size:.9375rem;color:var(--dim)}
.what,.crow .what,#due .row .what{font-size:.9375rem;letter-spacing:0}
.crow .what,.crow .what span,.row .what,.row .what span,.chip .n,.ncourse,.tab,.what span[style],
.crow .what[style],.row .what[style],.chip .n[style],.ncourse[style],.tab[style]{color:var(--ink)!important}
.who{font-size:.8125rem;color:var(--dim)}
.needs{font-size:.8125rem;color:var(--dim)}
#today .crow.drow,#today .crow.drow .when,#today .crow.drow .what,#today .crow.drow .what span,
#today .crow.drow .where a{background:none;border:0;margin:0;padding-inline:0;color:var(--urgent)!important}
#today .crow.drow{padding:11px 0;border-bottom:1px solid var(--line)}
#today{flex:none;justify-content:flex-start}
section:has(#today){align-self:start}
/* A free day: the empty Today list follows the next class instead of
   leading the page as a full-width strip (the base's order:1). */
@media(min-width:720px){
  section:has(#today):not(:has(#today .crow)){order:3;grid-column:1/-1}
  .wrap:has(#today):not(:has(#today .crow)) .nowleft{order:2}
}
/* The course dot: a 7px disc in the course's tint, before the name. The
   tint comes from a generated .c-<CODE>{--tint} rule after the page. */
.chip .n::before,#due .row>.what::before,.wk .ncourse::before,.tab[title]::before{content:"";display:inline-block;
  width:9px;height:9px;border-radius:50%;background:var(--tint,var(--dim));margin-right:9px;vertical-align:0}
.chip.due .n::before,.chip.study .n::before{display:none}

/* ---- deadlines: red text, brass for the rest of the week; no wash ----- */
.row.soon,#due .row.soon{background:none;border-inline-start:0;margin-inline:0;padding-inline:0;border-radius:0;
  border-bottom-color:var(--line);--dim:var(--soon-dim)}
.row.soon+.row.soon{margin-top:0}
.row.soon .when,.row.soon .what,.row.soon .what span{color:var(--urgent)!important}
.row.soon.due-week .when,.row.soon.due-week .what,.row.soon.due-week .what span{color:var(--brass)!important}
.cd,.drafted,.attpct,.mcat{font-family:var(--sans);font-size:.8125rem;text-transform:none;letter-spacing:0;
  border:0;border-radius:0;padding:0;background:none;font-weight:600;margin-left:8px;vertical-align:0}
.cd,.row.soon:not(.due-near):not(.due-week) .cd,.row.soon.due-near .cd{background:var(--urgent);color:var(--urgent-ink);border-radius:999px;padding:2px 9px;font-size:.75rem}
.row.soon.due-week .cd{background:var(--brass);color:#fff;border-radius:999px;padding:2px 9px;font-size:.75rem}
.att.high{color:var(--clear);font-weight:600}
.att.low{color:var(--urgent);font-weight:600}
.drafted{color:var(--accent)}
.attpct,.attpct.clear{color:var(--clear);font-weight:400}
.attpct.brass{color:var(--brass);font-weight:600}
.mcat{color:var(--brass);background:color-mix(in srgb,var(--brass) 14%,transparent);border-radius:999px;padding:2px 9px;font-size:.75rem;font-weight:600;margin-left:0}
@media print{.row.soon,#due .row.soon{background:none}}

/* ---- the week: a day is a heading, then rows ---------------------------- */
#week>.list,#due>.list,#nt>.list,#rv>.list{max-width:none}
.dayrow{padding:6px 0 10px}
.dname{font-size:1.0625rem;font-weight:600;color:var(--ink);padding:0 0 6px}
.dayrow.today .dname{color:var(--accent)}
.free,.dayrow.free .dname{color:var(--dim);font-weight:400;font-size:.9375rem}
.chip,.chip.due,.chip.study{border:0;border-bottom:1px solid var(--line);background:none;border-radius:0;
  padding:9px 0;margin:0;font-family:var(--sans);font-size:.9375rem}
.chip .t{font-size:.9375rem;color:var(--dim);font-weight:400;background:none;padding:0;border-radius:0}
.chip .n{font-size:.9375rem}
.chip .r{color:var(--dim)}
.chip.due{border-inline-start:3px solid var(--urgent);background:var(--urgent-wash);padding-inline-start:10px;border-radius:0 6px 6px 0}
.chip.due .t,.chip.due .n,.chip.due .r,.chip.due.due-now .t,.chip.due.due-near .t{color:var(--urgent)!important;background:none;padding:0}
.chip.due.due-week{border-inline-start-color:var(--brass);background:none}
.chip.due.due-week .t,.chip.due.due-week .n,.chip.due.due-week .r{color:var(--brass)!important}
.chip.study{border-inline-start:3px dashed var(--accent);background:color-mix(in srgb,var(--accent) 6%,transparent)}
.chip.study .n,.chip.study .r,.chip.study .t{color:var(--dim)!important;font-weight:400}

/* ---- the course rail: one component on every page -----------------------
   Dot, name and count on three fixed columns, so every row lines up down
   the rail whatever the name's length; the same rail width on Week,
   Assignments, Review and Classes; the chosen row's wash starts on the
   heading's left edge. "All" keeps the dot's column empty so its name
   sits on the same line as the others. */
.tabbar{--line:transparent}
.tabbar .tab{--sunk:color-mix(in srgb,var(--tint,var(--dim)) 14%,transparent)}
.tabbar .tab,#due>.tabbar .tab,#rv>.tabbar .tab,#nt>.tabbar .tab,#week>.tabbar .tab{border:0;border-radius:6px;
  padding:7px 10px;margin:0 0 0 -10px;font-size:.9375rem;font-weight:400;line-height:1.35;background:none;
  display:grid;grid-template-columns:9px minmax(0,1fr) 2.5em;column-gap:10px;align-items:baseline;text-align:left}
.tab::before,.tab[title]::before{content:"";display:block;width:9px;height:9px;border-radius:50%;margin:0;
  background:var(--tint,transparent);align-self:start;margin-top:.45em}
.tabn,.tabn.zero{background:none;border:0;padding:0;margin:0;font-size:.8125rem;color:var(--dim);opacity:1;
  text-align:right;font-variant-numeric:tabular-nums}
#due,#rv,#nt,#week{grid-template-columns:250px minmax(0,1fr)}
#due>.tabbar,#rv>.tabbar,#nt>.tabbar,#week>.tabbar{border-right:0;padding:0 24px 0 0;gap:2px}
#nt>.tabbar .sortbtn{margin:12px 0 0;justify-self:start}
@media(max-width:719px){
  .tabbar .tab{border:0;border-radius:0;padding:5px 12px 5px 0;margin:0;display:inline-grid}
}

/* ---- status: the numbers in weight, the rest in prose ----------------- */
.gpaheads{gap:14px 40px;margin-bottom:18px}
.gpanum{font-family:var(--sans);font-size:1.75rem;font-weight:600;letter-spacing:-.02em;line-height:1.1;color:var(--accent)}
.gpalbl{font-size:.9375rem;color:var(--ink)}
.gpasub{font-size:.8125rem;color:var(--dim)}
.att{font-family:var(--sans);font-size:inherit}
.att.clear{color:var(--clear)}
.att.brass{color:var(--brass);font-weight:600}
.prof{font-size:.8125rem}

/* ---- mail, classes, review: the same rows ------------------------------ */
.mrow{padding:11px 0;border-bottom:1px solid var(--line)}
.msub{font-size:.9375rem}
.mfrom,.mstamp{font-size:.8125rem;color:var(--dim);opacity:1}
.mopen,.sortbtn,#sbbtn,.alldoc{font-family:var(--sans);border:1px solid var(--rule);border-radius:8px;padding:5px 12px;
  font-size:.875rem;color:var(--ink);background:none;text-decoration:none}
.mopen:hover,.sortbtn:hover,#sbbtn:hover,.alldoc:hover{border-color:var(--ink)}
details.mrest{border-top:0;padding-top:8px}
.wk{padding:14px 0;border-bottom:1px solid var(--line)}
.wkhead{gap:2px}
.ntitle{font-size:.9375rem}
.nmeta,.nweek,.ncourse{font-size:.8125rem;color:var(--dim)}
.wksum{font-size:.9375rem;color:color-mix(in srgb,var(--ink) 78%,transparent)}
.wkact a,details.rdr>summary{font-family:var(--sans);font-size:.875rem;color:var(--accent);border:0;padding:0;background:none}
.nfig pre.mermaid{border-radius:6px}
.alldoc{margin-top:8px}

/* ---- settings: label, control, hairline -------------------------------- */
.setrow{border-top:1px solid var(--line);padding:12px 0}
.setlbl{font-weight:400}
.theme,.swseg{gap:18px;background:none;border:0;border-radius:0;padding:0}
.tbtn,.swbtn{font-family:var(--sans);font-size:.9375rem;color:var(--dim);background:none;border:0;border-radius:0;
  padding:0 0 2px;border-bottom:1.5px solid transparent}
.tbtn:hover,.swbtn:hover{color:var(--ink)}
.tbtn[aria-pressed=true],.swbtn[aria-pressed=true]{background:none;box-shadow:none;color:var(--ink);font-weight:600;border-bottom-color:var(--ink)}
.sbn{font-size:.9375rem}
.sbnum{font-weight:600}
"""


LIVE_JS = """
<script>
// Progressive enhancement. The page above already renders from data baked in at
// build time, so it is complete and correct with no script at all -- opened from
// disk, or in any viewer that does not serve the mcp capability. When the
// viewer DOES answer, the same regions are re-rendered from Google Calendar,
// which is where this tool writes every class and deadline. That makes the
// phone view live instead of up-to-a-day stale.
(function () {
  var CAL = "Google Calendar";
  var live = document.getElementById("live");
  function note(text, tone) {
    if (!live) return;
    live.textContent = text;
    live.style.color = tone ? "var(--" + tone + ")" : "";
  }
  function esc(v) {
    return String(v == null ? "" : v).replace(/[&<>"]/g, function (c) {
      return {"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;"}[c];
    });
  }
  function code(summary) { return String(summary || "").split(" \\u2014 ")[0]; }
  // Mirrors named() in the generator. Without it the live re-render puts the
  // codes straight back, silently undoing the baked-in names.
  function named(c) {
    var s = String(c || ""), i = s.indexOf(" (");
    var base = i < 0 ? s : s.slice(0, i), tail = i < 0 ? "" : s.slice(i);
    var full = (window.CLASS_NAMES || {})[base];
    if (!full) return s;
    var trimmed = full.replace(/\\s*\\([A-Za-z]{2,5}[\\s-]?\\d{3,4}\\)\\s*$/, "").trim();
    return (trimmed || base) + tail;
  }
  function hhmm(d) {
    return String(d.getHours()).padStart(2, "0") + ":" +
           String(d.getMinutes()).padStart(2, "0");
  }
  var DAY = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];
  var MON = ["Jan","Feb","Mar","Apr","May","Jun","Jul","Aug","Sep","Oct","Nov","Dec"];
  // Mirrors dashboard.short_room(). It was CALLED in the week render and
  // never defined, so the whole live pass threw a ReferenceError the moment
  // any event carried a room -- which is every class. Today re-rendered,
  // then the script died: week, Due and the panel kept their baked values
  // and the stamp sat on "connecting" forever.
  function shortRoom(v) {
    var t = String(v == null ? "" : v).trim().split(/\\s+/);
    return t[t.length - 1] || "";
  }
  function dayLabel(d) { return DAY[d.getDay()] + " " + d.getDate() + " " + MON[d.getMonth()]; }
  // The week grid, from seven days of baked or live rows. Mirrors week_rows()
  // in Python: both the live pass and the Shabbat button paint through here,
  // because a run of free days is ONE row, and a study block swapped into
  // the middle of a run has to split it -- per-row surgery cannot.
  //   base: [{iso, chips}] for the 7 days, chips = due + class rows WITHOUT
  //         study rows (window.WEEK_BASE; the live pass rebuilds it)
  function paintWeek(base, now) {
    var wk = document.querySelector("#week .list");
    if (!wk || !base) return;
    var days = base.map(function (b) {
      var d = new Date(b.iso.slice(0, 4), b.iso.slice(5, 7) - 1, b.iso.slice(8, 10));
      return { d: d, iso: b.iso, chips: b.chips + ((window.STUDY_CHIPS || {})[b.iso] || "") };
    });
    var rows = "", i = 0;
    while (i < days.length) {
      var j = i;
      if (!days[i].chips) { while (j + 1 < days.length && !days[j + 1].chips) j++; }
      var first = days[i], last = days[j], today = false, isos = [];
      for (var k = i; k <= j; k++) { isos.push(days[k].iso); if (sameDay(days[k].d, now)) today = true; }
      var label = sameDay(first.d, now) ? "Today" : dayLabel(first.d);
      if (j > i) label += " \u2013 " + DAY[last.d.getDay()] + " " + last.d.getDate();
      else if (label === "Today") label += " \u00b7 " + dayLabel(first.d);
      rows += '<div class="dayrow' + (today ? " today" : "") + (first.chips ? "" : " free") +
              '" data-day=' + first.iso + (j > i ? ' data-days="' + isos.join(",") + '"' : "") +
              '><div class=dname>' + label + '</div><div class=dlist>' +
              (first.chips || '<span class=free>nothing scheduled</span>') + '</div></div>';
      i = j + 1;
    }
    wk.innerHTML = rows;
  }
  // On window so the test harness can paint a known week through the SAME
  // function the live pass uses, and compare it with week_rows() in Python.
  window.paintWeek = paintWeek;
  // The generator writes each course code into its Due tab's title, so the
  // tab bar IS the mapping from code to label and tint. Read by the week grid
  // and by Due next both -- the calendar carries all-day events that are not
  // coursework (the chagim, LABOR DAY, a soccer fixture), and neither list
  // should show them as something owed.
  function courseTabs() {
    return [].slice.call(document.querySelectorAll("#due .tabbar .tab"));
  }
  function courseCodes() {
    return courseTabs().map(function (t) { return t.getAttribute("title") || ""; });
  }
  // Mirrors dashboard.is_due_soon()/due_tier(). Whole days between two
  // local midnights, NOT a millisecond division: an event 6.9 days out is
  // 6 days away by every reading a person gives it, and dividing raw
  // milliseconds also drifts by an hour across a DST boundary.
  function daysLeft(when, from) {
    var a = new Date(from.getFullYear(), from.getMonth(), from.getDate());
    var b = new Date(when.getFullYear(), when.getMonth(), when.getDate());
    return Math.round((b - a) / 86400000);
  }
  // The hue of a deadline by days left -- the same tier in Due next and on
  // the week grid, so one deadline is one colour wherever it shows.
  function tier(n) {
    if (n <= 0) return "due-now";
    if (n <= 2) return "due-near";
    return "due-week";
  }
  function dueChip(x, codes, tabs, now) {
    var c = code(x.summary), tab = tabs[codes.indexOf(c)];
    var t = now && daysLeft(x.s, now) <= 7 ? " " + tier(daysLeft(x.s, now)) : "";
    var tint = tab ? tab.style.color : "";
    var title = String(x.summary || ""), i = title.indexOf("\u2014 ");
    // Mirrors due_time(): the hour lives in the description because the event
    // itself is all-day and carries no start time of its own.
    var m = /^\\s*due\\s+(\\d{1,2}:\\d{2})/.exec(String(x.description || ""));
    var at = m ? m[1] : "";
    // First line only, mirroring split_source(): the second line is the
    // Canvas URL, which is not a tooltip.
    var tip = String(x.description || "").split("\\n")[0].trim();
    return '<span class="chip due' + t + ' c-' + esc(c) + '" title="' + esc(tip) + '">' +
           '<b class=t>due' + (at ? " " + esc(at) : "") + '</b>' +
           '<span class=n' + (tint ? ' style="color:' + esc(tint) + '"' : '') +
           '>' + esc(named(c)) + '</span>' +
           '<span class=r>' + esc(i >= 0 ? title.slice(i + 2) : title) + '</span></span>';
  }
  // Local date parts, NOT toISOString(): that converts to UTC first, so for
  // anyone west of Greenwich a midnight-local date stamps as the previous day
  // and every study chip would be filed one row too early. The Python side
  // keys on date.isoformat(), which is local by construction.
  function isoDay(d) {
    return d.getFullYear() + "-" +
           String(d.getMonth() + 1).padStart(2, "0") + "-" +
           String(d.getDate()).padStart(2, "0");
  }
  function sameDay(a, b) {
    return a.getFullYear() === b.getFullYear() && a.getMonth() === b.getMonth() &&
           a.getDate() === b.getDate();
  }

  // Mirrors studybuddy.notes.last_covered(). The baked payload is every note with a
  // summary, per course, already ordered so the last one that fits wins: later
  // week first, and inside a week the lecture Ari recorded himself beats the
  // slide write-up. Filtering by week is the point -- the live pass used to
  // take the newest note of the term, which in September meant November.
  function mondayOf(d) {
    var m = new Date(d.getFullYear(), d.getMonth(), d.getDate());
    m.setDate(m.getDate() - ((m.getDay() + 6) % 7));
    return isoDay(m);
  }
  function lastCovered(course, when) {
    var all = (window.LAST_NOTE || {})[course] || [], week = mondayOf(when),
        best = null;
    for (var i = 0; i < all.length; i++) {
      if (all[i].w <= week) best = all[i];
    }
    return best;
  }

  // The next class, and the panel that follows it, recomputed from a clock
  // reading passed IN.
  //
  // Every other region on this page is a snapshot of a day and stays true
  // until the DATA changes. This pair is a claim about the current minute,
  // so it goes wrong simply by being read later -- and it did: `next_up`
  // bakes the answer for the instant the file was generated, and only the
  // live calendar pass ever corrected it. With the connector unreachable a
  // dashboard built at 14:48 still named a 15:00 class at 16:00, which is
  // the one moment the page is the only thing Ari has.
  //
  // Called three times over: from the baked class list on load, from the
  // live pass when the calendar answers, and on a timer so an open tab
  // rolls over on its own.
  function renderNext(timed, now) {
    var upcoming = timed.filter(function (x) { return x.s > now; })[0];
    var nm = document.getElementById("nextname"), mt = document.getElementById("nextmeta");
    if (upcoming && nm && mt) {
      nm.textContent = named(code(upcoming.summary));
      mt.textContent = dayLabel(upcoming.s) + " \\u00b7 " + hhmm(upcoming.s) + "\\u2013" +
                       hhmm(upcoming.e) + " \\u00b7 " + (upcoming.location || "room not set");
    }

    // The previous-class panel, re-rendered with everything else. It used to
    // be baked only, so as the day moved the next class updated around it and
    // the panel kept describing a subject Ari had already been to. Same shape
    // of bug as the course codes: two renderers, one of them forgotten.
    var pvLabel = document.getElementById("pvlabel");
    var pvBody = document.getElementById("pvbody");
    if (upcoming && pvLabel && pvBody) {
      var subject = code(upcoming.summary).split(" (")[0];
      var done = timed.filter(function (x) {
        return x.e <= now && code(x.summary).split(" (")[0] === subject;
      });
      var prev = done.length ? done[done.length - 1] : null;
      pvLabel.innerHTML = "Summary of " + esc(named(subject)) +
                          "\u2019s last class";
      if (!prev) {
        pvBody.innerHTML = '<p class=pvnone>This is the first session of ' +
                           'this course, so there is nothing to catch up on.</p>';
      } else {
        var said = lastCovered(subject, prev.s);
        // No pvhead: the label above already names the course. Dropped here
        // too -- a fix applied to one of these two renderers and not the
        // other is the recurring bug on this page.
        pvBody.innerHTML =
          '<div class=pvmeta>' + dayLabel(prev.s) + " \u00b7 " + hhmm(prev.s) +
          "\u2013" + hhmm(prev.e) + " \u00b7 " +
          esc(prev.location || "room not set") + '</div>' +
          (said ? '<p class=pvsum>' + esc(said.s) + '</p>' +
                  (said.t ? '<p class=vmemo>' + esc(said.t) + '</p>' : '')
                : '<p class=pvnone>No notes for this class yet. They appear ' +
                  'the week after its first slides are posted.</p>');
      }
    }
  }

  function render(events) {
    var now = new Date();
    var timed = [], allDay = [];
    events.forEach(function (ev) {
      if (ev.status === "cancelled") return;
      if (ev.start && ev.start.dateTime) {
        timed.push({s: new Date(ev.start.dateTime),
                    e: new Date(ev.end && ev.end.dateTime),
                    summary: ev.summary, location: ev.location});
      } else if (ev.start && ev.start.date) {
        // All-day: a date-only value parses as UTC midnight, which lands on the
        // previous day west of Greenwich. Build it in local time instead.
        //
        // Take the DATE PART first. The connector returns a full timestamp
        // here -- "2026-09-09T00:00:00Z", not "2026-09-09" -- and splitting
        // the whole string on "-" made the day "09T00:00:00Z", so the date
        // came out NaN and every deadline was silently dropped from Due.
        var p = String(ev.start.date).slice(0, 10).split("-");
        allDay.push({s: new Date(+p[0], +p[1] - 1, +p[2]),
                     summary: ev.summary, description: ev.description});
      }
    });
    timed.sort(function (a, b) { return a.s - b.s; });
    allDay.sort(function (a, b) { return a.s - b.s; });
    TIMED = timed;                     // the timer below follows the live copy

    // The class colour, from the Due tab bar, exactly as Due next reads it.
    // The baked render colours every class name per course; this pass
    // REPLACES those rows, and without the same inline colour the names
    // fell back to --ink -- white in dark mode, which is what Ari saw on
    // the web while the phone still showed the baked render.
    function tintOf(c) {
      var tab = courseTabs()[courseCodes().indexOf(c)];
      return tab ? tab.style.color : "";
    }
    function tinted(c) {
      var tint = tintOf(c);
      return tint ? ' style="color:' + esc(tint) + '"' : '';
    }

    var todayEls = timed.filter(function (x) { return sameDay(x.s, now); });
    var el = document.getElementById("today");
    if (el) {
      // Deadlines lead the card, as on the week grid. Mirrors due_row():
      // the red block, the hour, the Canvas link, in the class row's shape.
      var tdCodes = courseCodes();
      var todayDue = allDay.filter(function (x) {
        return sameDay(x.s, now) && tdCodes.indexOf(code(x.summary)) >= 0;
      }).sort(function (a, b) {
        return String(a.summary).localeCompare(String(b.summary));
      }).map(function (x) {
        var c = code(x.summary), d = String(x.description || "");
        var title = String(x.summary || ""), i = title.indexOf("\\u2014 ");
        var m = /^\\s*due\\s+(\\d{1,2}:\\d{2})/.exec(d), at = m ? m[1] : "";
        var nl = d.indexOf("\\n"), url = nl < 0 ? "" : d.slice(nl + 1).trim();
        var link = url.indexOf("https://") === 0
          ? '<a class=src href="' + esc(url) + '" target=_blank rel="noopener noreferrer">submit on Canvas</a>'
          : "";
        return '<div class="crow drow ' + tier(daysLeft(x.s, now)) + '"><div class=when>due ' +
               (at ? esc(at) : "today") + '</div><div class=where>' + link +
               '</div><div class=what><span' + tinted(c) + '>' + esc(named(c)) +
               '</span> \\u00b7 ' + esc(i >= 0 ? title.slice(i + 2) : title) + '</div></div>';
      }).join("");
      el.innerHTML = todayDue + (todayEls.length ? todayEls.map(function (x) {
        var c = code(x.summary);
        return '<div class=crow><div class=when>' + hhmm(x.s) + "\\u2013" + hhmm(x.e) +
               '</div><div class=where>' + esc(x.location || "room not set") +
               '</div><div class=what' + tinted(c) + '>' + esc(named(c)) +
               '</div></div>';
      }).join("") : '<div class=note>No classes today.</div>');
    }

    renderNext(timed, now);

    // The grid is the .list INSIDE the card: the card also holds the class
    // list and the radios that drive it, and replacing the whole card would
    // destroy the filter, as it once did to Due next.
    if (document.querySelector("#week .list")) {
      // Rolling window from TODAY, matching the baked HTML. A Monday-start
      // week is mostly history by Friday; this way every row is still ahead.
      var first = new Date(now);
      first.setHours(0, 0, 0, 0);
      var wkCodes = courseCodes(), wkTabs = courseTabs(), base = [];
      for (var i = 0; i < 7; i++) {
        var d = new Date(first); d.setDate(first.getDate() + i);
        var items = timed.filter(function (x) { return sameDay(x.s, d); });
        // Deadlines lead the day, matching the baked grid. Rendered here too
        // because the live pass REPLACES this grid wholesale: a row written
        // only in Python vanishes the moment the calendar answers, which is
        // the trap that has caught the course names, the Canvas links and the
        // last-class summary on this page already.
        var chips = allDay.filter(function (x) {
          return sameDay(x.s, d) && wkCodes.indexOf(code(x.summary)) >= 0;
        }).sort(function (a, b) {
          return String(a.summary).localeCompare(String(b.summary));
        }).map(function (x) { return dueChip(x, wkCodes, wkTabs, now); }).join("");
        chips += items.map(function (x) {
          var room = shortRoom(x.location), c = code(x.summary);
          return '<span class="chip c-' + esc(c) + '" title="' + esc(x.location || "") + '">' +
                 '<span class=t>' + hhmm(x.s) + '</span><span class=n' + tinted(c) + '>' +
                 esc(named(c)) + '</span>' +
                 (room ? '<span class=r>' + esc(room) + '</span>' : "") + '</span>';
        }).join("");
        base.push({ iso: isoDay(d), chips: chips });
      }
      // Study blocks live in the plan, not in the calendar, so rebuilding
      // this grid from calendar data alone DELETED them. paintWeek() attaches
      // them from window.STUDY_CHIPS, and keeps the base so the Shabbat button
      // can repaint with the other plan later.
      window.WEEK_BASE = base;
      paintWeek(base, now);
    }

    // Due is a FILTERED list, so the live pass has to respect the filter it
    // renders into. Assigning dueEl.innerHTML destroyed the tab bar and the
    // radios driving it, and wrote rows with no course class, outside .list
    // -- so every `#dn-N:checked~.list>:not(.c-CODE)` rule missed them. A
    // deadline then showed on All and vanished under its own course.
    var dueEl = document.getElementById("due");
    var dueList = dueEl && dueEl.querySelector(".list");
    if (dueEl && dueList) {
      // The generator writes the course code into each tab's title, so the
      // tab bar is the mapping from code to label and tint. Reading it back
      // beats duplicating the palette here, where it would drift.
      var tabs = courseTabs(), codes = courseCodes();
      var seen = {};
      // Mirrors needs_note() in the generator, from the map it baked into
      // the card. Without this the note survives exactly until the calendar
      // answers -- the same trap as the Canvas link and the course names.
      var needs = {}, undrafted = {};
      try { needs = JSON.parse(dueEl.getAttribute("data-needs") || "{}"); }
      catch (e) { needs = {}; }
      try { undrafted = JSON.parse(dueEl.getAttribute("data-undrafted") || "{}"); }
      catch (e) { undrafted = {}; }
      // The baked start-with-Claude links, carrying the assignment text
      // Canvas gave at build time. A row not in the map gets a link built
      // from the row alone.
      var chat = {};
      try { chat = JSON.parse(dueEl.getAttribute("data-chat") || "{}"); }
      catch (e) { chat = {}; }
      // The uploaded drafts, keyed on the Canvas URL: mirrors
      // drafts_by_canvas(). Rebuilt from this map rather than kept in the
      // DOM, because the rows below are removed wholesale.
      var drafts = {};
      try { drafts = JSON.parse(dueEl.getAttribute("data-drafts") || "{}"); }
      catch (e) { drafts = {}; }
      function urlOf(d) {
        var s = String(d || ""), i = s.indexOf("\\n");
        return i < 0 ? "" : s.slice(i + 1).trim();
      }
      // Mirrors draft_links(): the PDF or workbook first, then the Doc.
      function draftLinks(d) {
        if (!d) return "";
        var out = [];
        if (d.source) out.push('<a class="src draft" href="' + esc(d.source) +
                               '" target=_blank rel="noopener noreferrer">' +
                               esc(d.source_name || "file") + '</a>');
        if (d.pdf) out.push('<a class="src draft" href="' + esc(d.pdf) +
                            '" target=_blank rel="noopener noreferrer">PDF</a>');
        if (d.tex) out.push('<a class="src draft" href="' + esc(d.tex) +
                            '" target=_blank rel="noopener noreferrer">.tex</a>');
        if (d.sheet) out.push('<a class="src draft" href="' + esc(d.sheet) +
                              '" target=_blank rel="noopener noreferrer">workbook</a>');
        if (d.doc) out.push('<a class="src draft" href="' + esc(d.doc) +
                            '" target=_blank rel="noopener noreferrer">open draft</a>');
        return out.join(" · ");
      }
      var DRAFTED = '<span class=drafted>Draft ready</span>';
      function joinWhere(a, b) { return [a, b].filter(Boolean).join(" · "); }
      // Mirrors claim_drafts(): index -> registry key, each draft at most
      // once. By Canvas URL first; an event with no link then claims the one
      // unclaimed draft of its course, title and day, or nothing.
      function claimDrafts(list) {
        var out = {}, taken = {}, unlinked = {}, order = [];
        list.forEach(function (x, idx) {
          var url = urlOf(x.description);
          if (url) {
            if (drafts[url] && !taken[url]) { out[idx] = url; taken[url] = true; }
          } else {
            var t = String(x.summary || ""), j = t.indexOf("\\u2014 ");
            var key = code(x.summary) + "\\u0000" + (j >= 0 ? t.slice(j + 2) : t) +
                      "\\u0000" + isoDay(x.s);
            if (!unlinked[key]) { unlinked[key] = []; order.push(key); }
            unlinked[key].push(idx);
          }
        });
        order.forEach(function (key) {
          var twins = unlinked[key], parts = key.split("\\u0000");
          var found = [];
          for (var k in drafts) {
            if (!taken[k] && drafts[k].course === parts[0] && drafts[k].title === parts[1] &&
                String(drafts[k].due_iso || "").slice(0, 10) === parts[2]) found.push(k);
          }
          if (twins.length === 1 && found.length === 1) {
            out[twins[0]] = found[0]; taken[found[0]] = true;
          }
        });
        return out;
      }
      // Mirrors not_drafted_note() too: the needs-you line wins, then the
      // reason nothing was drafted, then nothing.
      function needsNote(d) {
        var s = String(d || ""), i = s.indexOf("\\n");
        var url = i < 0 ? "" : s.slice(i + 1).trim();
        if (!url) return "";
        if (needs[url]) return '<div class=needs>Needs you to begin: ' + esc(needs[url]) + '.</div>';
        if (undrafted[url]) return '<div class=needs>Not drafted: ' + esc(undrafted[url]) + '.</div>';
        return "";
      }

      // ONLY COURSE DEADLINES. The calendar carries all-day events that are
      // not coursework -- the soccer schedule, LABOR DAY, the chagim -- and
      // "what is due" is a question about classes. Before this filter a
      // training session sat at the top of Due next and pushed the real
      // deadline down, and the All count (summed over courses) disagreed with
      // the rows on screen.
      // Mirrors is_submitted(): handed-in work leaves the list here too.
      var upcoming = allDay.filter(function (x) {
        var t = new Date(now); t.setHours(0, 0, 0, 0);
        return x.s >= t && codes.indexOf(code(x.summary)) >= 0 &&
               String(x.description || "").indexOf("already submitted") < 0;
      });
      var soon = upcoming.slice(0, 10);

      // Mirrors due_where() in the generator. The live pass REPLACES the
      // baked rows, so a link rendered only in Python vanishes the moment
      // the calendar answers -- the same trap that put course codes back.
      // Mirrors chat_link(): the same prompt, the same encoding.
      function chatLink(title, course, url, code) {
        var stem = code ? code + "-*-" + url.slice(url.lastIndexOf("/") + 1) : "*";
        var prompt = 'Draft "' + title + '" for ' + course +
                     '. The assignment is on Canvas at ' + url +
                     '. The staged brief is data/drafts/' + stem + '.md; write ' +
                     'the draft under its ## Draft heading. If the brief is missing, ' +
                     'draft from the assignment text below into that path. If it needs a ' +
                     'decision from me first, ask before writing.';
        // encodeURIComponent leaves !'()* alone; Python's quote(safe="")
        // does not. Encoded here too, so both renders give one URL.
        return "https://claude.ai/code?repo=aDiner7/coast&q=" + encodeURIComponent(prompt)
          .replace(/[!'()*]/g, function (ch) {
            return "%" + ch.charCodeAt(0).toString(16).toUpperCase(); });
      }
      function dueWhere(d, title, course, code) {
        // The escapes are DOUBLED because this whole block is a Python
        // string: a single backslash-n here puts a real newline inside the
        // JS string literal, which is a syntax error that kills the entire
        // live pass -- names revert to codes and the due card never clears.
        var s = String(d || ""), i = s.indexOf("\\n");
        if (i < 0) return esc(s);
        var text = s.slice(0, i).trim(), url = s.slice(i + 1).trim();
        if (url.indexOf("https://") !== 0) return esc(s.replace("\\n", " "));
        // No leading space when there are no facts: mirrors due_where().
        var out = (text ? esc(text) + " " : "") + '<a class=src href="' + esc(url) +
               '" target=_blank rel="noopener noreferrer">on Canvas</a>';
        if (title) {
          var web = chat[url] || chatLink(title, course, url, code);
          // Mirrors app_link(): same q, the desktop app on this clone.
          var app = "claude://code/new?folder=" + (dueEl.getAttribute("data-folder") || "") +
                    "&q=" + web.split("&q=")[1];
          out += ' · <a class=src href="' + esc(web) + '" data-app="' + esc(app) +
                 '" target=_blank rel="noopener noreferrer">start with Claude</a>';
        }
        return out;
      }

      function countdown(n) {
        if (n < 0) return "overdue";
        if (n === 0) return "today";
        if (n === 1) return "tomorrow";
        return "in " + n + " days";
      }

      // Over EVERY upcoming deadline, as in Python: an owner past the tenth
      // row still owns its draft. Indices agree because soon is a prefix.
      var claimed = claimDrafts(upcoming);
      var rows = soon.map(function (x, idx) {
        var title = String(x.summary || "");
        var left = daysLeft(x.s, now), urgent = left <= 7;
        var i = title.indexOf("\\u2014 ");
        var c = code(x.summary);
        seen[c] = (seen[c] || 0) + 1;
        var tab = tabs[codes.indexOf(c)];
        var tint = tab ? tab.style.color : "";
        // Mirrors deadline_row(): the draft, when one is uploaded for this
        // Canvas URL, marks the title and leads the where column.
        var url = urlOf(x.description);
        var key = claimed[idx], d = key ? drafts[key] : null;
        // Mirrors deadline_row(): an event with no link borrows its draft's.
        var desc = (!url && d && d.canvas) ? String(x.description || "") + "\\n" + d.canvas
                                           : x.description;
        return '<div class="row c-' + esc(c) + (urgent ? " soon " + tier(left) : "") +
               '"><div class=when>' + dayLabel(x.s) + '</div>' +
               (urgent ? '<div class=cd>' + esc(countdown(left)) + '</div>' : '') +
               '<div class=what>' +
               esc(i >= 0 ? title.slice(i + 2) : title) + (d ? DRAFTED : "") +
               needsNote(desc) + '</div>' +
               '<div class=who>' + esc(named(c)) + '</div><div class=where>' +
               joinWhere(draftLinks(d),
                         dueWhere(desc, i >= 0 ? title.slice(i + 2) : title, named(c), c)) +
               '</div></div>';
      });
      // Mirrors draft_row(): the drafts no deadline claimed, after the dated
      // rows. Counted in `seen` here, before the placeholder sweep and the
      // tab counts below, so those include them with no further work.
      var taken = {};
      for (var idx2 in claimed) if (+idx2 < soon.length) taken[claimed[idx2]] = true;
      for (var k in drafts) {
        if (taken[k]) continue;
        var od = drafts[k], oc = String(od.course || "");
        seen[oc] = (seen[oc] || 0) + 1;
        var iso = String(od.due_iso || "");
        var when = iso ? dayLabel(new Date(+iso.slice(0, 4), +iso.slice(5, 7) - 1, +iso.slice(8, 10)))
                       : "no date";
        var ot = String(od.title || "(untitled)");
        rows.push('<div class="row c-' + esc(oc) + '"><div class=when>' + esc(when) + '</div>' +
                  '<div class=what>' + esc(ot) + DRAFTED + '</div>' +
                  '<div class=who>' + esc(named(oc)) + '</div><div class=where>' +
                  joinWhere(draftLinks(od),
                            dueWhere(od.canvas ? "\\n" + od.canvas : "", ot, named(oc), oc)) +
                  '</div></div>');
      }

      // Replace only the rows. The per-course placeholders are the answer to
      // "does this class want anything from me", and rebuilding the list
      // wholesale would throw them away along with the bar.
      [].slice.call(dueList.querySelectorAll(".row")).forEach(function (r) {
        r.parentNode.removeChild(r);
      });
      // classList, NOT a selector built from event text. `.empty.c-` + a
      // summary reading "YU TRAINING SESSION ... (After fast)" is not a valid
      // selector, and querySelector THROWS on one -- which killed the whole
      // live pass here, after the rows had been removed and before the new
      // ones went in. The board then showed a count over an empty list.
      [].slice.call(dueList.querySelectorAll(".empty")).forEach(function (ph) {
        for (var c in seen) {
          if (ph.classList.contains("c-" + c)) {
            ph.parentNode.removeChild(ph);       // it has something now
            return;
          }
        }
      });
      var allEmpty = dueList.querySelector(".allempty");
      if (allEmpty && rows.length) allEmpty.parentNode.removeChild(allEmpty);
      if (rows.length) dueList.insertAdjacentHTML("afterbegin", rows.join(""));
      // The live pass REPLACES the baked rows, so an empty result must put a
      // sentence back. Without this, anything that drops events -- a parse
      // fault, a bad fetch -- renders as an empty box, which the reader reads
      // as "nothing is due". That is the most expensive thing this page can
      // say wrongly, so it has to say it in words or not at all.
      if (!rows.length && !allEmpty) {
        dueList.insertAdjacentHTML("afterbegin",
          '<div class="wk allempty"><div class=note>Nothing due right now.' +
          '</div></div>');
      }

      // Counts are baked from build-time data. The live pass adds rows the
      // build never saw, so leaving them makes All read 0 over a visible row.
      var total = 0;
      tabs.forEach(function (t, i) {
        var n = t.querySelector(".tabn");
        if (!n || !codes[i]) return;            // the All tab, handled below
        var k = seen[codes[i]] || 0;
        total += k;
        n.textContent = k;
        n.className = k ? "tabn" : "tabn zero";
      });
      var allN = tabs[0] && tabs[0].querySelector(".tabn");
      if (allN && !codes[0]) allN.textContent = total;
    }
  }

  // Baked at build time, so the card is correct with no network at all --
  // opened from disk, connector missing, laptop offline. It is REPLACED the
  // moment the calendar answers, so live data still wins; what changes is
  // that being unable to reach the calendar no longer freezes the clock.
  var TIMED = (window.CLASS_EVENTS || []).map(function (x) {
    return {s: new Date(x.s), e: new Date(x.e), summary: x.summary,
            location: x.location};
  }).sort(function (a, b) { return a.s - b.s; });
  renderNext(TIMED, new Date());
  // A minute is fine grain for a card that only changes on class boundaries,
  // and costs nothing: it re-reads an array already in memory.
  setInterval(function () { renderNext(TIMED, new Date()); }, 60000);

  // typeof, not a bare reference. `claude` is undefined in a plain browser,
  // and reading it there threw a ReferenceError that killed the rest of this
  // script -- harmless while the script did nothing offline, fatal now that
  // the offline page depends on the boot above.
  if (typeof claude === "undefined" || !claude || !claude.use) return;

  // The Shabbat button and the study-window control. Hidden until the
  // viewer's document store answers; then they show the saved decisions,
  // and a press saves the new pair. Every plan is baked
  // (window.STUDY_PLANS[window][shabbat]), so a tick swaps the study chips,
  // the count, the stance and the "when" in place, and re-points
  // window.STUDY_CHIPS so the calendar's next answer re-attaches the plan
  // now chosen, not the old.
  var sb = document.getElementById("sbbtn");
  var sw = document.getElementById("swctl");
  var PLANS = window.STUDY_PLANS;
  function isWindow(name) {
    return typeof name === "string" && !!PLANS &&
      Object.prototype.hasOwnProperty.call(PLANS, name);
  }
  function planOf(win, setting) {
    var side = isWindow(win) ? PLANS[win] : null;
    return side ? side[setting] : null;
  }
  if (sb && planOf(window.STUDY_WINDOW, "on") && planOf(window.STUDY_WINDOW, "off")) {
    claude.use("db").then(function (db) {
      if (!db) return;                     // no store: the controls stay hidden
      var ref = db.doc("prefs/study");
      var saved = false;                   // whether prefs/study exists yet
      function apply(win, setting) {
        var plan = planOf(win, setting);
        if (!plan) return;
        window.STUDY_WINDOW = win;
        window.STUDY_SETTING = setting;
        window.STUDY_CHIPS = plan.chips;
        sb.setAttribute("aria-pressed", setting === "on" ? "true" : "false");
        if (sw) {
          Array.prototype.forEach.call(sw.querySelectorAll(".swbtn"), function (b) {
            b.setAttribute("aria-pressed",
                           b.getAttribute("data-window") === win ? "true" : "false");
          });
        }
        var num = document.querySelector(".sbnum");
        if (num) num.textContent = String(plan.count);
        var word = document.querySelector(".sbword");
        if (word) word.textContent = plan.count === 1 ? "slot" : "slots";
        var why = document.querySelector(".sbwhy");
        if (why) why.textContent = plan.stance;
        paintWeek(window.WEEK_BASE, new Date());
      }
      function stateOf(snap) {
        var body = snap && snap.exists ? snap.data() : null;
        var win = window.STUDY_WINDOW, setting = window.STUDY_SETTING;
        if (body && typeof body.study_on_shabbat === "boolean") {
          setting = body.study_on_shabbat ? "on" : "off";
        }
        if (body && isWindow(body.study_window)) {
          win = body.study_window;
        }
        return [win, setting];               // nothing saved: the baked plan
      }
      // Only the key that changed. A whole-document set carried the OTHER
      // preference as this page last saw it, so a window press could undo a
      // Shabbat decision made on another device a moment earlier. update()
      // needs a document to exist, so the first write is a set.
      function save(patch) {
        patch.decided_at = new Date().toISOString();
        // A second press before the first snapshot must merge, not replace:
        // the flag turns on the write itself, not only on the store's answer.
        (saved ? ref.update(patch) : ref.set(patch))
          .then(function () { saved = true; })
          .catch(function () { /* the snapshot below shows the truth */ });
      }
      sb.addEventListener("click", function () {
        var next = sb.getAttribute("aria-pressed") !== "true";
        apply(window.STUDY_WINDOW, next ? "on" : "off");
        save({ study_on_shabbat: next });
      });
      if (sw) {
        sw.addEventListener("click", function (ev) {
          var b = ev.target && ev.target.closest ? ev.target.closest(".swbtn") : null;
          if (!b) return;
          apply(b.getAttribute("data-window"), window.STUDY_SETTING);
          save({ study_window: b.getAttribute("data-window") });
        });
      }
      ref.onSnapshot(function (snap) {
        saved = !!(snap && snap.exists);
        var st = stateOf(snap);
        apply(st[0], st[1]);
        sb.hidden = false;
        if (sw) sw.hidden = false;
        var sbrow = document.getElementById("sbrow"), swrow = document.getElementById("swrow");
        if (sbrow) sbrow.hidden = false;
        if (swrow) swrow.hidden = false;
      }, function () { /* store lost: the last applied plan stands */ });
    }).catch(function () { /* keep the baked page */ });
  }

  claude.use("mcp").then(function (mcp) {
    if (!mcp) return;                       // no viewer: the baked page stands
    note("connecting\\u2026");
    // The window reaches BACK as well as forward.
    //
    // RETRACTED: this used to start at today's midnight, on the reasoning
    // that "nothing on the page shows the past". The previous-class panel
    // does -- it asks what the last session of this subject was. For a
    // course that met on Monday the answer was outside the window, `done`
    // came back empty, and the live pass concluded "first session of this
    // course" and wiped the takeaway the build had correctly baked. On
    // screen that is a summary that appears and then vanishes about a
    // second later, which is exactly what Ari saw.
    //
    // Two weeks back covers a weekly course plus a cancelled week. Every
    // other consumer already filters forward from today -- Today on
    // sameDay, next class on `> now`, the week grid day by day, Due on
    // `>= midnight` -- so the extra events reach the panel and nothing else.
    var PAST_DAYS = 14;
    var midnight = new Date(); midnight.setHours(0, 0, 0, 0);
    var from = new Date(midnight); from.setDate(from.getDate() - PAST_DAYS);
    var to = new Date(midnight); to.setDate(to.getDate() + 45);

    mcp.watchTool(CAL, "list_events", {
      startTime: from.toISOString(),
      endTime: to.toISOString(),
      orderBy: "startTime",
      // The connector's hard cap; 350 was rejected as a tool_error and the
      // page silently sat on its saved copy. Results come back in start
      // order, so a truncated page would lose the FUTURE tail -- the week
      // grid and Due. 59 days of this calendar is ~150 events, so one
      // page holds it; nextPageToken is not followed.
      pageSize: 250
    }, function (ev) {
      if (ev.type === "data") {
        var p = ev.result && ev.result.payload;
        if (!p || !p.events) { note("calendar returned no events", "brass"); return; }
        render(p.events);
        var at = ev.result.cache && ev.result.cache.storedAt;
        note("live \\u00b7 " + (at ? "as of " + hhmm(new Date(at)) : "just now"), "clear");
        return;
      }
      // Each code has a different correct response; never one generic banner.
      var c = ev.error && ev.error.code;
      if (c === "needs_reauth") {
        note("reconnect Google Calendar to go live", "brass");
      } else if (c === "server_not_connected") {
        note("add the Google Calendar connector to go live", "brass");
      } else if (c === "blocked_by_policy" || c === "approval_required") {
        note("calendar access not permitted here", "brass");
      } else if (c === "not_granted") {
        note("calendar access declined \\u2014 showing the saved copy", "brass");
      } else if (c === "server_unavailable" || c === "rate_limited") {
        note("calendar unreachable \\u2014 showing the saved copy", "brass");
      } else {
        var m = ev.error && ev.error.message;
        note("saved copy (" + (c || "no live updates") + (m ? ": " + m : "") + ")", "brass");
      }
      // Transient failures keep whatever is already rendered: the baked copy is
      // never worse than blank, so nothing is retracted here.
    }, { refetchInterval: 300000 });
  }).catch(function () { /* keep the baked page */ });
}());

</script>
"""


def esc(text) -> str:
    return html.escape(str(text))


def js_json(value) -> str:
    """json.dumps for an inline <script>. The HTML parser ends the block at
    the first `</script>` whatever the JS string context, and json.dumps
    leaves `</` alone, so a course name or room carrying it would run as
    markup (security review 2026-09-11). U+2028/9 are line terminators in
    JS before ES2019 and fatal inside a string literal."""
    return (json.dumps(value).replace("</", "<\\/")
            .replace("\u2028", "\\u2028").replace("\u2029", "\\u2029"))


# Course code -> the name a student uses. Filled in main() from the extracts;
# a missing entry falls back to the code, which is why this can start empty.
NAMES: dict[str, str] = {}


# One colour per class, from the eight Apple tokens. Assigned by SORTED
# POSITION rather than by hashing the code: a hash is stable but arbitrary, and
# two courses can collide onto one colour while a third goes unused.
COURSE_TINT: dict[str, str] = {}


def tint_of(code: str) -> str:
    """The colour variable for this class, or the neutral accent."""
    return COURSE_TINT.get(code.partition(" (")[0], "var(--accent)")


def assign_tints(codes: list[str]) -> None:
    for i, code in enumerate(sorted(set(codes))):
        COURSE_TINT[code] = f"var(--c{(i % 8) + 1})"


def named(code: str) -> str:
    """The class as Ari refers to it. `JTH-1022` -> `Prayer Seminar`.

    A trailing qualifier is kept and re-attached: JTH-1101 runs TWO blocks a
    day, and "Survey of Jewish Thought I" appearing twice in one day with no
    way to tell them apart is worse than the code was.
    """
    base, _, qualifier = code.partition(" (")
    name = display_name(NAMES.get(base), base)
    return f"{name} ({qualifier}" if qualifier else name


def _classes_of(events, code: str):
    """Class sessions of one course, deadlines excluded."""
    return [e for e in events
            if not e.all_day and code_of(e).partition(" (")[0] == code]


def code_of(event) -> str:
    return event.summary.split(" — ")[0]




def due_time(description: str | None) -> str:
    """`23:59` from a deadline's description, or "".

    deadlines.py writes the description as "due HH:MM; N points", so the hour
    is already there. It is not on the event itself because a Canvas deadline
    is an ALL-DAY event -- which is what lands it on the right day in every
    calendar app regardless of timezone -- so reading it back out of the text
    is the only way the time reaches a chip that has no start time to show.
    """
    found = re.match(r"\s*due\s+(\d{1,2}:\d{2})", str(description or ""))
    return found.group(1) if found else ""


def due_chip(item, today=None) -> str:
    """One deadline as a chip for the week grid. Mirrored by dueChip() in the
    live script, which rebuilds this grid from the calendar.

    Given `today`, the chip carries the same tier as its row in Due next
    (due_tier: now / near / week), so the two views of one deadline are the
    same colour."""
    at = due_time(item.description)
    tier = due_tier(item.start.date(), today) if today else None
    return (f"<span class='chip due{f' due-{tier}' if tier else ''} "
            f"c-{esc(code_of(item))}' "
            f"title='{esc(split_source(item.description)[0])}'>"
            f"<b class=t>due{f' {at}' if at else ''}</b>"
            f"<span class=n style='color:{tint_of(code_of(item))}'>"
            f"{esc(named(code_of(item)))}</span>"
            f"<span class=r>{esc(item.summary.split(' — ', 1)[-1])}</span></span>")


def week_rows(days: list[tuple[date, str]], today: date) -> list[str]:
    """The week grid's rows from seven days of chip HTML. Mirrored by
    paintWeek() in the live script.

    A run of free days is ONE row -- "Sat 5 – Mon 7 · nothing scheduled" --
    so the busy days get the space. A lone free day keeps its own label, and
    a run holding today is marked today like any other row."""
    rows: list[str] = []
    i = 0
    while i < len(days):
        j = i
        if not days[i][1]:
            while j + 1 < len(days) and not days[j + 1][1]:
                j += 1
        (day, chips), last = days[i], days[j][0]
        run = [d.isoformat() for d, _ in days[i:j + 1]]
        is_today = any(d == today for d, _ in days[i:j + 1])
        # No leading zero: the live re-render never padded it, so the label
        # silently changed shape the moment calendar data arrived.
        label = "Today" if day == today else f"{day:%a} {day.day} {day:%b}"
        if j > i:
            label += f" – {last:%a} {last.day}"
        elif label == "Today":
            label += f" · {day:%a} {day.day} {day:%b}"
        days_attr = " data-days='" + ",".join(run) + "'" if j > i else ""
        rows.append(
            f"<div class='dayrow{' today' if is_today else ''}{'' if chips else ' free'}' "
            f"data-day={day.isoformat()}{days_attr}>"
            f"<div class=dname>{label}</div><div class=dlist>"
            f"{chips or '<span class=free>nothing scheduled</span>'}</div></div>")
        i = j + 1
    return rows


def due_row(item, today) -> str:
    """One deadline as a row of the Today card: the red block, the hour it
    is due, and the link to the assignment on Canvas. Same child order as a
    class row (when, where, what) so the card keeps one shape. Mirrored by
    dueRow() in the live script."""
    at = due_time(item.description)
    url = split_source(item.description)[1]
    link = (f"<a class=src href='{esc(url)}' target=_blank "
            f"rel='noopener noreferrer'>submit on Canvas</a>" if url else "")
    return (f"<div class='crow drow due-{due_tier(item.start.date(), today)}'>"
            f"<div class=when>due{f' {at}' if at else ' today'}</div>"
            f"<div class=where>{link}</div>"
            f"<div class=what><span style='color:{tint_of(code_of(item))}'>"
            f"{esc(named(code_of(item)))}</span> · "
            f"{esc(item.summary.split(' — ', 1)[-1])}</div></div>")


def today_card(events: list, today) -> str:
    """The rows of the Today card. Deadlines lead, as on the week grid: what
    is owed today decides what the classes around it are worth."""
    rows = [due_row(item, today) for item in day_deadlines(events, today)]
    todays = day_schedule(events, today)
    for event in todays:
        rows.append(
            f"<div class=crow><div class=when>{event.start:%H:%M}–"
            f"{event.end:%H:%M}</div>"
            f"<div class=where>{esc(event.location or 'room not set')}</div>"
            f"<div class=what style='color:{tint_of(code_of(event))}'>"
            f"{esc(named(code_of(event)))}</div></div>")
    if not todays:
        rows.append("<div class=note>No classes today.</div>")
    return "".join(rows)


REPO = "aDiner7/coast"


def chat_link(title: str, course: str, canvas_url: str, code: str = "",
              text: str = "") -> str:
    """A Claude Code session on the studybuddy repo, opened with the assignment
    already in the prompt box.

    claude.ai/code?repo=<owner/name>&q=<prompt> preselects the repository
    and prefills the prompt (checked live 2026-09-04 in Ari's account; a
    claude.ai/new chat prefills too but has no repo, and a /project/<id>
    URL prefills nothing). Nothing is sent: Ari presses enter.

    The prompt names the staged brief by its glob, because the session is
    what fills the Draft section of that file. Under `data/`, so a cloud
    clone will not have it -- and it has no Canvas token either. So `text`,
    the assignment as posted, rides along: the first link opened without
    it came back asking Ari to paste the prompt.
    """
    from urllib.parse import quote
    stem = f"{code}-*-{canvas_url.rsplit('/', 1)[-1]}" if code else "*"
    prompt = (f'Draft "{title}" for {course}. The assignment is on Canvas at '
              f"{canvas_url}. The staged brief is data/drafts/{stem}.md; write "
              "the draft under its ## Draft heading. If the brief is missing, "
              "draft from the assignment text below into that path. If it "
              "needs a decision from me first, ask before writing.")
    if text:
        prompt += f"\n\nThe assignment as posted on Canvas: {text}"
    return f"https://claude.ai/code?repo={REPO}&q=" + quote(prompt, safe="")


APP_PREFIX = "claude://code/new?folder="


def app_link(web: str, folder: str = str(ROOT)) -> str:
    """The same session, opened in the Claude desktop app on THIS clone.

    The app registers the claude:// scheme, and its handler for code/new
    takes `folder` (the checkout to open) and `q` (the prompt, capped at
    14336 characters) -- read off the installed app's own code, 2026-09-04.
    Ari clicked the web link on his Mac and got the browser; the app has the
    local repo, with the staged briefs and the Canvas token the cloud clone
    lacks. The web link stays as the href for the phone; a click on a Mac
    is redirected to this one.
    """
    from urllib.parse import quote
    return f"{APP_PREFIX}{quote(folder, safe='')}&q=" + web.split("&q=", 1)[1]


def due_where(description: str | None, title: str = "", course: str = "",
              code: str = "", chat: str = "") -> str:
    """The deadline facts, then a link to the assignment on Canvas, then --
    when the row knows its title -- a link that opens a chat about it.

    Canvas is LINKED rather than copied: the requirements are the professor's
    to edit, and a copy taken today is wrong the moment they change it. An
    event carrying no URL -- one written before links existed -- renders
    exactly as it did before.
    """
    text, url = split_source(description)
    if not url:
        return esc(text)
    links = [f"<a class=src href='{esc(url)}' target=_blank "
             "rel='noopener noreferrer'>on Canvas</a>"]
    # `chat` is the link built while Canvas was in hand, carrying the
    # assignment text; without it the link is built from the row alone.
    if title or chat:
        web = chat or chat_link(title, course, url, code)
        links.append(f"<a class=src href='{esc(web)}' data-app='{esc(app_link(web))}' "
                     "target=_blank rel='noopener noreferrer'>start with Claude</a>")
    # A middle dot between the two links: side by side with one space they
    # read as a single phrase, "on Canvas start with Claude".
    return " ".join(part for part in (esc(text), " · ".join(links)) if part)


class ClassTabs:
    """The class list every tab bar on the page shares.

    Current courses come first. A course with notes, a combined lecture
    doc, or an uploaded draft joins them: each of those is still that
    class, and a clone with no syllabus extract would otherwise drop the
    doc button and the draft's tab.
    """

    @staticmethod
    def listing(current: list[str], *more: list[str]) -> list[str]:
        out = list(current)
        seen = set(out)
        for group in more:
            for code in group:
                if code and code not in seen:
                    out.append(code)
                    seen.add(code)
        return out


class DataPaths:
    """Point one build at a test's own notes and extracts.

    The defaults stay the student's data/. `STUDYBUDDY_NOTES_DIR` and
    `STUDYBUDDY_EXTRACT_DIR` exist so a page can be built without that
    gitignored semester.
    """

    @staticmethod
    def apply() -> None:
        global EXTRACT_DIR, NOTES_DIR
        import studybuddy.extract.syllabus as syllabus
        raw = os.environ.get("STUDYBUDDY_EXTRACT_DIR", "").strip()
        if raw:
            syllabus.EXTRACT_DIR = Path(raw)
            EXTRACT_DIR = syllabus.EXTRACT_DIR
        notes = os.environ.get("STUDYBUDDY_NOTES_DIR", "").strip()
        if notes:
            NOTES_DIR = Path(notes)


def tab_filter(sid: str, courses: list[str], counts: dict, items: list[str],
               sort: bool = False, empty_note: str = "", deep: bool = False,
               list_class: str = "") -> str:
    """A CSS-only class filter: an All tab, then one per course.

    ONE list, filtered by hiding non-matching rows -- not one copy of the
    content per tab. Duplicating every item into an All panel and again into
    its course panel doubles the page and makes the two copies driftable.

    `items` are pre-rendered rows, each carrying a `c-<COURSE>` class.
    Rules are generated to match the course count: a hardcoded depth breaks
    silently the day another course appears.

    `deep` filters `.chip` elements anywhere inside the list rather than the
    list's direct children: the week grid is rows of DAYS, and it is the
    chips inside a day that belong to a course.
    """
    # An empty section still gets its bar when each class carries a
    # placeholder -- the tabs are the answer to "does this class want
    # anything from me", and "no" is an answer worth showing.
    if not items and not (courses and empty_note):
        return ""
    # The sort checkbox must be a SIBLING of .list, before it, or the
    # `:checked ~ .list` rule cannot reach it.
    tabs = ["<input type=checkbox class=sortin id=%s-sort>" % sid] if sort else []
    tabs += ["<input type=radio name=%s class=tabin id=%s-0 checked>" % (sid, sid)]
    tabs += [f"<input type=radio name={sid} class=tabin id={sid}-{i + 1}>"
             for i in range(len(courses))]

    # Selected-tab highlight, and the hide rule for each course tab.
    mark = ",".join(f"#{sid}-{i}:checked~.tabbar .tab:nth-of-type({i + 1})"
                    for i in range(len(courses) + 1))
    target = " .chip" if deep else ">"
    hide = "".join(
        f"#{sid}-{i + 1}:checked~.list{target}:not(.c-{esc(course)}){{display:none}}"
        for i, course in enumerate(courses))
    focus = ",".join(f"#{sid}-{i}:focus-visible~.tabbar .tab:nth-of-type({i + 1})"
                     for i in range(len(courses) + 1))
    style = (f"<style>{mark}{{color:var(--ink);font-weight:600;"
             f"background:var(--sunk);border-color:var(--line)}}"
             f"{focus}{{outline:2px solid var(--accent);outline-offset:2px}}{hide}"
             f"#{sid}-0:checked~.list>.empty,"
             f"#{sid}-0:checked~.list>.coursedoc{{display:none}}</style>")

    # A course with nothing gets a placeholder row carrying its own class, so
    # selecting that tab shows a sentence rather than an empty box. Hidden on
    # All, where it would be noise, and excluded from the All count.
    #
    # Counted from `counts`, NOT from len(items). The list also carries rows
    # that are not items at all -- the per-course "all lectures" button is one
    # -- so All read 3 against per-class tabs totalling 2. Summing the same
    # numbers the tabs display makes the two agree by construction rather
    # than by nobody having added a non-item row yet.
    total = sum(counts.get(course, 0) for course in courses)
    if empty_note:
        # An All tab with nothing in it needs its own sentence: the per-course
        # placeholders are hidden here, so without this the box reads blank.
        if not items:
            items = items + [f"<div class='wk allempty'>"
                             f"<div class=note>{empty_note}</div></div>"]
        for course in courses:
            if not counts.get(course):
                items = items + [f"<div class='wk empty c-{esc(course)}'>"
                                 f"<div class=note>{empty_note}</div></div>"]

    bar = [f"<label class=tab for={sid}-0>All<span class=tabn>{total}"
           "</span></label>"]
    for i, course in enumerate(courses):
        n = counts.get(course, 0)
        zero = " zero" if not n else ""
        # The NAME, with the code as the hover title: "Prayer Seminar" is
        # what Ari calls the class; the code is registrar bookkeeping.
        bar.append(f"<label class='tab c-{esc(course)}' for={sid}-{i + 1} "
                   f"style='color:{tint_of(course)}' "
                   f"title='{esc(course)}'>{esc(named(course))}"
                   f"<span class='tabn{zero}'>{n}</span></label>")
    if sort:
        bar.append(f"<label class=sortbtn for={sid}-sort></label>")
    return ("".join(tabs) + style
            + "<div class=tabbar>" + "".join(bar) + "</div>"
            + f"<div class='list{(' ' + list_class) if list_class else ''}'>"
            + "".join(items) + "</div>")


def posted_label(note) -> str:
    """`posted 10 Feb` -- the day the slides went up on Canvas.

    Was `wk 02-09`, the Monday of that week, which is the bucket the material
    digest groups by and not a date anything actually happened. When Canvas
    cannot supply the date -- a concluded course drops out of the API -- the
    week is still shown, labelled as a week so it is not mistaken for a day.
    """
    if note.posted:
        try:
            return f"posted {date.fromisoformat(note.posted):%-d %b}"
        except ValueError:
            pass
    try:
        return f"week of {date.fromisoformat(note.week):%-d %b}"
    except ValueError:
        return f"week of {note.week}"


def study_panel(plan_sessions: list, today) -> str:
    """The slot count, and why those slots.

    REBUILT 2026-09-02, twice. The first "I study on Shabbat" checkbox
    promised a choice it could not keep -- it never reached the planner, and
    on the artifact origin every client-side store throws, so it could not
    even remember being ticked. It was replaced by `scripts/study_plan.py
    --shabbat on|off` and the phone file, which the panel still names.

    The button is the third way. The viewer now serves a per-artifact
    document store (claude.use("db")), so #sbbtn keeps the decision in ONE
    document, prefs/study, and the page swaps between the two baked plans
    (window.STUDY_PLANS) on a tick. It ships hidden and is shown only once
    the store answers: opened from disk, or in a viewer without the store,
    nothing on the page promises a memory it does not have. The calendar
    follows at the next rebuild, when the document is read back into
    data/study-preferences.json.

    MOVED 2026-09-07: the button, the study-window control and the footer
    that named the CLI and the phone file live on the Settings card now
    (settings_panel()). Ari asked for the text above and below the controls
    gone; what stays here is the count and the stance the button rewrites.
    """
    from studybuddy.study import INTERVALS, STUDY_WINDOWS, window_name

    prefs = study_preferences()
    stance = ("Friday night and Saturday can hold study time."
              if prefs["study_on_shabbat"] else
              "The window from candle lighting to nightfall is left alone, and "
              "those hours are spread across the rest of the week.")

    # Zero needs its own reason. "0 slots suggested" with the placement rule
    # underneath reads as a broken planner rather than as an empty input.
    if not plan_sessions:
        return (
            "<section data-page=status><h2>Study plan</h2><div class=card>"
            "<div class=sbn><span class=sbnum>0</span> <span class=sbword>"
            "slots</span> suggested</div>"
            f"<div class=sbwhy>{stance}</div>"
            "<div class=sbzero>Nothing to plan for yet: no exam or assignment "
            "has a date. Blocks are worked backwards from a dated assessment, "
            "so they appear as soon as one syllabus lists an exam or Canvas "
            "posts a deadline.</div></div></section>")

    count = len(plan_sessions)
    word = "slot" if count == 1 else "slots"
    return (
        "<section data-page=status><h2>Study plan</h2><div class=card>"
        f"<div class=sbn><span class=sbnum>{count}</span> "
        f"<span class=sbword>{word}</span> suggested</div>"
        f"<div class=sbwhy>{stance}</div></div></section>")


TYPE_STEPS = "[.824,.882,.941,1,1.118,1.235,1.353]"
"""Apple's Dynamic Type, xSmall to xxxLarge, as multipliers of Large: the
Body style is 14, 15, 16, 17, 19, 21 and 23 points. Index 3 is the default."""


def settings_panel() -> str:
    """Every adjustment in one place, shaped like an iOS Settings group.

    Ari, 2026-09-07. Appearance (System / Light / Dark, moved here from the
    header), text size (a seven-step slider after Apple's Text Size screen),
    then the two study preferences that used to sit inside the Study plan
    card between a rule paragraph and a footer naming the CLI.

    Appearance and text size are per-device and keep their choice in
    localStorage, every access inside a try, restored by the boot script
    before the stylesheet. The Shabbat and study-time rows keep their rule:
    hidden until the viewer's document store answers, wired by the #sbbtn
    script, which touches no client storage.
    """
    from studybuddy.study import STUDY_WINDOWS, window_name

    prefs = study_preferences()
    on = prefs["study_on_shabbat"]
    button = (f"<button type=button id=sbbtn hidden aria-pressed="
              f"{'true' if on else 'false'}>"
              f"<span class=sbmark></span> I study on Shabbat</button>")
    current = window_name(prefs)
    segments = "".join(
        f"<button type=button class=swbtn data-window={name} aria-pressed="
        f"{'true' if name == current else 'false'}>{name.capitalize()}</button>"
        for name in STUDY_WINDOWS)
    control = ('<div class=swctl id=swctl hidden role=group aria-label="When I study">'
               f'<span class=swseg>{segments}</span></div>')
    theme = ("<div class=theme role=group aria-label=Theme>"
             "<button type=button class=tbtn data-set=system aria-pressed=true>System</button>"
             "<button type=button class=tbtn data-set=light aria-pressed=false>Light</button>"
             "<button type=button class=tbtn data-set=dark aria-pressed=false>Dark</button>"
             "</div>")
    ticks = "".join(f"<option value={i}></option>" for i in range(7))
    size = ('<div class=tsz><span class=tsz-a aria-hidden=true>A</span>'
            '<input id=tsize type=range min=0 max=6 step=1 value=3 list=tsteps '
            'aria-label="Text size">'
            f'<span class=tsz-A aria-hidden=true>A</span><datalist id=tsteps>{ticks}</datalist></div>')
    # Pressed state and the saved choices are set by the script under the
    # card; until it runs, System is pressed and the slider sits at Large.
    wiring = (
        "<script>(function(){var g=document.querySelector('.theme');if(!g)return;"
        "function show(t){Array.prototype.forEach.call(g.querySelectorAll('.tbtn'),"
        "function(b){b.setAttribute('aria-pressed',b.dataset.set===t?'true':'false')})}"
        "show(document.documentElement.dataset.theme||'system');"
        # The artifact viewer writes the same attribute from its own menu; the
        # pressed segment follows whoever wrote last, so it never says Light
        # over a dark page.
        "new MutationObserver(function(){show(document.documentElement.dataset.theme||'system')})"
        ".observe(document.documentElement,{attributes:true,attributeFilter:['data-theme']});"
        "g.addEventListener('click',function(e){var b=e.target.closest('.tbtn');"
        "if(!b)return;var t=b.dataset.set;"
        "if(t==='system')delete document.documentElement.dataset.theme;"
        "else document.documentElement.dataset.theme=t;"
        "try{if(t==='system')localStorage.removeItem('theme');"
        "else localStorage.setItem('theme',t)}catch(e){}show(t)})})();"
        # Text size: the slider index is the saved value; Large (3) is the
        # default and clears the key, so a fresh device is not "set".
        "(function(){var r=document.getElementById('tsize');if(!r)return;"
        f"var S={TYPE_STEPS};"
        "var N=['Extra small','Small','Medium','Large','Extra large','Extra extra large','Extra extra extra large'];"
        "try{var s=localStorage.getItem('type-size');if(/^[0-6]$/.test(s))r.value=s}catch(e){}"
        "r.setAttribute('aria-valuetext',N[+r.value]);"
        "r.addEventListener('input',function(){var i=+r.value;"
        "r.setAttribute('aria-valuetext',N[i]);"
        "document.documentElement.style.setProperty('--type',S[i]);"
        "try{if(i===3)localStorage.removeItem('type-size');"
        "else localStorage.setItem('type-size',String(i))}catch(e){}})})()</script>")
    return ("<section data-page=status id=settings><h2>Settings</h2><div class=card>"
            f"<div class=setrow><span class=setlbl>Appearance</span>{theme}</div>"
            f"<div class=setrow><span class=setlbl>Text size</span>{size}</div>"
            f"<div class=setrow id=sbrow hidden><span class=setlbl>Shabbat</span>{button}</div>"
            f"<div class=setrow id=swrow hidden><span class=setlbl>Study time</span>{control}</div>"
            f"</div></section>{wiring}")


def study_plans(today, busy, study_on_shabbat: bool | None = None,
                window: str | None = None) -> list:
    """The suggested study blocks, planned one way about Shabbat and one
    window of the day.

    Both default to what the preferences file says, which is the plan
    scripts/study_plan.py writes to Google Calendar. The build calls this
    once per window and Shabbat side -- six plans -- so the controls on the
    page can show any other plan without a replan; see study_panel().
    """
    from studybuddy.study import (assessments_from_extracts, deconflict,
                                    plan, window_hours)

    prefs = study_preferences()
    if study_on_shabbat is None:
        study_on_shabbat = prefs["study_on_shabbat"]
    if window is not None:
        prefs = {**prefs, "study_window": window}
    start_hour, latest = window_hours(prefs)
    blocked = no_class_days()
    items = sorted((a for a in assessments_from_extracts(EXTRACT_DIR, load_extract)
                    if a.on > today), key=lambda a: a.on)
    sessions = []
    for item in items:
        sessions += plan(item, today, blocked, busy=busy,
                         start_hour=start_hour, latest=latest,
                         per_point=prefs["hours_per_weight_point"],
                         study_on_shabbat=study_on_shabbat)
    # Each assessment is planned alone, so two exams in one week both want
    # the same evening. Lay them end to end before anything is shown -- at
    # the window's hours, not the defaults, or a morning plan is dragged to
    # 20:00 here.
    return deconflict(sessions, latest, busy=busy, study_on_shabbat=study_on_shabbat)


def window_phrase(prefs: dict) -> str:
    """"in the morning, from 07:00 (last start 12:00)" -- the rule text and
    the baked plans share it so the page says the same thing either way."""
    from studybuddy.study import window_hours, window_name

    start, latest = window_hours(prefs)
    return (f"in the {window_name(prefs)}, from {start:02d}:00 "
            f"(last start {latest:02d}:00)")


def study_preferences() -> dict:
    """Shared with scripts/study_plan.py -- same file, same defaults."""
    defaults = {"study_on_shabbat": False, "study_window": "evening",
                "evening_start_hour": 20, "latest_start_hour": 23,
                "hours_per_weight_point": 0.15}
    try:
        loaded = json.loads((ROOT / "data" / "study-preferences.json").read_text())
    except (OSError, ValueError):
        return defaults
    return {k: loaded.get(k, v) for k, v in defaults.items()}


def no_class_days() -> set:
    try:
        data = json.loads((ROOT / "data" / "yu-no-class-days.json").read_text())
    except (OSError, ValueError):
        return set()
    return set(data.get("all_schools", {})) | set(data.get("uts_only", {}))


def mail_panel() -> str:
    """School mail, summarised rather than dumped.

    22 messages arrived in a fortnight and 2 were about a class. Listing all
    22 would bury the 2, so the classified ones are shown in full and the
    rest are counted behind a disclosure. classify() already draws that line
    and returning None is its common case -- this panel just respects it.

    Renders nothing at all when the cache is empty: an empty mail box on the
    board would imply the watch had run and found nothing, which is a
    different claim from never having run.
    """
    digest = read_digest()
    items = dedupe(digest.get("items") or [])
    if not items:
        return ""

    def when(raw: str) -> str:
        try:
            return f"{parsedate_to_datetime(raw):%d %b}"
        except (TypeError, ValueError):
            return ""

    # Most important first, newest first within a kind -- the panel used to
    # render whatever order Gmail's list returned, which on the real cache
    # was 2 Sep, 31 Aug, 31 Aug, 2 Sep. by_importance() applies both.
    news = by_importance([i for i in items if i.get("category")])
    rest = by_importance([i for i in items if not i.get("category")])

    def open_link(item) -> str:
        """A button to the message itself, or nothing.

        Nothing, not a disabled control: an item cached before message_id was
        written out has no id, and a dead button is worse than no button.
        """
        href = gmail_link(item.get("message_id"))
        return (f"<a class=mopen href='{esc(href)}' target=_blank rel=noopener "
                f"title='Open in the school mailbox'>Open&nbsp;&rarr;</a>"
                if href else "")

    rows = []
    for item in news:
        rows.append(
            f"<div class=mrow><span class=mcat>{esc(item.get('category'))}</span>"
            f"<div class=mtext><div class=msub>"
            f"{esc(clean_subject(item.get('subject', '')))}</div>"
            f"<div class=mfrom>{esc(sender_name(item.get('sender', '')))}"
            f" · {esc(when(item.get('received', '')))}</div></div>"
            f"{open_link(item)}</div>")
    body = "".join(rows) or (
        "<div class=note>Nothing about a class in the last fortnight. "
        "Exam dates, room changes, deadline moves and assignment notices are "
        "what this watches for.</div>")

    others = ""
    if rest:
        lines = "".join(
            f"<div class=mrow><div class=mtext><div class=msub>"
            f"{esc(clean_subject(i.get('subject', '')))}</div>"
            f"<div class=mfrom>{esc(sender_name(i.get('sender', '')))}"
            f" · {esc(when(i.get('received', '')))}</div></div>"
            f"{open_link(i)}</div>"
            for i in rest)
        others = (f"<details class=mrest><summary>{len(rest)} other message"
                  f"{'' if len(rest) == 1 else 's'} — newsletters, careers, "
                  f"admin</summary>{lines}</details>")

    stamp = digest.get("fetched")
    foot = (f"<div class=mstamp>inbox read {esc(stamp)}</div>" if stamp else "")
    return (f"<section data-page=now><h2>School mail "
            # Not "in 14 days" any more: course mail keeps the full fetch
            # window but everything else is dropped after a few days, so a
            # single figure would describe neither.
            f"<span class=hcount>({len(news)} about a class · "
            f"{len(rest)} other)</span></h2>"
            f"<div class=card id=mail>{body}{others}{foot}</div></section>")


def absence_allowance(extract, code: str, notes) -> tuple[int | None, str]:
    """The allowance for a course, and where it came from.

    Three sources, in order of how much they can be trusted:
      the extract's own max_absences, parsed when the syllabus was read;
      the attendance policy prose in that extract;
      the course's NOTES -- because POL-1101's syllabus arrived as a weekly
      note rather than a syllabus file, and the rule is in there.

    The source is returned with the number because a figure read out of note
    prose deserves to be labelled as such on the page.
    """
    if extract is not None and getattr(extract, "max_absences", None):
        return extract.max_absences, "syllabus"
    found = allowance_in(getattr(extract, "attendance_policy", None))
    if found is not None:
        return found, "syllabus"
    for note in notes:
        if note.course != code:
            continue
        found = allowance_in(note.body)
        if found is not None:
            return found, "notes"
    return None, ""


def gpa_inputs() -> dict:
    """data/gpa.json, with every field present even when the file is not.

    Points fall back to the Yeshiva catalog. The file is one student's
    record and is not in the repo; an empty or missing table is not a
    reason for the card to forget what an A is worth.
    """
    defaults = {"scale": [], "points": GradePoints.yeshiva(), "course_scales": {},
                "prior_gpa": None, "prior_credits": 0, "target_gpa": None}
    try:
        loaded = json.loads(GPA_FILE.read_text())
    except (OSError, ValueError):
        loaded = {}
    out = {**defaults, **{k: v for k, v in loaded.items() if k in defaults}}
    if not out["points"]:
        out["points"] = GradePoints.yeshiva()
    out["scale"] = [(str(l), float(f)) for l, f in out["scale"]]
    out["course_scales"] = {code: [(str(l), float(f)) for l, f in bands]
                            for code, bands in out["course_scales"].items()}
    return out


def canvas_scale(client, course_id) -> list[tuple[str, float]]:
    """The course's own grading standard from Canvas, or [] when it has none.

    Canvas stores a scheme as name/value pairs with value as a fraction of
    1; the card's scales are percent floors, highest first.
    """
    settings = client.course_settings(course_id)
    if not settings.get("grading_standard_enabled"):
        return []
    wanted = settings.get("grading_standard_id")
    for standard in client.paginate(f"/api/v1/courses/{course_id}/grading_standards"):
        if wanted is None or standard.get("id") == wanted:
            scheme = standard.get("grading_scheme") or []
            return sorted(((str(e["name"]), float(e["value"]) * 100) for e in scheme),
                          key=lambda pair: -pair[1])
    return []


def _gpa(value) -> str:
    return "—" if value is None else f"{value:.2f}"


def fold_groups(courses, scores: dict, credits: dict, groups: dict):
    """Replace each group's member classes with one unit for the GPA.

    The unit's score is the mean of the members that have one (grade:
    mean -- how YU's morning session is graded, per Ari). Members keep a row
    of their own, marked as part of the unit, with no credits of their own.
    Returns (courses, scores, credits, member -> unit name).
    """
    courses, scores, credits = list(courses), dict(scores), dict(credits)
    part_of: dict[str, str] = {}
    for key, group in groups.items():
        # A group with no `grade` is a track, not a unit: it names which
        # classes share a calendar (regen_zman_dates reads it) and folds
        # nothing. Banner grades each morning class on its own, at its own
        # hours -- decisions/2026-09-05-the-morning-classes-count-one-by-one.md.
        if not group.get("grade"):
            continue
        members = [c for c in group.get("courses", []) if any(k == c for k, _ in courses)]
        if not members:
            continue
        unit = f"group:{key}"
        NAMES.setdefault(unit, group.get("name") or key)
        have = [scores[c] for c in members if scores.get(c) is not None]
        scores[unit] = sum(have) / len(have) if have else None
        credits[unit] = group.get("credits")
        for c in members:
            part_of[c] = group.get("name") or key
            credits[c] = None
        first = min(i for i, (k, _) in enumerate(courses) if k in members)
        courses.insert(first, (unit, None))
    return courses, scores, credits, part_of


def letter_tone(letter) -> str:
    """A grade letter's colour class: A and B clear (high), D and F red (low)."""
    base = (letter or "").rstrip("+-")
    return "high" if base in ("A", "B") else "low" if base in ("D", "F") else ""


def gpa_section(courses, scores: dict, scales: dict, credits: dict,
                inputs: dict, groups: dict | None = None,
                score_source: dict | None = None,
                unmapped: dict | None = None,
                attendance: dict | None = None) -> str:
    """The Status page's one card: term and cumulative GPA from the scores
    Canvas holds today, then one row per class with the percentage it needs
    for its next letter and, under that, its absences (attendance_rows).

    Two cards each listed every class, so the same thirteen names ran down
    the page twice and the absence figure sat a screen below the grade it
    belongs with. The grade line leads because it is the one with arithmetic
    behind it; a unit made of members (the morning session) has no room of
    its own, so only its members carry an absence line.

    Arithmetic only. Nothing here says what a score will be, and nothing
    says where to spend effort: it names thresholds and stops. Every gap in
    the inputs -- no score, no scale, no credit count, no transcript -- is
    said out loud rather than filled in, because a GPA built on a guessed
    credit count is a confident wrong number.
    """
    default_scale, points = inputs["scale"], inputs["points"]
    # Where each course's bands come from, in precedence order: the
    # professor's Canvas standard, the syllabus, then the default.
    scale_source = {code: "syllabus scale" for code in inputs["course_scales"]}
    scale_source.update({code: "Canvas grading standard" for code in scales})
    scales = {**inputs["course_scales"], **scales}
    courses, scores, credits, part_of = fold_groups(courses, scores, credits,
                                                    groups or {})
    rows, graded, uncounted = [], [], []
    for code, extract in courses:
        if code in part_of:
            # A member of a unit: shown for its own threshold, counted
            # through the unit, never on its own.
            percent = scores.get(code)
            scale = scales.get(code) or default_scale
            letter = letter_for(percent, scale)
            step = next_letter(percent, scale) if percent is not None else None
            figure = ("no score yet" if percent is None
                      else f"{percent:.1f}%" + (f" {letter}" if letter else ""))
            need = (f"{step[1]:g}% for {step[0]}" if step
                    else "top of the scale" if letter else "Canvas has no current score")
            beside, absent = (attendance or {}).get(code, ("", ""))
            rows.append(
                f"<div class='row member'><div class=what style='color:{tint_of(code)}'>"
                f"{esc(named(code))}{beside}</div>"
                f"<div class='where att {letter_tone(letter)}'>{esc(figure)}</div>"
                f"<div class=who>{esc(need)} \u00b7 part of {esc(part_of[code])}, "
                f"counted there</div>{absent}</div>")
            continue
        percent = scores.get(code)
        scale = scales.get(code) or default_scale
        letter = letter_for(percent, scale)
        pts = points_for(letter, points)
        cred = credits.get(code)
        if pts is not None and cred:
            graded.append((code, float(cred), percent, pts))
        else:
            uncounted.append(code)

        if percent is None:
            figure, tone, need = "no score yet", "", "Canvas has no current score"
        else:
            figure = f"{percent:.1f}%" + (f" {letter}" if letter else "")
            tone = letter_tone(letter) if letter else "brass"
            step = next_letter(percent, scale)
            if not scale:
                need = "scale not confirmed"
            elif step is None and letter:
                need = "top of the scale"
            elif step:
                need = f"{step[1]:g}% for {step[0]}"
            else:
                need = "below the scale"
        why = []
        if cred is None:
            why.append("credits unknown, not counted")
        elif code.startswith("group:"):
            why.append(f"{cred:g} credits, one grade: mean of its classes")
        if percent is not None and scale:
            why.append(scale_source.get(code, "default scale"))
        if percent is not None and (score_source or {}).get(code):
            why.append(score_source[code])
        if (unmapped or {}).get(code):
            why.append("graded but not in the syllabus's weights: "
                       + ", ".join(unmapped[code]))
        beside, absent = (attendance or {}).get(code, ("", ""))
        rows.append(
            f"<div class=row><div class=what style='color:{tint_of(code)}'>"
            f"{esc(named(code))}{beside}</div>"
            f"<div class='where att {tone}'>{esc(figure)}</div>"
            f"<div class=who>{esc(' \u00b7 '.join([need] + why))}</div>{absent}</div>")

    this_credits = sum(c for _, c, _, _ in graded)
    # The whole term's credits, scored or not: the target has to be reached
    # over all of them, not only the classes that happen to have a score.
    term_credits = sum(float(credits.get(code) or 0) for code, _ in courses)
    this_gpa = term_gpa([(c, p) for _, c, _, p in graded])
    prior_gpa, prior_credits = inputs["prior_gpa"], float(inputs["prior_credits"] or 0)
    # Members of a unit are not units themselves: 5 classes + 1 morning
    # session is 6, not 9.
    units = len([c for c, _ in courses if c not in part_of])
    counted = f"{len(graded)} of {units} classes counted"

    heads = [f"<div class=gpahead><span class=gpanum>{_gpa(this_gpa)}</span>"
             f"<span class=gpalbl>term, if it ended today</span>"
             f"<span class=gpasub>{esc(counted)}</span></div>"]
    if this_gpa is not None:
        after = cumulative(prior_gpa, prior_credits, this_gpa, this_credits)
        prior_note = (f"over the {len(graded)} scored classes, after "
                      f"{prior_credits:g} prior credits at {_gpa(prior_gpa)}"
                      if prior_credits else "first term, so the same figure")
        heads.append(f"<div class=gpahead><span class=gpanum>{_gpa(after)}</span>"
                     f"<span class=gpalbl>cumulative at this pace</span>"
                     f"<span class=gpasub>{esc(prior_note)}</span></div>")
    if term_credits:
        # The ceiling, not a target Ari typed: an A in every credit this
        # term, folded into the prior record. Ari, 2026-09-06: "the highest
        # number mathematically possible, call it max GPA".
        top = max(points.values()) if points else 4.0
        ceiling = max_cumulative(prior_gpa, prior_credits, term_credits, top)
        at_top = sum(1 for _, _, _, p in graded if p >= top)
        line = f"an A in every class over {term_credits:g} credits"
        if graded:
            line += (f"; today {at_top} of {len(graded)} scored "
                     f"{'class is' if len(graded) == 1 else 'classes are'} there")
        heads.append(f"<div class=gpahead><span class=gpanum>{_gpa(ceiling)}</span>"
                     f"<span class=gpalbl>max GPA this term can reach</span>"
                     f"<span class=gpasub>{esc(line)}</span></div>")

    notes = []
    if not default_scale and not scales:
        notes.append("No letter scale is set, so no letters and no GPA: "
                     "fill scale in data/gpa.json.")
    elif any(v == "default scale" for v in
             (scale_source.get(c, "default scale") for c, _ in courses)):
        notes.append("YU sets no university-wide bands; a class marked "
                     "'default scale' uses the standard 10-point bands until "
                     "its syllabus says otherwise.")
    uncounted = [c for c in uncounted if c not in part_of]
    if uncounted and (default_scale or scales):
        notes.append("Not counted: " + ", ".join(named(c) for c in uncounted) + ".")
    notes.append("A score is today's graded work on the syllabus's own "
                 "weights, with Canvas's score as the named fallback. This "
                 "card does arithmetic on it and names thresholds; it does "
                 "not predict a grade or rank what to work on.")
    if attendance is not None:
        notes.append("Absences are inferred from the Canvas Roll Call "
                     "score, not from a register of missed classes — Canvas "
                     "publishes a score and nothing more. Treat a count as "
                     "an estimate and the allowance as the binding number.")
    body = ("<div class=gpaheads>" + "".join(heads) + "</div>"
            + "".join(rows)
            + "".join(f"<div class=note>{esc(n)}</div>" for n in notes))
    return (f"<section data-page=status><h2>Grades and attendance</h2>"
            f"<div class=card>{body}</div></section>")


def attendance_rows(courses, events, now, roll_call, notes,
                    teaching=None) -> dict[str, tuple[str, str]]:
    """Absences used and left, per class, for the rows of the Status card:
    course code -> (what sits beside the class name -- the attendance share
    and the professor's address -- and the absence line under the grade).

    Deliberately full of "not stated": six of seven syllabi have not been
    posted, and an invented allowance would tell Ari he has absences in hand
    that nobody granted him. The line says what it does not know.
    """
    rows: dict[str, tuple[str, str]] = {}
    for code, extract in courses:
        allowance, source = absence_allowance(extract, code, notes)
        held = len([e for e in _classes_of(events, code) if e.end <= now])
        score, points = roll_call.get(code, (None, None))
        used = estimated_absences(score, points, held)
        left = remaining(allowance, used)

        if left is not None:
            tone = "clear" if left > 1 else "brass"
            figure = f"{left} left"
        elif allowance is not None:
            tone, figure = "", f"{allowance} allowed"
        else:
            tone, figure = "", "not stated"

        detail = []
        if used is not None:
            # "0 of 2 missed" reads as "0 of 2 ALLOWED", which is the one
            # thing this number is not -- the allowance is the figure on the
            # right, and for most courses there isn't one. Name both counts.
            held_word = "class" if held == 1 else "classes"
            detail.append(f"{held} {held_word} so far, "
                          + ("none missed" if used == 0 else f"{used} missed"))
        elif held:
            held_word = "class" if held == 1 else "classes"
            detail.append(f"{held} {held_word} so far, "
                          "no attendance record in Canvas")
        else:
            detail.append("no classes yet")
        if allowance is not None:
            detail.append(f"allows {allowance}"
                          + (" (from notes)" if source == "notes" else ""))
        else:
            detail.append("no absence limit stated in the syllabus")

        # Next to the class name, because "who do I mail about this" is the
        # question the attendance figure provokes. The ADDRESS is the visible
        # text: the name is already implied by the class, and an address you
        # can read is one you can also copy, retype on a phone, or check
        # against the one your mail client autocompletes. The name goes in
        # the title. A course with no address shows nothing -- never a guess.
        who = (teaching or {}).get(code)
        prof = ""
        if who:
            name, email = who
            prof = (f"<a class=prof href='mailto:{esc(email)}'"
                    + (f" title='{esc(name)}'" if name else "")
                    + f">{esc(email)}</a>")

        # Beside the class name, in the form a syllabus threshold is written
        # in ("below 80% fails"), as a pill in the figure's tone. Absent when
        # there is no Roll Call record.
        percent = attended_percent(held, used)
        pct = ("" if percent is None else
               f" <span class='attpct{f' {tone}' if tone else ''}'>"
               f"{percent}% attendance</span>")

        rows[code] = (
            pct + prof,
            f"<div class=who><span class='att {tone}'>{esc(figure)}</span> "
            f"\u00b7 {esc(' \u00b7 '.join(detail))}</div>")
    return rows


def previous_panel(events, now, notes, upcoming) -> str:
    """The last lecture OF THE SUBJECT you are about to walk into.

    Not the last class of any subject -- that is almost always a different
    course, which is no preparation for the one you are heading to. The point
    is to arrive at Prayer Seminar refreshed on the last Prayer Seminar.

    Its own block under the next-class card, flush with the other blocks on
    Today, and ALWAYS shown.

    RETRACTED 2026-09-02, twice. It began closed by default inside the
    next-class card, so as not to compete with the headline; Ari reported the
    summary "not showing up" while the takeaway sat one click away. Opened by
    default, it was still a fold inside a blue card. A panel whose entire job
    is to display a sentence displays it, as a plain block, with no control.

    The summary is whatever the tool actually has: that week's takeaway if a
    note exists, otherwise a plain statement that nothing was captured. It
    does NOT invent a description of a lecture nobody recorded.
    """
    subject = course_key(upcoming)
    previous = previous_class(events, now, course=subject)
    if previous is None:
        # Named here too: a generic "Previous class" on the first session of
        # term reads as a bug, not as an answer.
        return (f"<section data-page=now><h2 id=pvlabel>Summary of "
                f"{esc(named(subject))}&rsquo;s last class</h2>"
                "<div class=card id=pvbody><p class=pvnone>This is the "
                "first session of this course, so there is nothing to catch "
                "up on.</p></div></section>")
    when = f"{previous.start:%A %d %b} · {previous.start:%H:%M}–{previous.end:%H:%M}"
    where = previous.location or "room not set"

    # The note describing THAT lecture. Keyed on `subject`, not code_of(),
    # because a two-block course reads as "JTH-1101 (second block)" here while
    # its notes are filed under the bare code -- so the qualifier matched
    # nothing and the panel was blank for exactly the courses that meet twice.
    #
    # Bounded by the lecture's own week: unbounded, this took the newest note
    # of the term, so in early September POL-1101 showed November's takeaway.
    said = last_covered(notes, subject, week_of(previous.start))
    tag = recording_tag(said) if said else ""
    body = (f"<p class=pvsum>{esc(said.summary)}</p>"
            + (f"<p class=vmemo>{esc(tag)}</p>" if tag else "") if said
            else "<p class=pvnone>No notes for this class yet. They appear the "
                 "week after its first slides are posted.</p>")
    # No course name inside the body: the summary line directly above it
    # already says whose last class this is, and open by default the two sat
    # one under the other saying the same words twice. Which block a two-block
    # course met in is still recoverable -- the meta line carries the day and
    # the time, which is what tells them apart.
    return (f"<section data-page=now><h2 id=pvlabel>Summary of "
            f"{esc(named(subject))}&rsquo;s last class</h2>"
            f"<div class=card id=pvbody>"
            f"<div class=pvmeta>{when} · {esc(where)}</div>"
            f"{body}</div></section>")


def note_body(note) -> str:
    """The note typeset as blocks, with the diagram inline.

    Design is research-led, not taste:
      - dual coding (Paivio; Mayer): the concept map is READ WITH the prose,
        not kept behind a control, so both codes are laid down together
      - spatial contiguity (Mayer): the diagram sits immediately under the
        takeaway it maps, not on a second surface the reader must hold in
        memory while looking at the first
      - advance organiser (Ausubel): it comes BEFORE the detail, so the prose
        lands on a structure that already exists
      - measure (Bringhurst; Dyson & Haselgrove): body text is capped near
        66 characters, which is why .nbody sets max-width in `ch`
    """
    out = []
    if note.diagram:
        out.append("<figure class=nfig><pre class=mermaid>"
                   f"{esc(note.diagram)}</pre>"
                   "<figcaption>How this week's ideas hang together</figcaption>"
                   "</figure>")
    for kind, payload in note_blocks(note.body):
        if kind == "head":
            out.append(f"<h4 class=nh>{esc(payload)}</h4>")
        elif kind == "para":
            out.append(f"<p class=np>{esc(payload)}</p>")
        elif kind == "code":
            out.append(f"<pre class=nc>{esc(payload)}</pre>")
        elif kind == "list":
            cells = "".join(f"<li>{esc(item)}</li>" for item in payload)
            out.append(f"<ul class=nl>{cells}</ul>")
    quiz = parse_quiz(note.body)
    if quiz:
        # The quiz is the Cornell cue column: questions visible, answers
        # hidden, so the page can be used as a test rather than a reread.
        cards = "".join(
            f"<details class=q><summary>{esc(item.question)}</summary>"
            f"<div class=qa>{esc(item.answer) or 'No answer written yet.'}</div>"
            "</details>" for item in quiz)
        out.append(f"<div class=selftest><span class=tkl>Self-test "
                   f"&middot; {len(quiz)} questions</span>{cards}</div>")
    return f"<div class=nbody>{''.join(out)}</div>"


def note_card(note, course: str, today, inner: bool = False) -> str:
    """One week's entry: header, links, and the note itself behind a control.

    `inner` returns the contents without the outer .wk div, so the caller can
    put the course class on that wrapper for filtering.
    """
    links = []
    if note.notes_url:
        links.append(f"<a href='{esc(note.notes_url)}' target=_blank "
                     "rel=noopener>Doc</a>")
    if note.quiz_url:
        links.append(f"<a href='{esc(note.quiz_url)}' target=_blank "
                     "rel=noopener>Quiz</a>")
    nxt = upcoming_review(note, today)
    meta = esc(posted_label(note)) + (
        "" if nxt is None else " · review this weekend" if nxt == 0
        else f" · review in {nxt}d")
    # The reader is one control among three identical chips in ONE row at
    # the card's foot. It is last so that, opened, it can drop to a full
    # line of its own while Doc and Quiz stay where they were.
    reader = (f"<details class=rdr><summary><span class=rd>Read notes</span>"
              f"<span class=cl>Close notes</span></summary>"
              f"{note_body(note)}</details>")
    body = (card_head(course, note.title, meta)
            + f"<div class=wksum>"
            f"<p>{esc(note.summary or note.body[:220])}</p>"
            + (f"<p class=vmemo>{esc(recording_tag(note))}</p>"
               if recording_tag(note) else "") + "</div>"
            f"<div class=wkact>{''.join(links)}{reader}</div>")
    return body if inner else f"<div class=wk>{body}</div>"


def card_head(course: str, title: str, meta: str) -> str:
    """The head every Classes card shares: the title on its own line, then
    one mono line of meta. The course name is in that line as a tag the
    stylesheet shows only on the All tab -- on a course's own tab the
    sidebar already says whose card it is.

    One shape for notes, pending material and discarded recordings, so the
    grid reads as one list rather than three kinds of thing."""
    # The course tag in the class's own colour, the one its tab and its
    # Assignments rows already wear, so a Review card reads as that class's
    # at a glance rather than by reading the tag.
    return (f"<div class=wkhead><div class=ntitle>{esc(title)}</div>"
            f"<div class=nmeta><span class=ncourse style='color:{tint_of(course)}'>"
            f"{esc(named(course))}</span><span class=nweek>{meta}</span></div></div>")


def pending_card(course: str, week: str, sources: list[str]) -> str:
    """A course-week that has material but no note yet.

    A transcript is written minutes after a recording lands; the note comes
    at the next scheduled run. Between the two the Classes tab used to show
    nothing at all, so a lecture recorded at 16:14 looked lost until the
    morning. This is the honest state: the material is here, the note is not.
    """
    kinds = {"transcript": "transcript ready", "slides": "slides staged"}
    lines = []
    for source in sources:
        kind, _, name = source.partition(": ")
        name, _, mark = name.partition(" (")
        # `2026-09-02-new-recording-51.txt` -> `New Recording 51`; a deck
        # keeps its own name minus the extension.
        stem = re.sub(r"^\d{4}-\d{2}-\d{2}-", "", name.rsplit(".", 1)[0])
        if kind == "transcript":
            stem = stem.replace("-", " ").title()
        label = kinds.get(kind, kind)
        lines.append(f"<p class=vmemo>{esc(label)}: {esc(stem)}"
                     + (f" ({esc(mark.rstrip(')'))})" if mark else "") + "</p>")
    monday = date.fromisoformat(week)
    return (card_head(course, "Notes pending", f"week of {monday:%-d %b}")
            + f"<div class=wksum><span class=tkl>Waiting</span>"
            f"<p>Material is in; the notes, quiz and diagram are written at "
            f"the next scheduled run (7am or 8pm).</p>{''.join(lines)}</div>")


def discard_card(entry: dict) -> str:
    """A recording whisper could not hear: dropped, and said so.

    The alternative was a transcript of [SIDE CONVERSATION] markers turning
    into a page of notes about nothing at 7am. Ari asked for the drop to be
    automatic and visible, so this card is what "visible" means.
    """
    course = entry["course"]
    started = datetime.fromisoformat(entry["started"])
    stem = entry["name"].rsplit(".", 1)[0]
    return (card_head(course, "Recording discarded", f"{started:%a %-d %b %H:%M}")
            + f"<div class=wksum><span class=tkl>Too faint</span>"
            f"<p>{esc(stem)} ran {entry['minutes']:.0f} minutes but whisper "
            f"heard only {entry['words']} real words "
            f"({entry['words_per_minute']:.0f}/min; a lecture is 100+, the "
            f"floor is {entry['floor']}). No notes will be written from it. "
            f"If the class matters, get the slides or a classmate's notes, "
            f"and next time keep the phone nearer the lecturer.</p></div>")


def discard_rows(course: str, entries: list[dict], today) -> list[str]:
    """Recent discards for ONE course, wrapped for the tab filter."""
    rows = []
    for entry in sorted(entries, key=lambda e: e["started"]):
        if entry["course"] != course:
            continue
        when = datetime.fromisoformat(entry["started"]).date()
        if (today - when).days > DISCARD_SHOWN_DAYS:
            continue
        rows.append(f"<div class='wk c-{esc(course)}'>" + discard_card(entry)
                    + "</div>")
    return rows


def pending_rows(course: str, waiting: dict) -> list[str]:
    """The pending cards for ONE course, wrapped for the tab filter."""
    return [f"<div class='wk c-{esc(course)}'>" + pending_card(course, week, sources)
            + "</div>"
            for (code, week), sources in sorted(waiting.items()) if code == course]


def lecture_week_rows(groups, docs: dict, counts: dict,
                      starts: dict | None = None) -> list[str]:
    """One "Lectures of the week" row per class: the newest week taught, its
    chapters listed, its Doc linked once uploaded; earlier weeks behind one
    control. Unlike the quizzes this is not cleared on Monday -- the week's
    lectures in one place is a thing to come back to, not a sitting.

    `counts` is bumped per class so the tab counts agree with the rows.
    `starts` is course -> term start, for the week number in each title.
    """
    starts = starts or {}
    rows = []
    by_course: dict[str, list] = {}
    for group in groups:
        by_course.setdefault(group.course, []).append(group)
    for course, weeks in by_course.items():
        latest, past = weeks[0], weeks[1:]
        counts[course] = counts.get(course, 0) + 1
        monday = date.fromisoformat(latest.week)
        start = starts.get(course)
        meta = (f"from {monday:%-d %b} · "
                f"{len(latest.notes)} lecture{'' if len(latest.notes) == 1 else 's'}"
                + (" · so far" if latest.current else ""))
        chapters = "".join(f"<li>{esc(n.title)}</li>" for n in latest.notes)
        act = []
        url = docs.get(f"{course}/{latest.week}")
        if url:
            act.append(f"<a href='{esc(url)}' target=_blank rel=noopener>Doc</a>")
        if past:
            lines = []
            for group in past:
                when = date.fromisoformat(group.week)
                link = docs.get(f"{course}/{group.week}")
                titles = esc("; ".join(n.title for n in group.notes))
                n = week_number(group.week, start)
                lines.append(
                    f"<p class=vmemo>{f'week {n}' if n else f'week of {when:%-d %b}'}"
                    + (f" · <a href='{esc(link)}' target=_blank rel=noopener>Doc</a>"
                       if link else "") + f" · {titles}</p>")
            act.append(f"<details class=rdr><summary><span class=rd>Past weeks · "
                       f"{len(past)}</span><span class=cl>Hide past weeks</span>"
                       f"</summary><div class=qs>{''.join(lines)}</div></details>")
        rows.append(f"<div class='wk c-{esc(course)}'>"
                    + card_head(course, week_title(latest.week, start), meta)
                    + f"<div class=wksum><ul class=nl>{chapters}</ul></div>"
                    + (f"<div class=wkact>{''.join(act)}</div>" if act else "")
                    + "</div>")
    return rows


def review_section(notes, today, courses: list[str],
                   exams: list[dict] | None = None) -> str:
    """The Review page as ONE card: the mock papers, then the weekend's
    quizzes, sharing a class list.

    Two cards each carried the 13-class sidebar, so one exam row stood
    beside a column taller than the screen and the quiz began a screen
    below it. The exam leads because it is dated and sooner; the tab count
    is exams plus quizzes, and a class with neither says so once.

    Questions are visible; answers are behind a disclosure. Seeing the answer
    with the question is not a test, and this section exists to be a test.
    """
    due = due_reviews(notes, today)
    parts = ["<section data-page=review><h2>Review</h2><div class=card id=rv>"]
    rows, counts = exam_rows(exams or [])
    for item in due:
        course = item.note.course
        counts[course] = counts.get(course, 0) + 1
        # The quiz sits behind the same control Classes uses for its notes,
        # so the card is a list of titles until one is opened.
        n = len(item.questions)
        block = [f"<div class='wk c-{esc(course)}'>"
                 + card_head(course, item.note.title, item.label)
                 + "<div class=wkact><details class=rdr><summary>"
                 f"<span class=rd>Show quiz · {n}</span>"
                 "<span class=cl>Hide quiz</span></summary><div class=qs>"]
        for question in item.questions:
            answer = (f"<div class=qa>{esc(question.answer)}</div>"
                      if question.answer else
                      "<div class=qa>No answer written for this one.</div>")
            block.append(f"<details class=q><summary>{esc(question.question)}"
                         f"</summary>{answer}</details>")
        block.append("</div></details></div></div>")
        rows.append("".join(block))
    starts = {c: getattr(load_extract(c), "term_start", None) for c in courses}
    rows.extend(lecture_week_rows(week_groups(notes, today), week_docs(), counts, starts))
    counts.update({c: counts.get(c, 0) for c in courses})
    parts.append(tab_filter(
        "rv", courses, counts, rows,
        empty_note="Nothing to review. Mock papers appear here a week before "
                   "an exam, and every lecture from Monday to Friday comes up "
                   "on Saturday and stays through Sunday, so this fills in "
                   "once the week's first notes land."))
    parts.append("</div></section>")
    return "".join(parts)


def main() -> int:
    DataPaths.apply()
    today = date.today()
    now = datetime.now()

    events, courses = [], []
    for path in sorted(EXTRACT_DIR.glob("*.json")):
        extract = load_extract(path.stem)
        if extract is None:
            continue
        found = class_events(extract, path.stem)
        events.extend(found)
        # A dated, unfinished term makes a class current -- not a calendar
        # block. The registrar lists HES-1040 with no meeting times, and it
        # was missing from every tab until this stopped requiring one.
        if CurrentCourse.listed(extract, path.stem, today, events=found):
            courses.append((path.stem, extract))

    deadlines = []
    canvas_error = None
    # Roll Call score per course code, for the attendance section. Gathered in
    # the pass that already walks every course rather than a second round of
    # requests.
    roll_call: dict[str, tuple] = {}
    # Current score per course code and each course's own grading scale,
    # for the GPA card. Enrollments come in one call; the scale is one
    # settings call per course, plus the standard itself where one is set.
    scores: dict[str, float | None] = {}
    scales: dict[str, list] = {}
    # How each score was reached, and any graded work the syllabus mapping
    # could not place -- both shown on the row, because a wrong mapping is
    # a wrong grade and a Canvas fallback is a weaker number.
    score_source: dict[str, str] = {}
    unmapped: dict[str, list[str]] = {}
    # Course code -> (professor name, email). Gathered in the same pass, from
    # the teacher list that now rides along on the courses request.
    teaching: dict[str, tuple[str, str]] = {}
    # Canvas URL -> why homework_prep stages nothing for it. Read off the same
    # rule homework_prep applies, so the note and the skip cannot disagree.
    undrafted: dict[str, str] = {}
    # Canvas URLs already handed in. The drafts panel clears these rows.
    submitted: set[str] = set()
    # Canvas URL -> (title, code, assignment text), gathered here because
    # this is the one place the text is in hand. The links are built at the
    # Due card, once the class names are loaded -- named() here still
    # answers with the code.
    chat_src: dict[str, tuple[str, str, str]] = {}
    try:
        from studybuddy.canvas_client import CanvasClient
        from studybuddy.homework import prompt_text, undraftable_reason
        from studybuddy.instructors import instructor_in
        client = CanvasClient()
        by_course = {}
        for enrolment in client.my_enrollments():
            grades = enrolment.get("grades") or {}
            by_course[enrolment.get("course_id")] = grades.get("current_score")
        for course in client.active_courses():
            full = course.get("course_code") or "?"
            code = full.rsplit("-", 1)[0]
            try:
                scales[code] = canvas_scale(client, course["id"])
            except Exception:                              # noqa: BLE001
                scales[code] = []          # the default scale applies
            who = instructor_in(syllabus_text(full), course.get("teachers") or [])
            if who:
                teaching[code] = who
            found = client.assignments(course["id"])
            deadlines.extend(deadline_events(found,
                                             course.get("course_code") or "?"))
            for item in found:
                if (item.get("submission") or {}).get("submitted_at") \
                        and item.get("html_url"):
                    submitted.add(item["html_url"])
                why = undraftable_reason(item)
                if why and item.get("html_url"):
                    undrafted[item["html_url"]] = why
                if item.get("html_url"):
                    chat_src[item["html_url"]] = (item.get("name") or "", code,
                                                  prompt_text(item))
            # The course's percentage on the SYLLABUS's weights. Canvas's own
            # current score is the fallback, named as such, for a course
            # whose syllabus gave no components.
            extract = load_extract(code)
            components = extract.components if extract else []
            points_based = bool(extract) and extract.grading_scheme == "points"
            if components or points_based:
                group_names = {g["id"]: g.get("name") or ""
                               for g in client.assignment_groups(course["id"])}
                marks = [{"id": a.get("id"), "name": a.get("name") or "",
                          "group": group_names.get(a.get("assignment_group_id"), ""),
                          "score": (a.get("submission") or {}).get("score"),
                          "possible": a.get("points_possible"),
                          "excused": (a.get("submission") or {}).get("excused"),
                          "omit": a.get("omit_from_final_grade"),
                          "grading_type": a.get("grading_type")}
                         for a in found]
                if points_based:
                    scores[code] = points_score(marks)
                    got = sum(float(m["possible"] or 0) for m in marks
                              if m["score"] is not None)
                    score_source[code] = (f"syllabus: points added up, "
                                          f"{got:g} points graded so far")
                else:
                    scores[code], mapped, unmapped[code] = syllabus_score(components, marks)
                    # How much of the course the score rests on. A 47% built
                    # from one two-point homework is arithmetic, not a grade,
                    # and the row has to say which.
                    graded = sum(c.weight_pct for c in components if c.name in mapped)
                    score_source[code] = (f"syllabus weights, {graded:g}% of the "
                                          "course graded so far")
            else:
                scores[code] = by_course.get(course["id"])
                score_source[code] = "Canvas score, no syllabus weights"
            for item in found:
                if "attend" not in (item.get("name") or "").lower():
                    continue
                sub = item.get("submission") or {}
                roll_call[code] = (sub.get("score"),
                                   item.get("points_possible"))
    except Exception as exc:                              # noqa: BLE001
        canvas_error = f"{type(exc).__name__}: {exc}"
    events.extend(deadlines)

    parts = [
        # The artifact wrapper supplies its own head, but this file is also
        # opened directly by --open, and without a charset every em dash and
        # middot in it renders as mojibake.
        "<meta charset=utf-8>",
        # Same reason as the charset: the artifact wrapper supplies its own,
        # but this file is opened directly too -- and without this a phone
        # lays it out at 980px and zooms out, so the paging never engages.
        '<meta name=viewport content="width=device-width,initial-scale=1,'
        'viewport-fit=cover">',
        "<title>StudyBuddy — Fall 2026</title>",
        # BEFORE the stylesheet: the saved theme is stamped on the root while
        # the page is still blank, so it never paints in the other one first.
        # The stamp is the same data-theme the artifact viewer sets, which is
        # what the palette already keys on; "system" clears it and the page
        # follows the device again. localStorage is wrapped because a viewer
        # in a private window or a sandboxed frame throws on the read.
        "<script>try{var t=localStorage.getItem('theme');"
        "if(t==='light'||t==='dark')document.documentElement.dataset.theme=t}"
        "catch(e){}"
        # The text size the same way: the step index, applied as the root
        # multiplier before anything has laid out.
        "try{var s=localStorage.getItem('type-size');if(/^[0-6]$/.test(s))"
        f"document.documentElement.style.setProperty('--type',{TYPE_STEPS}[+s])}}"
        "catch(e){}</script>",
        FONTS,
        f"<style>{CSS}</style>",
        "<div class=wrap>",
        # The radios lead the wrap because every paging rule reaches its
        # target with `~`, which only sees LATER siblings -- the nav below,
        # .cols, and the top-level sections all have to come after them.
        "<input type=radio name=pg class=pgin id=pg-now checked><input type=radio name=pg class=pgin id=pg-week><input type=radio name=pg class=pgin id=pg-work><input type=radio name=pg class=pgin id=pg-review><input type=radio name=pg class=pgin id=pg-classes><input type=radio name=pg class=pgin id=pg-status>",
        # Since 2026-09-07 the theme switch sits on the Settings card with
        # the other preferences; the header is the title, term and stamp.
        "<header><div class=hrow><h1>StudyBuddy</h1></div>",
        "<div class=term>Fall 2026</div>",
        f"<div class=stamp id=stamp>{esc(today.strftime('%A %d %B'))} · "
        f"built {esc(now.strftime('%H:%M'))} · <span id=live>local copy</span>"
        "</div>",
        "</header>",
        token_notice(today),
        # OUTSIDE the header, though it renders directly under the stamp. A
        # sticky element only sticks within its containing block, and the
        # header ends immediately after the nav -- so inside it the bar
        # scrolled away after about 100px, which is not sticky at all. As a
        # sibling its container is .wrap, which spans the page.
        # A rail down the left on a desktop, the brand at its top (the
        # header's h1 hides there); the .tabs box alone is the phone's
        # bottom bar (Ari, 2026-09-16, after Canvas).
        "<nav class=pgnav aria-label=Sections><span class=brand>StudyBuddy</span><div class=tabs>" + "".join(
            f"<label class=pgbtn for=pg-{t}>{TABICON[t]}<span>{n}</span></label>"
            for t, n in (("now", "Today"), ("week", "Week"), ("work", "Assignments"),
                         ("review", "Review"), ("classes", "Classes"), ("status", "Status"))
        ) + "</div></nav>",
        "<div class=cols>",
    ]

    # ---- left column: what is happening -------------------------------------
    parts.append("<div class=cols>")

    # From EVERY extract, not just the current courses: a past course still
    # shows a tab for its notes, and it should carry its name there too.
    for path in sorted(EXTRACT_DIR.glob("*.json")):
        found = load_extract(path.stem)
        if found is not None:
            NAMES[path.stem] = found.course_name or ""

    # A tab per CLASS, not per class-that-happens-to-have-items. An empty tab
    # is information: it says the course exists and wants nothing yet, which
    # is the common state early in term. Computed once here because Due next,
    # Review and Classes must all show the SAME list of classes.
    slides = sorted(MATERIAL_DIR.glob("**/*.txt")) if MATERIAL_DIR.exists() else []
    loaded, broken = [], []
    for path in sorted(NOTES_DIR.glob("**/*.md")) if NOTES_DIR.exists() else []:
        try:
            loaded.append(parse_note(path.read_text()))
        except ValueError as exc:
            broken.append(f"{path.name}: {exc}")
    with_notes = group_by_course(loaded) if loaded else {}
    current = [code for code, _ in courses]
    # Past courses that still carry notes are appended, not dropped: last
    # term's material is still worth reaching, and losing access to it when a
    # course rolls off the current list would be a regression. A combined doc
    # or a draft does the same: the button and the class tab are the reason
    # those registries exist, and they have to show up with no extract on disk.
    docs = course_docs()
    draft_rows = homework_drafts(today, submitted)
    drafts = drafts_by_canvas(draft_rows)
    tab_courses = ClassTabs.listing(
        current, list(with_notes), list(docs),
        [d.get("course", "") for d in drafts.values()])
    assign_tints(tab_courses)
    # Each course's tint as a custom property on its `c-<CODE>` class: the
    # skin draws the dot before a name from it, while the name stays ink.
    parts.append("<style>" + "".join(f".c-{esc(c)}{{--tint:{COURSE_TINT[c]}}}" for c in tab_courses)
                 + "</style>")


    # The left stack of Today -- next class, its last-session summary, then
    # mail -- is ONE grid item, so on a wide screen the Today list sits in
    # one row beside all three and the two columns share a top and a bottom
    # edge. As three separate grid items the rows stretched to Today's
    # height and the gaps between the left cards grew with it.
    parts.append("<section data-page=now class=nowleft>")
    upcoming = next_up(events, now)
    if upcoming:
        parts.append(
            f"<section data-page=now><h2>Next class</h2>"
            f"<div class='card next'>"
            f"<div class=big id=nextname style='color:{tint_of(code_of(upcoming))}'>{esc(named(code_of(upcoming)))}</div>"
            f"<div class=meta id=nextmeta>"
            f"{upcoming.start:%A %d %b} · {upcoming.start:%H:%M}–"
            f"{upcoming.end:%H:%M} · {esc(upcoming.location or 'room not set')}</div>"
            "</div></section>")
        parts.append(previous_panel(events, now, loaded, upcoming))

    parts.append(mail_panel())
    parts.append("</section>")
    # Hand-entered entries WIN: they fill the courses with no syllabus to
    # match against, and they are the way to correct a bad match.
    for code, entry in instructor_overrides().items():
        teaching[code] = (entry.get("name") or "", entry["email"])
    parts.append(gpa_section(courses, scores,
                             {k: v for k, v in scales.items() if v},
                             course_credits(), gpa_inputs(), credit_groups(),
                             score_source, unmapped,
                             attendance_rows(courses, events, now, roll_call,
                                             loaded, teaching)))

    parts.append("<section data-page=now><h2>Today</h2><div class=card id=today>"
                 + today_card(events, today) + "</div></section>")

    # Every plan -- three windows, each way about Shabbat -- so the controls
    # below can pick one without a replan.
    from studybuddy.study import STUDY_WINDOWS, window_name
    timed = [e for e in events if not e.all_day]
    prefs_now = study_preferences()
    setting = "on" if prefs_now["study_on_shabbat"] else "off"
    window_now = window_name(prefs_now)
    all_plans = {name: {"off": study_plans(today, timed, study_on_shabbat=False, window=name),
                        "on": study_plans(today, timed, study_on_shabbat=True, window=name)}
                 for name in STUDY_WINDOWS}
    plans = all_plans[window_now][setting]

    # The grid is seven days of one calendar; the link beside the heading is
    # the rest of it, in a new tab so the dashboard stays where it was.
    parts.append("<section data-page=week><h2>Next 7 days "
                 "<a class='src cal' href='https://calendar.google.com/calendar/r/week' "
                 "target=_blank rel='noopener noreferrer'>Google Calendar</a></h2>"
                 "<div class=card id=week>")
    # Keyed by ISO date and handed to the live render, which rebuilds this grid
    # from Google Calendar and knows nothing about study blocks. Pre-rendered
    # HTML rather than structured data on purpose: the JS would otherwise have
    # to mirror named() and esc() a second time, and the last mirror in this
    # file drifted silently -- see the named() comment in the script below.
    def study_chips_of(blocks) -> dict[str, str]:
        chips: dict[str, str] = {}
        for block in blocks:
            chips[block.start.date().isoformat()] = chips.get(
                block.start.date().isoformat(), "") + (
                f"<span class='chip study c-{esc(block.course)}' "
                f"title='planned {block.days_before} "
                f"day(s) before {esc(block.title)}'>"
                f"<span class=t>{block.start:%H:%M}</span>"
                f"<span class=n>{esc(named(block.course))}</span>"
                f"<span class=r>study</span></span>")
        return chips
    study_chips = study_chips_of(plans)
    # The class list beside the grid counts every chip of a course this
    # week: classes, deadlines and study blocks alike, because each is a
    # thing that course puts in the week.
    week_base: list[tuple[date, str]] = []
    week_counts: dict[str, int] = {c: 0 for c in tab_courses}
    for day, items in week_schedule(events, today):
        for item in items:
            week_counts[code_of(item)] = week_counts.get(code_of(item), 0) + 1
        for item in day_deadlines(events, day):
            week_counts[code_of(item)] = week_counts.get(code_of(item), 0) + 1
        for block in plans:
            if block.start.date() == day:
                week_counts[block.course] = week_counts.get(block.course, 0) + 1
        # Deadlines lead the row. They gate the day -- what is owed decides
        # what the classes on either side of it are worth doing -- and an
        # all-day event has no time to interleave it by anyway.
        chips = "".join(due_chip(item, today) for item in day_deadlines(events, day))
        chips += "".join(
            f"<span class='chip c-{esc(code_of(item))}' title='{esc(item.location or '')}'>"
            f"<span class=t>{item.start:%H:%M}</span>"
            f"<span class=n style='color:{tint_of(code_of(item))}'>"
            f"{esc(named(code_of(item)))}</span>"
            f"{f'<span class=r>{esc(short_room(item.location))}</span>' if short_room(item.location) else ''}"
            "</span>"
            for item in items)
        week_base.append((day, chips))
    # Study blocks sit IN the day, beside the classes, because a suggestion
    # kept in a separate list is a suggestion Ari has to cross-reference
    # against his own day.
    parts.append(tab_filter(
        "wd", tab_courses, week_counts,
        week_rows([(day, chips + study_chips.get(day.isoformat(), ""))
                   for day, chips in week_base], today),
        deep=True, list_class="week"))
    parts.append("</div></section>")
    # The live render replaces this grid wholesale from calendar data. Study
    # blocks are not in the calendar, so without this they were silently
    # deleted the moment the page went live.
    parts.append("<script>window.STUDY_CHIPS="
                 + js_json(study_chips) + ";</script>")
    # The rows without their study blocks, so the Shabbat button can repaint
    # the grid with the other plan before the calendar has answered.
    parts.append("<script>window.WEEK_BASE=" + js_json(
        [{"iso": day.isoformat(), "chips": chips} for day, chips in week_base])
        + ";</script>")
    # The other plans too, so the controls can swap without a rebuild.
    stances = {"on": "Friday night and Saturday can hold study time.",
               "off": "The window from candle lighting to nightfall is left "
                      "alone, and those hours are spread across the rest of "
                      "the week."}
    baked = {name: {side: {"chips": study_chips_of(blocks), "count": len(blocks),
                           "stance": stances[side],
                           "when": window_phrase({**prefs_now, "study_window": name})}
                    for side, blocks in sides.items()}
             for name, sides in all_plans.items()}
    parts.append("<script>window.STUDY_PLANS=" + js_json(baked)
                 + ";window.STUDY_SETTING=" + js_json(setting)
                 + ";window.STUDY_WINDOW=" + js_json(window_now) + ";</script>")
    parts.append(settings_panel())
    parts.append(study_panel(plans, today))
    parts.append("</div>")

    # ---- right column: what is coming, and what the tool knows ---------------
    parts.append("<div class=cols>")

    # Baked into the card as data so the live pass, which rebuilds the rows
    # from the calendar, can put the same note back without a second fetch.
    needs = needs_you_by_canvas()
    # Staged-and-forgotten briefs join the Canvas-side skips. A brief flagged
    # `Needs you` is neither: its note comes from `needs`.
    undrafted = not_drafted_by_canvas(undrafted)
    from urllib.parse import quote
    chat = {url: chat_link(title, named(code), url, code, text)
            for url, (title, code, text) in chat_src.items()}
    # `drafts` was keyed above, with the class list: the same rows feed the
    # tab and the card. Baked as data too, so the live pass rebuilds them.
    parts.append("<section data-page=work><h2>Assignments</h2><div class=card id=due "
                 f"data-needs='{esc(json.dumps(needs))}' "
                 f"data-undrafted='{esc(json.dumps(undrafted))}' "
                 f"data-chat='{esc(json.dumps(chat))}' "
                 f"data-drafts='{esc(json.dumps(drafts))}' "
                 f"data-folder='{esc(quote(str(ROOT), safe=''))}'>")
    due_soon = upcoming_deadlines(events, today)
    if due_soon or drafts or not canvas_error:
        # Same All-then-per-class filter as Classes. Deadlines are where
        # filtering earns most: "what does POL-1301 want from me" is the
        # question actually asked, and it is unanswerable in a merged list.
        rows, counts = [], {c: 0 for c in tab_courses}
        claimed = claim_drafts(upcoming_deadlines(events, today, limit=None), drafts)
        for event in due_soon:
            code = code_of(event)
            counts[code] = counts.get(code, 0) + 1
            rows.append(deadline_row(event, today, needs, undrafted, chat,
                                     drafts.get(claimed.get(event.uid, ""))))
        # Drafts no row on screen claimed, after the dated rows, in the
        # registry's own order. Nothing uploaded is hidden: a draft owned by
        # the eleventh deadline still shows, as its own row.
        taken = {claimed[e.uid] for e in due_soon if e.uid in claimed}
        for key, d in drafts.items():
            if key in taken:
                continue
            counts[d["course"]] = counts.get(d["course"], 0) + 1
            rows.append(draft_row(d, chat.get(key, "")))
        parts.append(tab_filter(
            "dn", tab_courses, counts, rows,
            empty_note="Nothing due. Canvas holds no assignment for this "
                       "course yet — the morning watch catches the first one "
                       "and puts its deadline on your calendar."))
        if drafts:
            parts.append(f"<div class='note drafts'>{DRAFTS_NOTE}</div>")
    # Not `elif`: drafts alone can fill the list above while Canvas is down,
    # and the reader still has to be told the deadlines may be missing.
    if canvas_error and not due_soon:
        parts.append(f"<div class=note>Canvas unreachable — {esc(canvas_error)}. "
                     "The schedule above still comes from local data.</div>")
    parts.append("</div></section>")
    # On a Mac the start-with-Claude link opens the desktop app on this clone
    # (see app_link); everywhere else the href, the web session, stands.
    # Delegated on the card, so the rows the live pass rebuilds keep it.
    parts.append(
        "<script>document.getElementById('due').addEventListener('click',"
        "function(e){var a=e.target.closest&&e.target.closest('a[data-app]');"
        "if(!a||!/Mac/.test(navigator.platform))return;"
        "e.preventDefault();window.location.href=a.getAttribute('data-app');});"
        "</script>")

    parts.append(review_section(loaded, today, tab_courses, exams=mock_exams()))

    # Built here (the note data is in scope) but EMITTED after the two
    # columns close: a note reader in a 365px column cannot reach the
    # 66-character measure the research asks for. It gets full width.
    classes: list[str] = []
    credits = course_credits()
    classes.append(f"<section data-page=classes><h2>Classes "
                 f"<span class=hcount>("
                 f"{esc(credit_summary(credits, current, len(tab_courses) - len(current)))})"
                 f"</span></h2><div class=card id=nt>")
    waiting = pending_material()
    discards = discarded_recordings()
    rows = []
    for course in tab_courses:
        # Its own control at the top of the class, hidden on All where eight
        # of them would be noise rather than an offer.
        if docs.get(course):
            classes.append("")  # keep the buffer non-empty when there are no notes
            rows.append(
                f"<div class='wk coursedoc c-{esc(course)}'>"
                f"<a class=alldoc href='{esc(docs[course])}' target=_blank "
                f"rel=noopener>All lectures in one doc &rarr;</a>"
                f"<span class=alldocnote>Every week of {esc(named(course))} "
                "in a single printable document.</span></div>")
        for note in with_notes.get(course, []):
            rows.append(f"<div class='wk c-{esc(course)}'>"
                        + note_card(note, course, today, inner=True) + "</div>")
        rows.extend(pending_rows(course, waiting))
        rows.extend(discard_rows(course, discards, today))
    if rows:
        counts = {c: len(with_notes.get(c, [])) for c in tab_courses}
        classes.append(tab_filter(
            "nt", tab_courses, counts, rows, sort=True,
            empty_note="No notes yet. They appear here the week after this "
                       "course's first slides are posted — notes, a quiz and a "
                       "concept diagram, written overnight."))
    else:
        classes.append(
            f"<div class=note>No notes yet — {len(slides)} slide file(s) staged. "
            "Every class has a tab as soon as it has its first week: notes, a "
            "quiz and a concept diagram, written overnight.</div>")
    for problem in broken:
        classes.append(f"<div class=note style='color:var(--brass)'>unreadable — "
                     f"{esc(problem)}</div>")
    classes.append("</div></section>")

    # REMOVED 2026-09-02, at Ari's request: the Status tiles (courses, class
    # sessions, need review). The Study plan card, with the Shabbat button,
    # lives on this page instead.
    parts.append("</div></div>")
    parts.extend(classes)
    # The lookup the live re-render needs, baked in beside it. Without this
    # window.CLASS_NAMES is undefined and named() falls back to the code --
    # which is the bug this whole change exists to fix.
    parts.append("<script>window.CLASS_NAMES="
                 + js_json({k: v for k, v in NAMES.items() if v})
                 + ";</script>")
    # The newest note per course, for the same reason CLASS_NAMES is here: the
    # live render rebuilds the previous-class panel and cannot reach Python.
    #
    # Every note with a summary, not just the newest one: the live pass picks
    # by the previous lecture's WEEK, and that lecture moves as the day does,
    # so it cannot be resolved here. Ordered exactly as last_covered() orders
    # it -- lecture_rank(): the lecture's own date, then a recording ahead of
    # slides -- so the browser only has to take the last entry that fits.
    newest: dict[str, list[dict]] = {}
    for note in sorted(loaded, key=lecture_rank):
        if note.summary and note.kind != "quiz":
            newest.setdefault(note.course, []).append(
                {"w": note.week, "s": note.summary, "t": recording_tag(note)})
    parts.append("<script>window.LAST_NOTE=" + js_json(newest) + ";</script>")
    # The class list the live script recomputes "next class" from. It is the
    # same list next_up() was given, so the two renders cannot disagree -- and
    # baking it is what lets the page correct its own clock with no calendar
    # connector, which is the state it is in whenever the live pass fails.
    parts.append("<script>window.CLASS_EVENTS=" + js_json([
        {"s": e.start.isoformat(), "e": e.end.isoformat(),
         "summary": e.summary, "location": e.location or ""}
        for e in sorted((e for e in events if not e.all_day),
                        key=lambda e: e.start)
    ]) + ";</script>")
    parts.append(LIVE_JS)
    parts.append("</div>")

    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text("\n".join(parts))
    print(f"dashboard -> {OUT}")
    if "--open" in sys.argv:
        open_file(OUT)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
