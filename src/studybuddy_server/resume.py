"""The student's resume (plan 2026-10-01, slice 3). One is kept. StudyBuddy finds
the lines that make a claim (a date, a figure) by pattern, and none of them
is confirmed until the student ticks it: a tailored resume may later state
only what is ticked here or added beside it (decision 2026-10-01, a resume
states only what the student confirmed).

The checklist is pass or fail a line. Two lines StudyBuddy counts itself; five
the student's own agent answers when it writes the critique (decision
2026-10-01, the student's agent answers the resume checklist and the fit).
Nothing here writes for the student.
"""
from __future__ import annotations

import bisect
import hashlib
import html
import io
import json
import re
import unicodedata
import uuid
from datetime import datetime
from html import escape as esc
from typing import Any

import pypdf
from sqlalchemy import Engine, text

from studybuddy_server import careers, naming, resume_tex, scorer, upload
from studybuddy_server.db import student_scope

MAX_BYTES = 1_500_000      # under the site's own two-megabyte ceiling on a body
MIN_WORDS, MAX_CHARS = 60, 30_000
# A resume set in LaTeX (2026-10-01, Ari's own): its fonts carry no space glyph and it kerns inside words by
# up to 0.13 em (small capitals' "Aw"), which the reader's usual rule takes for spaces ("Educa tion", "Y eshiva"). A resume
# is read with a wider one, under LaTeX's narrowest word space (about 0.22 em). Resumes only: on a lecture's
# maths the wider rule joined words that belong apart.
SPACE_WIDTH = 300.0         # a gap of 0.14 em or more is a space
# The same fonts say nothing of which letters their glyphs are, so a ligature or a dash arrives as its code
# in LaTeX's T1 encoding (the bullet, in TS1). Python reads three of those codes as line breaks.
_TEX = str.maketrans({0x1b: "ff", 0x1c: "fi", 0x1d: "fl", 0x1e: "ffi", 0x1f: "ffl", 0x10: "\u201c", 0x11: "\u201d",
                      0x15: "\u2013", 0x16: "\u2014", 0x88: "\u2022"})


MAX_EDITS, EDIT_CHARS, WHY_CHARS, FILL_CHARS = 12, 600, 300, 120
# A blank in a proposed line: what only the student knows, named in square brackets ("[how many matches]").
BLANK = re.compile(r"\[([^\[\]\n]{1,80})\]")


class Refused(ValueError):
    """Edits StudyBuddy will not keep; the message says which and why, for the agent to correct."""


def _flat(words: str) -> str:
    return " ".join(words.split())


def filled(edit: dict) -> str:
    """The proposed line with the student's words in its blanks, in order. A blank with no word keeps its brackets."""
    fills = iter(edit.get("fills") or [])
    return BLANK.sub(lambda m: next(fills, "") or m.group(), edit["now"])


def propose(c: Any, sid: uuid.UUID, digest: str, edits: list[dict]) -> None:
    """Keep the agent's edits on the resume they were written about, inside the
    student's scope. Each `was` is one whole line of the resume, or a few
    that follow one another (a bullet the PDF wrapped), and no line twice:
    a scrap of a line would stand for anything. Each `now` states no figure
    and no name the resume lacks, outside a blank: what only the student
    knows is theirs to fill in (decision items 2 and 6). The same edits
    again change nothing: the student's answers stay. Other edits replace
    them, and a rewrite staged from the old answers goes. Raises Refused,
    or LookupError when the resume is no longer the one the critique was
    staged for."""
    row = c.execute(text("SELECT text, edits, extras FROM resumes WHERE student_id = :s AND content_hash = :h FOR UPDATE"),
                    {"s": sid, "h": digest}).first()
    if row is None:
        raise LookupError("the resume changed")
    lines = [_flat(line) for line in row.text.splitlines() if line.strip()]
    whole = {" ".join([_line(lines[i]), *lines[i + 1:j]]) for i in range(len(lines)) for j in range(i + 1, min(i + 5, len(lines)) + 1)}
    missing = [e["was"] for e in edits if _line(e["was"]) not in whole]
    if missing:
        raise Refused("These are not lines of the resume: " + "; ".join(f'"{m}"' for m in missing) + ". Copy `was` exactly "
                      "as the resume has it in the brief: one whole line, or lines that follow one another.")
    seen = [_line(e["was"]) for e in edits]
    twice = sorted({e["was"] for e in edits if seen.count(_line(e["was"])) > 1})
    if twice:
        raise Refused("These lines are edited twice: " + "; ".join(f'"{t}"' for t in twice) + ". One edit a line.")
    have = row.text + "\n" + "\n".join(row.extras or [])
    new = [w for e in edits for w in _invented(e["now"], have)]
    if new:
        raise Refused("These are not on the resume: " + ", ".join(dict.fromkeys(new)) + ". Put what only the student knows "
                      "in square brackets in `now` (\"[which tool]\", \"[how many]\") and they fill it in.")
    words = [(e["was"], e["now"], e["why"]) for e in edits]
    if row.edits is not None and [(e["was"], e["now"], e["why"]) for e in row.edits] == words:
        return
    c.execute(text("UPDATE resumes SET edits = CAST(:e AS jsonb) WHERE student_id = :s"),
              {"s": sid, "e": json.dumps([{"was": w, "now": n, "why": y, "take": None, "fills": []} for w, n, y in words])})
    stage_rewrite(c, sid)                                 # none is taken now: a rewrite not yet written goes


def _invented(now: str, have: str) -> list[str]:
    """The figures and names in a proposed line, outside its blanks, that the resume and the added lines lack."""
    words = BLANK.sub(" ", _line(now))
    known = careers._names(have) | careers._PLAIN
    out = [f for f in dict.fromkeys(m.group() for m in careers._NUMBER.finditer(words))
           if f.replace(",", "").lower() not in careers._figures(have)]
    first = True
    for m in careers._WORD.finditer(words):
        word, opens, first = m.group(), first, False
        after = words[m.end():].lstrip()
        # A line's first word is a verb ("Built a model") unless a name's company follows it ("Excel, Python").
        if opens and after and not (after[0].isupper() or after[0] in ",|—–-/&("):
            continue
        if word[0].isupper() and word.lower().strip(".'-") not in known:
            out.append(word)
    return out


REWRITE_FORMAT = (
    "Write this student's resume out again with the changes they chose, in Markdown, and hand it in with "
    "submit_draft as a document (kind doc). " + resume_tex.LAYOUT + " Start from `resume` and "
    "keep everything in it that `edits` does not change. For each entry of `edits`, the line `was` becomes exactly "
    "`now`, whole and on one line (a role's or a school's on its `### ` line); an empty `now` removes the line. "
    "Work each line of `extras` in where it belongs; the student says they "
    "are true. State no date, figure, employer, title, school or skill that is not in `resume`, `edits` or `extras`: "
    "StudyBuddy refuses a resume that does and names it. In notes_to_student, say what you "
    "changed.")


KEPT = 0.6              # the share of the resume's own longer words a rewrite must still carry


def _long(words: str) -> set[str]:
    return {w.lower() for w in re.findall(r"[A-Za-z]{4,}", words)}


def _line(words: str) -> str:
    """A line as it is compared: without its bullet or heading mark, its spacing or its bold."""
    # A role is written "What, where | when" in the rewrite and "What, where, when" on many a resume: the same line.
    return _flat(re.sub(r"\s*\|\s*", ", ", re.sub(r"^\s*(?:#{1,6}|[-*•])\s+", "", words).replace("**", "")))


def stage_rewrite(c: Any, sid: uuid.UUID) -> None:
    """One item for the student's agent: their resume with the edits taken,
    inside their scope. Staged when at least one edit is taken, afresh when
    the answers or the added lines change; one not yet written is replaced,
    one written is the student's and stays."""
    row = c.execute(text("SELECT text, content_hash, edits, extras FROM resumes WHERE student_id = :s"), {"s": sid}).first()
    taken = [{"was": e["was"], "now": filled(e)} for e in (row.edits or []) if e.get("take") is True] if row else []
    source = hashlib.sha256(json.dumps([row.content_hash, taken, row.extras], sort_keys=True).encode()).hexdigest() if taken else ""
    c.execute(text("DELETE FROM work_items w WHERE w.student_id = :s AND w.kind = 'resume_rewrite' AND w.source_hash <> :h "
                   "AND NOT EXISTS (SELECT 1 FROM submissions x WHERE x.item_id = w.id)"), {"s": sid, "h": source})
    if not taken:
        return
    c.execute(text(
        "INSERT INTO work_items (student_id, kind, source_hash, title, brief) "
        "SELECT :s, 'resume_rewrite', :h, 'Your resume, with the edits you took', CAST(:b AS jsonb) "
        "WHERE (SELECT careers_on FROM preferences WHERE student_id = :s) "
        "ON CONFLICT (student_id, kind, source_hash) DO NOTHING"),
        {"s": sid, "h": source, "b": json.dumps({"careers": True, "of": row.content_hash, "resume": row.text, "edits": taken,
                                                 "extras": row.extras, "format": REWRITE_FORMAT,
                                                 "layout": resume_tex.NAME})})


def check_rewrite(c: Any, sid: uuid.UUID, edits: list[dict], draft: str, layout: bool = True) -> None:
    """Refuse a rewritten resume that leaves out an edit the student took,
    keeps a line they changed or removed, or states what they never did.
    Raises careers.Unconfirmed, naming what it found. `layout` is whether
    its brief asked for the Markdown the LaTeX template sets: one staged
    before that (2026-11-23) asked for free Markdown and is read as it was."""
    lines = "\n".join(_line(raw) for raw in draft.splitlines())
    left, kept = [], []
    for e in edits:
        was, now = _line(e["was"]), _line(e["now"])
        if now and now not in lines:
            left.append(f'an edit the student took is missing: "{e["now"]}"')
        if was != now and was in (lines.replace(now, "") if now else lines):
            kept.append(f'the resume still has a line the student changed: "{e["was"]}"')
    if left or kept:
        raise careers.Unconfirmed(left + kept)
    # The rest of the resume stays: a rewrite is the student's resume, not a summary of it.
    body = c.execute(text("SELECT text FROM resumes WHERE student_id = :s"), {"s": sid}).scalar() or ""
    gone = {w for e in edits for w in _long(e["was"])}
    theirs = _long(body) - gone
    if theirs and len(theirs & _long(draft)) < KEPT * len(theirs):
        raise careers.Unconfirmed(["this leaves out most of the resume: keep every line `edits` does not change"])
    careers.check_facts(c, sid, None, None, draft, also=[e["now"] for e in edits], whole=True, layout=layout)


def choose(engine: Engine, sid: uuid.UUID, digest: str, form: Any) -> str:
    """The student's answer to every edit, from the page's one form: "1"
    saved, "fill" saved with an edit left undecided because a blank of it was
    empty, "0" not saved because the page was of another resume. The form is
    the whole answer: an edit it does not mention is not decided."""
    with student_scope(engine, sid) as c:
        edits = c.execute(text("SELECT edits FROM resumes WHERE student_id = :s AND content_hash = :h FOR UPDATE"),
                          {"s": sid, "h": digest}).scalar()
        if not edits:
            return "0"
        said = "1"
        for i, e in enumerate(edits):
            blanks = BLANK.findall(e["now"])
            e["fills"] = [_flat(str(form.get(f"fill{i}_{j}") or "").replace("\x00", ""))[:FILL_CHARS] for j in range(len(blanks))]
            take = {"yes": True, "no": False}.get(str(form.get(f"take{i}") or ""))
            if take and not all(e["fills"]):
                take, said = None, "fill"
            e["take"] = take
        c.execute(text("UPDATE resumes SET edits = CAST(:e AS jsonb) WHERE student_id = :s"), {"s": sid, "e": json.dumps(edits)})
        stage_rewrite(c, sid)
    return said


UNREAD_SHOWN = 20
READ_PAGES, READ_WORDS = 2, 3000        # a resume, and no more: aligning words is quadratic in the worst case
_WORD = re.compile(r"\w+")
# Joined letters a PDF can carry for two or three of its own (U+FB00-FB06): read as theirs, and named apart.
_JOINED = str.maketrans({0xfb00: "ff", 0xfb01: "fi", 0xfb02: "fl", 0xfb03: "ffi", 0xfb04: "ffl", 0xfb05: "st", 0xfb06: "st"})
_TAG = re.compile(r"<[^>]*>")


def _words(text_: str) -> list[str]:
    """What a search of the page matches on: its words, in lower case. A mark, a space or a line the PDF broke
    is no difference; a letter missing, or a word the PDF split, is."""
    return _WORD.findall(unicodedata.normalize("NFC", text_).lower())


_BLOCK = re.compile(r"</?(?:p|li|h[1-6]|pre|tr|td|th|br|ul|ol|blockquote|table|div|hr)\b[^>]*>")


def _printed(markdown: str, tex: bool) -> list[str]:
    """The agent's Markdown as the PDF prints it, a line or block a time. StudyBuddy's LaTeX sets each line with every
    character as itself, bold aside; its Markdown layout renders the whole document (a reference link is its
    words and its definition nothing, a fence's language is not printed), so the blocks are read from that
    render, an entity as its character and a tag as nothing (Codex, 2026-10-19)."""
    if tex:
        # The template's own rows and its own reading of a row's words (Codex, 2026-11-23: no second parse),
        # a character the page cannot show kept as itself, so the line that has one is named.
        return [_flat(", ".join(shown for part in said for shown in resume_tex.printed(part, raw=True).split("|")
                                if shown.strip()))
                for _, *said in resume_tex.rows(markdown, raw=True)]
    from studybuddy_server import documents                    # documents is the layout's own: one renderer, one reading
    shown = _BLOCK.sub("\n", documents.to_html(documents.Doc("", markdown), heading=False))
    return [_flat(html.unescape(_TAG.sub(" ", block))) for block in shown.split("\n")]


def _found(lines: list[list[str]], read: list[str]) -> set[int]:
    """Which lines `read` carries, each as its words unbroken and all in order, as many as can be: the best
    chain of places, one a line, each after the one before, weighed by words found (Codex, 2026-10-19: a first
    long run must not cost the lines after it). Text between lines is passed over."""
    at: dict[str, list[int]] = {}
    for i, w in enumerate(read):
        at.setdefault(w, []).append(i)
    # The frontier: the best chain ending at or before each of `ends`, ends rising and weights strictly rising.
    ends, best = [0], [(0, None)]
    for n, words in enumerate(lines):
        places, new = at.get(words[0], []), []
        # Every place is considered (Codex, 2026-10-20: a capped list dropped the one the best chain needed), but
        # within one step of the frontier the earliest place that matches is as heavy as any later one and ends
        # sooner, so it alone can be part of a best chain. Lines x steps is the cost: READ_PAGES holds it to a
        # few hundred lines (3,000 one-word lines, sixty pages, took 1.8 s; a full two pages is far under that).
        for i, start in enumerate(ends):
            stop = ends[i + 1] if i + 1 < len(ends) else len(read) + 1
            j = bisect.bisect_left(places, start)
            while j < len(places) and places[j] < stop:
                s = places[j]
                if read[s:s + len(words)] == words:
                    new.append((s + len(words), best[i][0] + len(words), (n, best[i][1])))
                    break
                j += 1
        for e, weight, chain in new:                     # after the line is placed: it is placed once
            k = bisect.bisect_right(ends, e) - 1
            if best[k][0] >= weight:
                continue
            if ends[k] != e:
                k += 1
                ends.insert(k, e)
                best.insert(k, (weight, chain))
            else:
                best[k] = (weight, chain)
            while k + 1 < len(ends) and best[k + 1][0] <= weight:
                del ends[k + 1], best[k + 1]
    found, chain = set(), best[-1][1]
    while chain is not None:
        found.add(chain[0])
        chain = chain[1]
    return found


def read_back(pdf: bytes, markdown: str, tex: bool = False) -> tuple[int, dict | None]:
    """(pages, what reads back) for a resume StudyBuddy set (T6, 2026-10-19): its
    text read out as plain text, as an employer's system reads it, must
    carry every line of `markdown`, in order. The words of both are aligned
    line by line, each unbroken and in order (`_found`), so text the PDF has
    that the Markdown lacks (StudyBuddy's line under the title) is passed over and
    a line written twice is each its own. `unread` names each line not all of whose words were
    found, as it prints; `ligatures` is whether the PDF prints joined letters
    ("ﬃ" for "ffi"), which a search for the word may not match. `tex` is for
    Markdown StudyBuddy set in LaTeX, which prints it as written. Past
    READ_PAGES pages or READ_WORDS words it is not a resume, and nothing is
    read back: None, said as nothing."""
    reader = pypdf.PdfReader(io.BytesIO(pdf))
    if len(reader.pages) > READ_PAGES or len(markdown.split()) > READ_WORDS:
        return len(reader.pages), None
    got = "\n".join(p.extract_text() or "" for p in reader.pages)        # a page's last word is not the next one's first
    joined = got != got.translate(_JOINED)
    lines = [(shown, words) for shown in _printed(markdown, tex) if (words := _words(shown))]
    read = _words(got.translate(_JOINED))
    if max(sum(len(words) for _, words in lines), len(read)) > READ_WORDS:
        return len(reader.pages), None
    found = _found([words for _, words in lines], read)
    unread = [shown for n, (shown, _) in enumerate(lines) if n not in found]
    return len(reader.pages), {"unread": unread[:UNREAD_SHOWN], "ligatures": joined}


def read_back_said(ats: dict | None, word_file: str = "") -> str:
    """What the page says of a resume PDF's read-back: the lines StudyBuddy's text check did not find, and joined
    letters, or that it found every line; nothing for a PDF never read back (one made before T6, or one that
    did not compile)."""
    if isinstance(ats, list):                            # the first shape stored: the lines alone
        ats = {"unread": ats, "ligatures": False}
    if not isinstance(ats, dict):
        return ""
    instead = f", or upload <a href='{esc(word_file, quote=True)}'>the Word file</a> instead" if word_file else ""
    said = []
    if ats.get("unread"):
        said.append("An employer's system may not read these lines of the PDF as written: "
                    + "; ".join(f"\u201c{esc(str(line))}\u201d" for line in ats["unread"])
                    + f". Open the PDF and check them before you upload it{instead}.")
    if ats.get("ligatures"):
        said.append("This PDF prints joined letters (\u201cﬁ\u201d for \u201cfi\u201d) that an employer's system "
                    f"may misread, so a search for a word such as \u201coffice\u201d may miss it{instead if not ats.get('unread') else ''}.")
    if said:
        return "".join(f"<br><span class=carwhy>{line}</span>" for line in said)
    return "<br><span class=dim>StudyBuddy's text check found every line of your resume in this PDF.</span>"


def tex(body: str) -> str:
    """`body` with LaTeX's ligature, dash, quote and bullet codes spelled as what they print."""
    return body.translate(_TEX)
PAGE_WORDS = careers.PAGE_WORDS
MAX_CLAIMS, CLAIM_CHARS = 80, 300
HEAD_LINES = 5             # how far down a resume its head (name, address, contact) can run
MAX_EXTRAS, EXTRA_CHARS = 20, 200

_EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
_PHONE = re.compile(r"(?:\+?1[\s.-]?)?\(?\d{3}\)?[\s.-]?\d{3}[\s.-]?\d{4}\b")
# For taking out of a posting before an agent reads it, wider than for finding (in-house review, 2026-10-01):
# an address broken across a line, and a site on any common ending. The ending is matched in lower case, so
# ASP.NET and Node.js are still skills.
_EMAIL_OUT = re.compile(r"[\w.+-]+@(?:\s*[\w-]+(?:\.[\w-]+)+)?")
_LINK_OUT = re.compile(
    r"(?:https?://|www\.)\S+|\b[\w-]+(?:\.[\w-]+)*\.(?:com|edu|org|net|io|me|dev|co|ai|xyz|app|tech|info|page|site|link|"
    r"us|uk|ca|il|de|fr|in|gg|ly|so|to)\b(?:/[^\s|,;]*)?")
_BULLET = re.compile(r"^\s*(?:[-•*–·▪◦]|\d+[.)])\s+")

SAID = {"ok": "Saved.", "short": "That file is too short to be a resume.", "long": "That file is too long to be a resume.",
        "kind": "StudyBuddy takes a resume as a PDF, a Word file or plain text.", "big": "That file is too large.",
        "slow": "That file took too long to read. Try again, or save it as a PDF.",
        # Said on the return, which also opens the set-up on it (plan careers-this-week, P5; Codex).
        "none": "Choose a file first.", "removed": "Removed."}
# (when it passes, what to do when it does not), in the page's order.
ITEMS = {
    "contact": ("An email or a phone number is on it", "put an email or a phone number on it"),
    "length": ("It fits a page", "cut it to a page"),
    "dated_roles": ("Every role has its dates", "give every role its dates"),
    "quantified_bullets": ("Most bullets carry a number", "put a number in more of your bullets"),
    "education_dated": ("Education shows when you graduate", "say when you graduate"),
    "skills_section": ("There is a skills section", "add a skills section"),
    "action_verbs": ("Bullets open with a verb", "open each bullet with a verb"),
}


def _contact(line: str) -> bool:
    return bool(_EMAIL.search(line) or _PHONE.search(line))


def claims(body: str) -> list[str]:
    """The lines that state something checkable: a year, a date, a figure.
    A contact line claims nothing, and neither does the head of the resume:
    who the student is and where they live. The head ends at the first blank
    line or the first heading (a line in capitals) within HEAD_LINES of the
    top; with neither there, nothing is skipped, since a claim wrongly
    offered can be left unticked and one wrongly skipped cannot be ticked.
    Each once, in the resume's order."""
    lines = body.splitlines()
    out: list[str] = []
    for raw in lines[head_end(lines):]:
        line = _BULLET.sub("", raw).strip()[:CLAIM_CHARS]
        if line and any(ch.isdigit() for ch in line) and not _contact(line) and line not in out:
            out.append(line)
            if len(out) == MAX_CLAIMS:
                break
    return out


def head_end(lines: list[str]) -> int:
    """Where the head of a resume (name, address, contact) ends: its first blank line or first heading, a line
    in capitals, within HEAD_LINES of the top; 0 when neither is there."""
    return next((i for i, line in enumerate(lines[:HEAD_LINES + 1])
                 if not line.strip() or (line.strip().isupper() and not any(ch.isdigit() for ch in line))), 0)


def take(engine: Engine, sid: uuid.UUID, filename: str, data: bytes) -> str:
    """Read the file and keep it as the student's one resume: "ok", or why
    not (a key of SAID). A line already ticked stays ticked if the new
    resume still carries it; the same words again keep their checklist."""
    if len(data) > MAX_BYTES:
        return "big"
    try:
        body, _ = upload.read(filename or "resume", data, space_width=SPACE_WIDTH)
        body = tex(body)
    except upload.Refused as exc:
        return {"big": "big", "slow": "slow", "wait": "slow"}.get(exc.code, "kind")
    if len(body.split()) < MIN_WORDS:
        return "short"
    if len(body) > MAX_CHARS:
        return "long"
    found, digest = claims(body), hashlib.sha256(body.encode()).hexdigest()
    with student_scope(engine, sid) as c:
        # The row before the Careers lock unstage takes, as confirm has them (T7 hand-over, Codex pass 2 on PR 283),
        # and the ticks read under it, so a confirm racing this upload is never written back over.
        was = c.execute(text("SELECT confirmed, content_hash FROM resumes WHERE student_id = :s FOR UPDATE"),
                        {"s": sid}).first()
        ticked = was.confirmed if was is not None else []
        if was is not None and was.content_hash != digest:
            careers.unstage(c, sid, critique=True)        # what was staged was written about the old resume
            # A critique asked for again keeps what was written for it, so unstage leaves it; of the old words,
            # nobody can answer it now. Back to written, or it would be offered every night.
            c.execute(text("UPDATE work_items w SET status = 'done', claimed_until = NULL WHERE w.student_id = :s "
                           "AND w.kind = 'resume_critique' AND w.status IN ('queued', 'claimed') "
                           "AND EXISTS (SELECT 1 FROM submissions x WHERE x.item_id = w.id)"), {"s": sid})
        c.execute(text(
            "INSERT INTO resumes (student_id, filename, text, content_hash, claims, confirmed) "
            "VALUES (:s, :f, :t, :h, CAST(:c AS jsonb), CAST(:k AS jsonb)) "
            "ON CONFLICT (student_id) DO UPDATE SET filename = EXCLUDED.filename, text = EXCLUDED.text, "
            "claims = EXCLUDED.claims, confirmed = EXCLUDED.confirmed, uploaded_at = now(), "
            # New words are checked afresh; the same words keep what they had.
            "checklist = CASE WHEN resumes.content_hash = EXCLUDED.content_hash THEN resumes.checklist END, "
            "check_version = CASE WHEN resumes.content_hash = EXCLUDED.content_hash THEN resumes.check_version END, "
            "tried_version = CASE WHEN resumes.content_hash = EXCLUDED.content_hash THEN resumes.tried_version END, "
            # The agent's edits are of the old words: they go with them.
            "edits = CASE WHEN resumes.content_hash = EXCLUDED.content_hash THEN resumes.edits END, "
            "content_hash = EXCLUDED.content_hash"),
            {"s": sid, "f": (filename or "resume")[:200], "t": body, "h": digest, "c": json.dumps(found),
             "k": json.dumps([line for line in found if line in ticked])})
        if was is not None and was.content_hash != digest:
            careers.restage_prep(c, sid)                  # an interview's prep, of the new words (Codex, 2026-10-13)
    return "ok"


def remove(engine: Engine, sid: uuid.UUID) -> None:
    """Remove the resume, from its own row and from every brief that carried it; what the agent had not yet
    written about it goes too. What it did write is the student's and stays."""
    with student_scope(engine, sid) as c:
        c.execute(text("DELETE FROM resumes WHERE student_id = :s"), {"s": sid})
        careers.unstage(c, sid, critique=True)
        c.execute(text(f"UPDATE work_items SET brief = brief - 'resume' - 'confirmed' - 'extras' - 'edits' "
                       f"WHERE student_id = :s AND kind IN ({careers.KINDS_SQL})"), {"s": sid})
        careers.restage_prep(c, sid)                      # a marked interview keeps a prep, now with nothing confirmed


def confirm(engine: Engine, sid: uuid.UUID, digest: str, picked: list[str], extras: str) -> bool:
    """The ticks, by each claim's place in the list, and what the student adds
    that is not on the resume, a line each. `digest` is the resume the page
    showed: if another has replaced it since, nothing is saved, because the
    places would tick lines the student never saw."""
    lines = [line.strip()[:EXTRA_CHARS] for line in extras.replace("\x00", "").splitlines() if line.strip()][:MAX_EXTRAS]
    with student_scope(engine, sid) as c:
        row = c.execute(text("SELECT claims, confirmed, extras FROM resumes WHERE student_id = :s AND content_hash = :h "
                             "FOR UPDATE"), {"s": sid, "h": digest}).first()
        if row is None:
            return False
        found = row.claims
        places = sorted({int(p) for p in picked if p.isdecimal() and int(p) < len(found)})
        # The same ticks and lines again change nothing, decided under the row's lock (Codex, 2026-10-09): saving
        # unstages what is not yet written, so an identical retry, even one overlapping the first, must not.
        if [found[i] for i in places] == row.confirmed and lines == (row.extras or []):
            return True
        c.execute(text("UPDATE resumes SET confirmed = CAST(:k AS jsonb), extras = CAST(:e AS jsonb) WHERE student_id = :s"),
                  {"s": sid, "k": json.dumps([found[i] for i in places]), "e": json.dumps(lines)})
        careers.unstage(c, sid)                           # a brief carries the ticks as they were: staged afresh tonight
        stage_rewrite(c, sid)                             # and the rewrite carries the added lines: staged afresh now
        careers.restage_prep(c, sid)                      # and an interview's prep, with the ticks as they are now
    return True


def take_checklist(c: Any, sid: uuid.UUID, digest: str, answers: dict) -> None:
    """The agent's five checklist answers for the resume its critique was
    staged for, inside the student's scope. A resume replaced since keeps none."""
    c.execute(text("UPDATE resumes SET checklist = CAST(:j AS jsonb), check_version = :v "
                   "WHERE student_id = :s AND content_hash = :h"),
              {"s": sid, "h": digest, "v": f"{scorer.CHECK_VERSION}/{digest[:12]}", "j": json.dumps(answers)})


EDITS_SAID = {"1": "Saved", "fill": "Saved. Fill every blank of an edit to take it.",
              "0": "Not saved: your resume changed since this page was opened."}


def _edits(row: dict, hidden: str, said: str, agent: str = naming.DEFAULT) -> str:
    """The agent's edits, each to take or skip, with a box for each blank only the student can fill."""
    edits = row.get("edits") or []
    if not edits:
        return ""
    items = []
    for i, e in enumerate(edits):
        fills = e.get("fills") or []
        boxes = "".join(
            f"<label>{esc(name)}<input type=text name=fill{i}_{j} maxlength={FILL_CHARS} aria-label='{esc(name, quote=True)}' "
            f"value='{esc(fills[j] if j < len(fills) else '', quote=True)}'></label>"
            for j, name in enumerate(BLANK.findall(e["now"])))
        radios = "".join(
            f"<label class=carkind><input type=radio name=take{i} value={v}{' checked' if e.get('take') is want else ''}> {word}</label>"
            for v, want, word in (("yes", True, "Take it"), ("no", False, "Skip it")))
        now = f"<span class=dim>As it could be</span><br>{esc(e['now'])}" if e["now"] else "<span class=dim>Remove this line</span>"
        items.append(f"<li><span class=dim>As it is</span><br>{esc(e['was'])}<br>{now}<br>"
                     f"<span class=carwhy>{esc(e['why'])}</span>{boxes}<span class=carkinds>{radios}</span></li>")
    taken = sum(1 for e in edits if e.get("take") is True)
    skipped = sum(1 for e in edits if e.get("take") is False)
    note = f" <span class=carwhy role=status>{esc(EDITS_SAID[said])}</span>" if said in EDITS_SAID else ""
    made = row.get("rewrite") or {}
    if made.get("sub"):
        sub = esc(str(made["sub"]), quote=True)
        new = (f"<p><b>Your new resume</b>: <a href='/work/{sub}.pdf'>the PDF</a> · <a href='/work/{sub}.tex'>the LaTeX</a> · "
               f"<a href='/work/{sub}/edit'>edit</a><br><span class=dim>Read it before you send it anywhere: StudyBuddy checks "
               f"it for facts you did not give, and cannot check that it reads well.</span>{read_back_said(made.get('ats'))}</p>")
    elif made:
        new = f"<p class=dim>Your new resume is waiting to be written. {esc(agent)} writes it on its next run.</p>"
    else:
        new = ""
    return (f"<h2>Suggested edits</h2><p>{esc(agent)} proposed these changes to your resume. Take the ones you want and skip "
            "the rest; where a line has a blank in square brackets, fill it in, since only you know it. When you save "
            f"with at least one taken, {esc(agent)} writes the resume out again with them, and StudyBuddy makes the PDF.</p>"
            f"<form method=post action='/careers/edits'>{hidden}"
            f"<input type=hidden name=resume value='{esc(row['content_hash'], quote=True)}'><ul>{''.join(items)}</ul>"
            f"<p class=dim>{taken} taken, {skipped} skipped, {len(edits) - taken - skipped} to decide</p>"
            f"<span><button>Save</button>{note}</span></form>{new}")


def section(row: dict | None, hidden: str, tz: Any, said: str = "", facts: str = "", edits: str = "",
            agent: str = naming.DEFAULT) -> str:
    """The resume's part of the Careers page: the file, the checklist, the
    claims to tick, in a fold that names the file and how many edits wait.
    `row` is the resumes row without its words."""
    note = f" <span class=carwhy role=status>{esc(SAID[said])}</span>" if said in SAID else ""
    pick = (f"<form method=post action='/careers/resume' enctype='multipart/form-data'>{hidden}"
            "<input type=file name=file required accept='.pdf,.docx,.txt' aria-label='Your resume'>"
            f"<span><button>{'Replace it' if row else 'Upload'}</button>{note}</span></form>")
    if row is None:
        # Open until there is one: nothing is read against a resume, or tailored, without it.
        return careers.fold("resume", "Your resume", "Not uploaded yet.",
                            "<p>Upload your resume as a PDF, a Word file or plain text. "
                            f"StudyBuddy checks it against a short list and keeps it for you alone.</p>{pick}", opened=True)
    when = datetime.fromisoformat(row["uploaded_at"]).astimezone(tz)
    current = scorer.current(row.get("check_version"), f"{scorer.CHECK_VERSION}/{row['content_hash'][:12]}")
    answers = {**(row["checklist"] if current and row.get("checklist") else {}), **row["counted"]}
    lines = "".join(
        f"<li>{esc(good)}</li>" if answers[name] else f"<li><b>Fix:</b> {esc(fix)}</li>"
        for name, (good, fix) in ITEMS.items() if name in answers)
    waiting = "" if current else f"<p class=dim>Not checked yet against the rest of the list. {esc(agent)} answers it on its next run.</p>"
    ticked = set(row["confirmed"])
    boxes = "".join(
        f"<label class=carkind><input type=checkbox name=claim value={i}{' checked' if line in ticked else ''}> {esc(line)}</label>"
        for i, line in enumerate(row["claims"]))
    done = {"1": " <span class=dim role=status>Saved</span>",
            "0": " <span class=carwhy role=status>Not saved: your resume changed since this page was opened. "
                 "Tick again.</span>"}.get(facts, "")
    confirm_ = (f"<h2>What StudyBuddy may say about you</h2><p>These are the lines of your resume that state a date or a figure. "
                "Tick the ones that are true as written. When StudyBuddy later helps tailor your resume to a job, the dates and "
                "figures it uses come only from what is ticked here or added below; employers and titles come from "
                f"your resume as you wrote it.</p><form method=post action='/careers/facts'>{hidden}"
                f"<input type=hidden name=resume value='{esc(row['content_hash'], quote=True)}'>"
                f"{boxes or '<p class=dim>StudyBuddy found no line with a date or a figure.</p>'}"
                "<label>Also true, and not on the resume (a line each)<textarea name=extras rows=3 maxlength=4000>"
                f"{esc(chr(10).join(row['extras']))}</textarea></label><span><button>Save</button>{done}</span></form>")
    gone = f"<form method=post action='/careers/resume/remove'>{hidden}<button>Remove it</button></form>"
    if row.get("critique"):
        waiting += f"<p><a href='/work/{esc(str(row['critique']), quote=True)}'>Read the critique {esc(agent)} wrote</a></p>"
    return careers.fold("resume", "Your resume", f"{esc(row['filename'])}, uploaded {when:%-d %b}",
                        f"<ul>{lines}</ul>{waiting}{pick}{gone}{_edits(row, hidden, edits, agent)}{confirm_}",
                        opened=bool(said or facts or edits), flag=careers.waiting_edits(row))
