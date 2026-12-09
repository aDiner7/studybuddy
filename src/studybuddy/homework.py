"""Assembling everything needed to start an assignment.

The draft itself is written by Claude Code in a session; this module gathers the
context so that step is fast and complete rather than a fishing expedition:
the prompt, the lecture material from the weeks leading up to the deadline,
the local deadline, and what the assignment is worth.
"""
from __future__ import annotations

import html
import re
from datetime import date, datetime, timedelta

DRAFT_HEADING = "## Draft"
# The exact line homework_prep leaves behind. A brief still carrying it has not
# been drafted, and uploading one would put an empty document in Drive under a
# title that claims otherwise.
DRAFT_PLACEHOLDER = "_Written in-session by Claude Code. Everything above is context._"

_TAG = re.compile(r"<[^>]+>")
_WS = re.compile(r"[ \t]+")
# Stripping inline tags leaves a space before punctuation ("1-10 ."), which is
# wrong in a prompt a human will read.
_SPACE_BEFORE_PUNCT = re.compile(r"\s+([,.;:!?)\]])")
_SPACE_AFTER_OPEN = re.compile(r"([(\[])\s+")


def _plain(html: str | None) -> str:
    if not html:
        return ""
    text = _TAG.sub(" ", html)
    text = (text.replace("&nbsp;", " ").replace("&amp;", "&")
                .replace("&lt;", "<").replace("&gt;", ">"))
    text = _WS.sub(" ", text)
    text = _SPACE_BEFORE_PUNCT.sub(r"\1", text)
    text = _SPACE_AFTER_OPEN.sub(r"\1", text)
    return text.strip()


def _local(due_iso: str) -> datetime:
    from .deadlines import CAMPUS
    return datetime.fromisoformat(due_iso.replace("Z", "+00:00")).astimezone(CAMPUS)


def relevant_material(
    by_week: dict[str, list[str]], due_iso: str | None, weeks_back: int = 2
) -> list[str]:
    """Staged lecture text from the weeks leading up to the deadline.

    Material posted AFTER the deadline is excluded -- it cannot be what the
    assignment is about. With no deadline, the most recent weeks are used.
    """
    weeks = sorted(w for w in by_week if w != "unknown")
    if not weeks:
        return []
    if due_iso:
        cutoff = _local(due_iso).date()
        eligible = [w for w in weeks if date.fromisoformat(w) <= cutoff]
    else:
        eligible = weeks
    chosen = eligible[-weeks_back:]
    return [name for week in chosen for name in by_week[week]]


def assignment_brief(
    assignment: dict,
    course_code: str,
    materials: list[str],
    lessons: str = "",
) -> str:
    """A markdown briefing that a session can start working from immediately."""
    due_iso = assignment.get("due_at")
    if due_iso:
        local = _local(due_iso)
        deadline = f"{local:%Y-%m-%d %H:%M} campus local ({local:%A})"
    else:
        deadline = "no due date set in Canvas"

    points = assignment.get("points_possible")
    worth = f"{points:g} points" if points is not None else "points not stated"
    prompt = _plain(assignment.get("description")) or "(no prompt text in Canvas)"

    material_lines = ["## Lecture material from the weeks before this deadline", ""]
    if materials:
        material_lines += [f"- `{name}`" for name in materials]
    else:
        material_lines += ["(none staged -- run `scripts/weekly_prep.py --fetch`)"]

    # The id alone was unreachable: checking a requirement against the source
    # meant finding the course by hand, which on a phone is enough friction to
    # skip. The draft is uploaded carrying this link, so the work and the page
    # it was graded against are one tap apart.
    #
    # Omitted entirely when Canvas gives no html_url -- some assignment shapes
    # have none, and a label with nothing after it reads as a broken page.
    url = assignment.get("html_url")
    source = [f"- **Canvas:** {url}"] if url else []

    # What Canvas will actually accept. Without this the draft is prose no
    # matter what was asked for, because nothing else in the brief says the
    # deliverable is a file -- and a spreadsheet assignment answered in
    # paragraphs scores zero however correct the arithmetic.
    accepts = expected_upload(assignment)
    if accepts:
        source.append(f"- **Hand in:** a file ({', '.join(sorted(accepts))})")
    if wants_spreadsheet(assignment):
        source.append("- **Deliverable: a spreadsheet.** Write it to "
                      "`<this file's name>.xlsx` beside this brief. Use live "
                      "formulas, not pasted values -- a sheet marked on method "
                      "scores nothing for the right number arrived at by hand.")
    elif (ext := wants_source(assignment)):
        name = expected_source_name(assignment, ext)
        if name:
            source.append(f"- **Source name:** {name}")
        source.append("- **Deliverable: a source file.** Write it to "
                      f"`<this file's name>.{ext}` beside this brief"
                      + (f"; it is handed in as `{name}`" if name else "")
                      + ". Then run `scripts/check_source.py <this file's "
                      "name>`: it syntax-checks the file and, when the "
                      "instructor's tests sit beside this brief as "
                      "`<this file's name>.tests.*`, runs them -- at most "
                      "three times for this assignment, counted on disk. "
                      "After the third failing run stop, and put the "
                      "output under Check these before submitting.")
    elif wants_latex(assignment, course_code):
        # Canvas can list tex without pdf. The PDF is still built, for
        # reading, but it is the source that gets handed in there.
        handed_in = ("the .tex itself is what Canvas takes here"
                     if accepts and "pdf" not in accepts
                     else "the PDF that is handed in")
        source.append("- **Deliverable: LaTeX.** This looks like mathematics. "
                      "Write the work as a complete document to "
                      "`<this file's name>.tex` beside this brief; the upload "
                      f"step compiles it to a PDF ({handed_in}). Keep "
                      "the Draft section below for the approach and the "
                      "check-list, not the maths -- the Doc flattens every "
                      "equation to text.")

    return "\n".join([
        f"# {course_code}: {assignment.get('name')}",
        "",
        f"- **Due:** {deadline}",
        f"- **Worth:** {worth}",
        f"- **Canvas id:** {assignment.get('id')}",
        *source,
        "",
        "## Assignment prompt",
        "",
        prompt,
        "",
        *material_lines,
        "",
        # Ari's own edits to the last draft, ABOVE the drafting space so they
        # are read before anything is written rather than after.
        *([lessons, ""] if lessons else []),
        "## Draft",
        "",
        "_Written in-session by Claude Code. Everything above is context._",
        "",
    ])


# ------------------------------------------------------- reading a brief back
#
# homework_prep writes the brief; a session fills in the Draft section; this
# reads the result back so it can be uploaded. The round trip is why the brief
# format is parsed rather than re-derived from Canvas: what Ari reviews and
# submits from must be the file that was actually drafted, not a fresh render
# that might differ from it.

_FIELD = re.compile(r"^- \*\*(?P<label>[^:*]+):\*\* (?P<value>.+)$", re.MULTILINE)


def draft_is_ready(brief: str) -> bool:
    """True when the Draft section holds real work rather than the placeholder.

    Absence of the heading counts as not ready: a malformed brief is not a
    drafted one, and uploading it would publish whatever the file happened to
    contain under a title claiming it was homework.
    """
    if DRAFT_HEADING not in brief:
        return False
    body = brief.split(DRAFT_HEADING, 1)[1]
    # The placeholder is context, not content. A session that writes the draft
    # BELOW it instead of replacing it has still drafted -- and the first real
    # draft to reach this code did exactly that, so the uploader skipped a
    # 100-point proposal due in two days while reporting "nothing drafted".
    return bool(body.replace(DRAFT_PLACEHOLDER, "").strip())


def brief_fields(brief: str) -> dict[str, str]:
    """The `- **Label:** value` block at the top of a brief, as a mapping.

    Only the header, above the first `## ` heading, and the first line per
    label. The assignment prompt below is the instructor's text, and a
    field planted there used to override the header (security review
    2026-09-11)."""
    header = re.split(r"(?m)^## ", brief, maxsplit=1)[0]
    fields: dict[str, str] = {}
    for m in _FIELD.finditer(header):
        fields.setdefault(m.group("label").strip(), m.group("value").strip())
    return fields


NEEDS_YOU_FIELD = "Needs you"


def needs_you(brief: str) -> str:
    """What a brief is waiting on Ari for, in his words -- or "" for nothing.

    Some assignments cannot be started by a session at all: a project proposal
    asking what HE wants to research, a reflection on which reading HE picked.
    The drafting session writes `- **Needs you:** pick a topic ...` into the
    header and stops. The dashboard then lists the item as waiting on him
    rather than leaving it invisible, which was what happened before: a
    100-point proposal with no draft had no Drive doc, so it had no row.

    Written by a session, never inferred from the prompt. "Propose" and
    "choose" appear in plenty of ordinary assignments, and a false positive
    would bury a draftable item behind a note telling Ari to act.
    """
    return brief_fields(brief).get(NEEDS_YOU_FIELD, "")


def brief_title(brief: str) -> str:
    """The `# COURSE: Assignment name` line, without the hash."""
    for line in brief.splitlines():
        if line.startswith("# "):
            return line[2:].strip()
    return ""


def draft_body(brief: str) -> str:
    """Everything from the Draft heading down -- the work and its caveats.

    Deliberately keeps `How I approached it` and `Check these before
    submitting`: those are what make this a draft to review rather than an
    answer to paste, and dropping them on the way to Drive would quietly remove
    the review step that decision #4 rests on.
    """
    if DRAFT_HEADING not in brief:
        return ""
    body = brief.split(DRAFT_HEADING, 1)[1].replace(DRAFT_PLACEHOLDER, "")
    return DRAFT_HEADING + body.rstrip() + "\n"


# ------------------------------------------------------- the draft as a Doc

_BOLD = re.compile(r"\*\*(.+?)\*\*")
_CODE = re.compile(r"`([^`]+)`")


def _inline(text: str) -> str:
    """Escape, then re-apply the two inline marks that matter in a draft."""
    from html import escape
    out = escape(text)
    out = _BOLD.sub(r"<b>\1</b>", out)
    # Monospace inline, since a variable name set in body text is ambiguous
    # exactly where an assignment is being marked on precision.
    out = _CODE.sub(r'<span style="font-family:monospace">\1</span>', out)
    return out


def draft_html(brief: str) -> str:
    """The drafted work as HTML that Drive converts into a styled Doc.

    Constrained by Google's HTML importer, not by a browser -- see note_doc.py,
    where the same limits were established by probing. The one that bites here
    is that `<pre>` does NOT survive: it arrives as an ordinary paragraph, so a
    fenced code block would lose every line break and indent. For a CS course
    that is the difference between submittable code and a paragraph of tokens.
    A one-cell table DOES survive, so fenced blocks become one, with `<br>` for
    line breaks and non-breaking spaces for indentation.
    """
    fields = brief_fields(brief)
    title = brief_title(brief) or "Draft"
    parts = [f"<h1>{_inline(title)}</h1>"]

    meta = []
    if fields.get("Canvas", "").startswith("https://"):
        from html import escape
        url = escape(fields["Canvas"], quote=True)
        # The link is FIRST and always present: the whole point of uploading is
        # that the work and the page it is graded against are one tap apart.
        meta.append(f'<a href="{url}">The assignment on Canvas</a>')
    if fields.get("Due"):
        meta.append(f'Due {_inline(fields["Due"])}')
    if fields.get("Worth"):
        meta.append(_inline(fields["Worth"]))
    if meta:
        parts.append(f'<p style="color:#5f6470">{" &middot; ".join(meta)}</p>')

    body = draft_body(brief)
    lines = body.split("\n")
    i, out, bullets = 0, [], []

    def flush_bullets() -> None:
        if bullets:
            out.append("<ul>" + "".join(f"<li>{_inline(b)}</li>" for b in bullets)
                       + "</ul>")
            bullets.clear()

    while i < len(lines):
        line = lines[i]
        if line.startswith("```"):
            flush_bullets()
            i += 1
            block = []
            while i < len(lines) and not lines[i].startswith("```"):
                # Only the INDENT becomes non-breaking spaces. Leading
                # whitespace collapses in HTML and indentation is meaning in
                # Python -- but converting interior spaces too would make the
                # code unsearchable and break copy-paste back into an editor,
                # which is the first thing Ari will do with it.
                raw = lines[i]
                indent = len(raw) - len(raw.lstrip(" "))
                block.append(" " * indent + raw[indent:])
                i += 1
            i += 1
            from html import escape
            cell = "<br>".join(escape(b) for b in block)
            out.append(
                '<table><tr><td style="background:#f7f7f5;border:1px solid '
                '#e0e1e4;padding:10px;font-family:monospace;font-size:10pt">'
                f"{cell}</td></tr></table>")
            continue
        stripped = line.strip()
        if stripped.startswith("### "):
            flush_bullets(); out.append(f"<h3>{_inline(stripped[4:])}</h3>")
        elif stripped.startswith("## "):
            flush_bullets(); out.append(f"<h2>{_inline(stripped[3:])}</h2>")
        elif stripped.startswith("- "):
            bullets.append(stripped[2:])
        elif not stripped:
            flush_bullets()
        else:
            flush_bullets(); out.append(f"<p>{_inline(stripped)}</p>")
        i += 1
    flush_bullets()

    parts.extend(out)
    return "<html><body>" + "".join(parts) + "</body></html>"


def brief_due(brief: str):
    """The deadline as a datetime, or None when Canvas has no date.

    The brief stores the deadline as display text -- `2026-09-09 18:45 campus
    local (Wednesday)` -- because that is what a person reads at the top of the
    file. The dashboard needs it as a value: to sort by, and to reformat into
    the same `Wed 09 Sep` the Due next list uses. Parsing the leading timestamp
    back is exact; the trailing words are decoration.
    """
    raw = brief_fields(brief).get("Due", "")
    try:
        return datetime.strptime(raw[:16], "%Y-%m-%d %H:%M")
    except ValueError:
        # "no due date set in Canvas", or any future wording. Undated is a real
        # state here, not an error -- four of Ari's five Canvas items have no
        # date at all.
        return None


PROMPT_TEXT_LIMIT = 1500


def prompt_text(assignment: dict, limit: int = PROMPT_TEXT_LIMIT) -> str:
    """The assignment as posted, in plain text, for a session that cannot
    reach Canvas: a cloud clone has no token and no staged brief, and the
    first one opened from the dashboard asked Ari to paste the prompt.

    Deadline and points first, then the description, cut at `limit` so the
    link it rides in stays a sane length.
    """
    due_iso = assignment.get("due_at")
    if due_iso:
        local = _local(due_iso)
        head = f"Due {local:%Y-%m-%d %H:%M} ({local:%A})"
    else:
        head = "No due date set"
    points = assignment.get("points_possible")
    if points is not None:
        head += f", worth {points:g} points"
    body = _plain(assignment.get("description")) or "(no prompt text in Canvas)"
    if len(body) > limit:
        body = body[:limit].rstrip() + " [...]"
    return f"{head}. {body}"


def draftable(assignment: dict) -> bool:
    """Whether there is anything here a draft could actually address.

    An assignment whose ONLY submission type is `external_tool` is completed
    inside a third-party LTI -- Roll Call attendance, a publisher's homework
    system -- and Canvas holds no prompt for it. All four of Ari's roll-call
    items return a zero-character description, so a brief staged from one
    contains no assignment, and the draft written against it is invention.
    They were also 4 of his 5 Canvas items, so this is most of the noise.

    Checked on the submission type rather than the name: "Roll Call Attendance"
    is one tool's label, and a publisher LTI would be just as undraftable under
    a different one.

    A MIXED assignment -- external_tool alongside online_upload, say -- stays
    draftable: something can be handed in, so there is work to prepare.

    CORRECTED 2026-09-02, the same day the first version shipped. That version
    skipped every external_tool assignment, on the reasoning that the work
    happens inside the LTI. It was tested against four Roll Call items and
    looked right. It is not: TURNITIN is an external_tool, and Turnitin is how
    essays are handed in. PHY-1021's "project proposal" -- 100 points, a
    568-character prompt listing five questions, due in two days -- was being
    silently dropped by it.

    The signal is the PROMPT, not the plumbing. Roll Call carries a
    zero-character description because there is genuinely nothing to do;
    Turnitin carries the real assignment text. So a tool-only assignment is
    skipped only when Canvas holds no prompt for it.
    """
    return not undraftable_reason(assignment)


def undraftable_reason(assignment: dict) -> str:
    """Why nothing is staged for this assignment, in words for the dashboard --
    or "" when it is draftable.

    The rule lives here and `draftable` reads it, so the reason shown under a
    deadline can never disagree with the skip that homework_prep applied.
    """
    types = assignment.get("submission_types") or []
    prompt = _plain(assignment.get("description"))
    if types == ["external_tool"] and not prompt and not _canvas_quiz(assignment):
        return "done inside an external tool, Canvas holds no prompt for it"
    # `not_graded` items are announcements and syllabus stubs wearing an
    # assignment's shape. Nothing is submitted and nothing is scored.
    if assignment.get("grading_type") == "not_graded":
        return "not graded, nothing to hand in"
    # Taken in Canvas, or handed in on paper or in person with nothing to
    # write to (alight, 2026-09-29: his agent parked every one of these).
    if _canvas_quiz(assignment):
        return "a quiz taken in Canvas"
    if types and set(types) <= {"on_paper", "none"} and not prompt:
        return "handed in on paper or in person, Canvas holds no prompt for it"
    return ""


# ------------------------------------------------- work that lives off Canvas
#
# Decision 2026-10-29 (off-Canvas homework): a publisher's homework, a
# Perusall reading or a quiz taken in Canvas has its questions where neither
# StudyBuddy nor the agent can go. Instead of dropping it, StudyBuddy stages a prep
# sheet the agent writes from the course's own material, and tells the
# student it is theirs to do, with a link to open it. Nobody signs in to the
# tool or answers inside it for the student (locked decision 1: no scraping).

# (fragment of the tool's host, the name a student knows it by, its class).
# `skip` is no work at all (attendance, a call, a video player); `handin` is
# a route for handing in what was written elsewhere, so a prompt there is an
# ordinary draft; `platform` is where the questions themselves live.
_TOOLS: tuple[tuple[str, str, str], ...] = (
    ("rollcall", "Roll Call", "skip"), ("attendance", "attendance", "skip"),
    ("zoom.us", "Zoom", "skip"), ("webex", "Webex", "skip"), ("teams.microsoft", "Teams", "skip"),
    ("kaltura", "Kaltura", "skip"), ("panopto", "Panopto", "skip"), ("yuja", "YuJa", "skip"),
    ("echo360", "Echo360", "skip"), ("youtube", "YouTube", "skip"),
    ("turnitin", "Turnitin", "handin"), ("gradescope", "Gradescope", "handin"),
    ("cengage", "MindTap", "platform"), ("aplia", "Aplia", "platform"),
    ("mheducation", "McGraw Hill Connect", "platform"), ("mcgraw", "McGraw Hill Connect", "platform"),
    ("aleks", "ALEKS", "platform"), ("macmillanlearning", "Achieve", "platform"),
    ("saplinglearning", "Sapling", "platform"), ("pearson", "Pearson MyLab", "platform"),
    ("mylab", "Pearson MyLab", "platform"), ("mastering", "Pearson Mastering", "platform"),
    ("wiley", "WileyPLUS", "platform"), ("webassign", "WebAssign", "platform"),
    ("perusall", "Perusall", "platform"), ("hypothes.is", "Hypothesis", "platform"),
    ("zybooks", "zyBooks", "platform"), ("knewton", "Knewton Alta", "platform"),
    ("hawkeslearning", "Hawkes", "platform"), ("edpuzzle", "Edpuzzle", "platform"),
    ("packback", "Packback", "platform"), ("tophat", "Top Hat", "platform"),
    ("labster", "Labster", "platform"), ("expertta", "Expert TA", "platform"),
    ("flip.com", "Flip", "platform"), ("flipgrid", "Flip", "platform"),
)
UNKNOWN_TOOL = "the course's tool"
# Canvas's New Quizzes reach the student as an LTI on Instructure's own host, yu.quiz-lti-iad-prod.instructure.com.
_NEW_QUIZZES = re.compile(r"(?:[a-z0-9-]+\.)?quiz-lti[a-z0-9-]*\.instructure\.com")
_FORM_LINK = re.compile(r"https?://(?:forms\.gle/|docs\.google\.com/forms/|forms\.office\.com/)[^\s\"'<>]*", re.I)


def _host(url: str) -> str:
    m = re.match(r"https?://([^/:?#]+)", url or "", re.I)
    return m.group(1).lower() if m else ""


def external_tool(assignment: dict) -> dict | None:
    """The external tool an assignment opens, or None when it opens none:
    {"host", "name", "class"}, read off `external_tool_tag_attributes.url`.
    A tool StudyBuddy does not know is a `platform` it calls "the course's tool"."""
    if "external_tool" not in (assignment.get("submission_types") or []):
        return None
    host = _host((assignment.get("external_tool_tag_attributes") or {}).get("url") or "")
    if _NEW_QUIZZES.fullmatch(host):
        return {"host": host, "name": "Canvas quiz", "class": "quiz"}
    for fragment, name, cls in _TOOLS:
        if fragment in host:
            return {"host": host, "name": name, "class": cls}
    return {"host": host, "name": UNKNOWN_TOOL, "class": "platform"}


def _canvas_quiz(assignment: dict) -> bool:
    """A quiz taken in Canvas: a classic one, or a New Quiz, which only looks like an external tool."""
    types = assignment.get("submission_types") or []
    tool = external_tool(assignment)
    return types == ["online_quiz"] or (types == ["external_tool"] and bool(tool) and tool["class"] == "quiz")


def prep_reason(assignment: dict) -> str:
    """Why this assignment is staged as a prep sheet rather than a draft, in
    words for the brief, or "" when it is not one.

    Two shapes: a platform tool is the only way in (its questions are on the
    platform, whatever Canvas's description says), or a quiz is taken in
    Canvas. Either needs points to be worth the agent's night.
    """
    types = assignment.get("submission_types") or []
    if assignment.get("grading_type") == "not_graded" or not assignment.get("points_possible"):
        return ""
    tool = external_tool(assignment)
    if types == ["external_tool"] and tool and tool["class"] == "platform":
        return f"its questions are in {tool['name']}"
    if _canvas_quiz(assignment):
        return "it is a quiz the student takes in Canvas"
    return ""


def only_you(assignment: dict) -> list[dict]:
    """What only the student can do for this assignment: [{"why", "what",
    "open", "url"}], or []. `open` labels the link and `url` is where it
    goes. A tool's own address is never the link: an LTI launches from the
    Canvas page, which is what signs the student in to it."""
    page = assignment.get("html_url")
    types = assignment.get("submission_types") or []
    tool = external_tool(assignment)
    out: list[dict] = []
    if tool and tool["class"] == "platform" and types == ["external_tool"]:
        named = tool["name"] != UNKNOWN_TOOL
        out.append({"why": "sign_in", "what": f"Do it in {tool['name']}: the set itself lives there, not on Canvas.",
                    "open": f"Open in {tool['name']}" if named else "Open it", "url": page})
    if _canvas_quiz(assignment):
        out.append({"why": "in_canvas_quiz", "what": "Take the quiz in Canvas.", "open": "Open the quiz", "url": page})
    # The description is HTML: a link's &amp; is one &, and a link in running text loses the stop after it.
    body = html.unescape(assignment.get("description") or "")
    for url in list(dict.fromkeys(m.group(0).rstrip(".,;:)") for m in _FORM_LINK.finditer(body)))[:3]:
        out.append({"why": "submit_form", "what": "Fill in and send the form it links.", "open": "Open the form",
                    "url": url})
    return out


def grading_context(assignment: dict) -> dict:
    """What the grade turns on, from the assignment itself: its rubric (each
    criterion with its points and its ratings' labels), the attempts allowed
    and when it locks. A key with nothing to say is left out."""
    out: dict = {}
    rubric = []
    for c in assignment.get("rubric") or []:
        if not isinstance(c, dict):
            continue
        ratings = [{"label": (r.get("description") or "").strip()[:200], "points": r.get("points")}
                   for r in c.get("ratings") or [] if isinstance(r, dict)]
        rubric.append({k: v for k, v in {
            "criterion": (c.get("description") or "").strip()[:300],
            "detail": _plain(c.get("long_description"))[:1000],
            "points": c.get("points"), "ratings": ratings[:8]}.items() if v not in (None, "", [])})
    if rubric:
        out["rubric"] = rubric[:30]
    attempts = assignment.get("allowed_attempts")
    if isinstance(attempts, int) and attempts > 0:      # -1 is unlimited: nothing to say
        out["attempts"] = attempts
    if assignment.get("lock_at"):
        out["locks_at"] = assignment["lock_at"]
    return out


# Extensions that mean "hand in a spreadsheet". Canvas states these per
# assignment in `allowed_extensions`, so the deliverable is read off the
# assignment rather than guessed from words in the prompt -- "use Excel to
# check your answer" is not a spreadsheet submission.
SPREADSHEET_EXTENSIONS = {"xlsx", "xls", "xlsm", "csv"}


def expected_upload(assignment: dict) -> list[str]:
    """The file extensions Canvas will accept, lowercased, or []."""
    if "online_upload" not in (assignment.get("submission_types") or []):
        return []
    return [str(e).lower().lstrip(".")
            for e in (assignment.get("allowed_extensions") or [])]


def wants_spreadsheet(assignment: dict) -> bool:
    """Whether this assignment is handed in as a spreadsheet.

    Exact, not inferred: Canvas states the accepted extensions, so there is no
    need to keyword-match a prompt. That matters because "open the Excel file
    on the course page and read off row 12" mentions Excel and is answered in
    prose, while a spreadsheet assignment may never say the word at all.

    An upload assignment with NO extension list accepts anything, which is not
    evidence of a spreadsheet -- so it is not treated as one.
    """
    return bool(SPREADSHEET_EXTENSIONS & set(expected_upload(assignment)))


# Decision 2026-09-07: code is a file beside the brief, not a monospace box
# in a Doc. Read off `allowed_extensions` like the spreadsheet case.
SOURCE_EXTENSIONS = ("py", "java", "c", "cpp", "js", "ts", "go", "rs", "rb",
                     "cs", "kt", "swift")


def wants_source(assignment: dict) -> str:
    """The source extension this assignment is handed in as, or "".

    The FIRST accepted extension that is code, in Canvas's order, so an
    instructor listing `java, py` gets Java. A spreadsheet extension wins
    over a source one in the brief; see assignment_brief.
    """
    for ext in expected_upload(assignment):
        if ext in SOURCE_EXTENSIONS:
            return ext
    return ""


def expected_source_name(assignment: dict, ext: str) -> str:
    """`hw1.py` when the prompt names the file, else "".

    The file is written as `<stem>.<ext>` beside the brief regardless, so
    two assignments asking for `main.py` cannot collide in one drafts
    directory; this name is what it is uploaded and handed in as.
    """
    prompt = _plain(assignment.get("description"))
    # Not preceded by `/` or `.`: a path in a URL is the starter, not the
    # deliverable, and `Node.js` is a runtime. A purely numeric stem is a
    # question number ("1.c").
    for found in re.finditer(r"(?<![/.\w])([\w\-]+)\." + re.escape(ext) + r"\b",
                             prompt):
        stem = found.group(1)
        if stem.isdigit() or f"{stem}.{ext}".lower() in _NOT_FILES:
            continue
        return f"{stem}.{ext}"
    return ""


# Things that look like a file and are a technology.
_NOT_FILES = {"node.js", "vue.js", "react.js", "express.js", "three.js",
              "next.js", "d3.js", "p5.js"}


_TEST_NAME = re.compile(
    r"(^test_.*\.py$|_test\.py$|Test\.java$|\.test\.js$|_test\.go$)", re.I)


def is_test_file(filename: str) -> bool:
    """Whether an attached Canvas file is the instructor's tests.

    By the conventional names, since Canvas marks nothing: pytest's two,
    JUnit's, Jest's and Go's. Downloaded beside the brief so the runner
    can find it; only the Python one is run.
    """
    return bool(_TEST_NAME.search(str(filename or "")))


# Decision 2026-09-07: work that carries mathematics is drafted as LaTeX and
# compiled to PDF, because Drive's HTML importer flattens every equation to
# text. Per assignment, not per course: an economics problem set is maths and
# a physics project proposal is prose.
QUANTITATIVE_PREFIXES = {"MAT", "MATH", "PHY", "PHYS", "STA", "STAT", "CHE", "CHEM"}
PDF_EXTENSIONS = {"pdf", "tex"}
# Verbs a problem set uses and an essay does not, plus symbols that appear
# in equations and nowhere in prose. `=` and `$` are deliberately absent:
# a price and a URL's query string carry them. Word-bounded so "resolve"
# and "computer" do not match.
_MATH_WORDS = re.compile(
    r"\b(solve|compute|calculate|derive|prove|evaluate|integrate|"
    r"differentiate|simplify|problem set|equation|theorem|integral|"
    r"derivative|matrix|vector|probability)\b", re.IGNORECASE)
_MATH_SYMBOLS = re.compile(r"[\^∫√∑π≤≥±×÷]|\\\(")


def wants_latex(assignment: dict, course_code: str) -> bool:
    """Whether this assignment should be drafted as LaTeX.

    Two conditions. The submission must be an upload that lists pdf or tex,
    or lists nothing and so accepts anything; tex without pdf means the
    source is what Canvas takes, and the brief says so. A text box never
    qualifies, since neither can be pasted into one. Then the work must look like mathematics -- the course code is a
    quantitative subject, or the prompt asks to solve, compute, derive or
    prove, or carries equation symbols.

    The result is a hint in the brief, not a gate. The drafting session may
    still write a `.tex` for an assignment this misses, and the upload step
    compiles whatever `.tex` it finds.
    """
    if "online_upload" not in (assignment.get("submission_types") or []):
        return False
    accepts = set(expected_upload(assignment))
    if accepts and not (accepts & PDF_EXTENSIONS):
        return False
    prefix = course_code.split("-", 1)[0].upper()
    if prefix in QUANTITATIVE_PREFIXES:
        return True
    prompt = _plain(assignment.get("description"))
    return bool(_MATH_WORDS.search(prompt) or _MATH_SYMBOLS.search(prompt))


# Canvas embeds an attached file as a link in the assignment's own HTML rather
# than exposing an attachments list on the assignment. Both shapes appear:
# a relative /courses/<id>/files/<file_id>/download and an absolute URL to the
# same. The file id is the only stable part -- the query string carries a
# short-lived verifier that is useless a few minutes later.
_FILE_LINK = re.compile(r"/files/(\d+)")


def attachment_file_ids(assignment: dict) -> list[str]:
    """Canvas file ids linked from the assignment prompt, in order, deduped.

    This is how a template workbook reaches the student: the instructor writes
    "fill in the attached spreadsheet" and links it. There is no attachments
    field on the assignment to read instead.
    """
    seen: list[str] = []
    for found in _FILE_LINK.finditer(assignment.get("description") or ""):
        if found.group(1) not in seen:
            seen.append(found.group(1))
    return seen


SPREADSHEET_SUFFIXES = (".xlsx", ".xlsm", ".xls", ".csv")


def is_spreadsheet(filename: str) -> bool:
    """Whether a Canvas file is one this tool can fill.

    `.xls` is matched so it can be REFUSED with an explanation -- it is the old
    binary format, not a zip, and workbook.fill cannot touch it. Silently
    ignoring it would look like the attachment was never found.
    """
    return str(filename or "").lower().endswith(SPREADSHEET_SUFFIXES)
