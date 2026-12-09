"""Connect Google, the opt-in mirror (hosted-behavior §8 and §9).

Scopes: drive.file, asked for at sign-in (2026-09-25); calendar.events is
an opt-in extra, and each feature runs only on its own. The refresh token is
stored encrypted with its own context; access tokens are minted per run
and never stored. Notes, drafts and mock exams become Docs under
StudyBuddy/<term>/<course>/<kind>, through the library's own upload, which
replaces a Doc in place so the link the student has keeps working. The
calendar gets the same events as the feed, through the library's
idempotent sync, and StudyBuddy prunes only its own families. Each night the
mirrored Docs are read back, and a Doc the student edited becomes a new
version of the submission.
"""
from __future__ import annotations

import json
import re
import uuid
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo
from typing import Any, Callable
from urllib.parse import urlencode

import httpx
from sqlalchemy import Engine, text

from studybuddy.calendar_sync import UID_PROPERTY, CalendarEvent, class_uid_prefixes, prune_orphans, sync_events
from studybuddy.deadlines import CAMPUS
from studybuddy.drive import ROOT_FOLDER, folder_path, term_label, upload_html
from studybuddy_server import campus, careers, documents, feed
from studybuddy_server.crypto import MasterKeys, decrypt, encrypt
from studybuddy_server.db import student_scope
from studybuddy_server.srs import REVIEW_UID_PREFIX
from studybuddy_server.study_blocks import STUDY_UID_PREFIX

# No restricted scope (2026-10-01): students upload their lectures, and
# nothing is pulled from Drive, so StudyBuddy never asks for drive.readonly.
DOCS_SCOPE = "https://www.googleapis.com/auth/drive.file"
CALENDAR_SCOPE = "https://www.googleapis.com/auth/calendar.events"
SCOPES = [DOCS_SCOPE, CALENDAR_SCOPE]
AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
REVOKE_URL = "https://oauth2.googleapis.com/revoke"
SUBFOLDER = {"notes": "Lectures", "doc": "Homework", "tex": "Homework", "source": "Homework",
             "mock_exam": "Mock exams"}


def context(student_id: uuid.UUID) -> str:
    return f"google_refresh:{student_id}"


class GoogleError(RuntimeError):
    pass


# ------------------------------------------------------------ connecting

def connect_url(client_id: str, redirect_uri: str, state: str, login_hint: str | None = None,
                scopes: list[str] = SCOPES) -> str:
    """The full set by default (Docs and Calendar); Docs
    alone for a student whose sign-in did not grant it (2026-09-25)."""
    q = {"client_id": client_id, "redirect_uri": redirect_uri, "response_type": "code",
         "scope": " ".join(scopes), "state": state, "access_type": "offline",
         "prompt": "consent", "include_granted_scopes": "true"}
    if login_hint:
        q["login_hint"] = login_hint
    return f"{AUTH_URL}?{urlencode(q)}"


def exchange(client_id: str, client_secret: str, code: str, redirect_uri: str,
             post: Callable = httpx.post) -> tuple[str, set[str]]:
    """(refresh token, granted scopes) for an authorization code, or GoogleError."""
    resp = post(TOKEN_URL, data={"code": code, "client_id": client_id, "client_secret": client_secret,
                                 "redirect_uri": redirect_uri, "grant_type": "authorization_code"},
                timeout=20)
    if resp.status_code != 200:
        raise GoogleError("Google refused the connection code")
    body = resp.json()
    granted = set((body.get("scope") or "").split())
    # Each feature runs on its own permission (2026-09-25); Docs is the one a grant must carry.
    if DOCS_SCOPE not in granted:
        raise GoogleError("Google did not grant Drive access to the files StudyBuddy makes, which the Docs need")
    if not body.get("refresh_token"):
        raise GoogleError("Google returned no refresh token; disconnect StudyBuddy in your Google account "
                          "and connect again")
    return body["refresh_token"], granted


def store(engine: Engine, keys: MasterKeys, sid: uuid.UUID, refresh_token: str,
          email: str | None = None, scopes: set[str] | None = None) -> None:
    """`scopes` is what Google granted; None keeps the old meaning, the full set."""
    kept = " ".join(sorted(set(scopes) & set(SCOPES))) if scopes is not None else None
    with student_scope(engine, sid) as c:
        c.execute(text(
            "INSERT INTO student_secrets (student_id, google_refresh, google_status, google_email, google_scopes) "
            "VALUES (:s, :t, 'ok', :e, :g) ON CONFLICT (student_id) DO UPDATE SET google_refresh = EXCLUDED.google_refresh, "
            "google_status = 'ok', google_email = EXCLUDED.google_email, google_scopes = EXCLUDED.google_scopes, "
            "updated_at = now()"
        ), {"s": sid, "t": encrypt(refresh_token.encode(), keys, context(sid)), "e": email, "g": kept})
    _own_cache.pop(sid, None)       # a fresh grant answers on the next load, not in ten minutes


def disconnect(engine: Engine, keys: MasterKeys, sid: uuid.UUID, post: Callable = httpx.post) -> bool:
    """Revoke at Google where possible, and forget the grant regardless.
    True when Google confirmed the revocation."""
    token = _refresh_token(engine, keys, sid)
    revoked = False
    if token:
        try:
            resp = post(REVOKE_URL, data={"token": token}, timeout=20)
            revoked = getattr(resp, "status_code", None) == 200
        except Exception:                             # noqa: BLE001 - forgetting it is what matters
            pass
    with student_scope(engine, sid) as c:
        c.execute(text("UPDATE student_secrets SET google_refresh = NULL, google_status = NULL, "
                       "google_email = NULL, google_scopes = NULL, updated_at = now() WHERE student_id = :s"), {"s": sid})
    _own_cache.pop(sid, None)
    return revoked


def status(engine: Engine, sid: uuid.UUID) -> tuple[str | None, str | None]:
    with student_scope(engine, sid) as c:
        row = c.execute(text("SELECT google_status, google_email FROM student_secrets WHERE student_id = :s"),
                        {"s": sid}).first()
    return (row.google_status, row.google_email) if row else (None, None)


def _scopes(has: bool, stored: str | None) -> set[str]:
    """NULL is a grant from before scopes were recorded: the full set."""
    if not has:
        return set()
    return set(SCOPES) if stored is None else set(stored.split())


def granted(engine: Engine, sid: uuid.UUID) -> set[str]:
    """The permissions this student's grant carries: the full set for a grant
    made before they were recorded, nothing without a grant."""
    return state(engine, sid)[2]


def state(engine: Engine, sid: uuid.UUID) -> tuple[str | None, str | None, set[str]]:
    """(status, email, granted scopes) in one read, for the setup and Settings views."""
    with student_scope(engine, sid) as c:
        row = c.execute(text("SELECT google_status, google_email, google_refresh IS NOT NULL AS has, google_scopes "
                             "FROM student_secrets WHERE student_id = :s"), {"s": sid}).first()
    if row is None:
        return None, None, set()
    return row.google_status, row.google_email, _scopes(row.has, row.google_scopes)


def _refresh_token(engine: Engine, keys: MasterKeys, sid: uuid.UUID) -> str | None:
    with student_scope(engine, sid) as c:
        blob = c.execute(text("SELECT google_refresh FROM student_secrets WHERE student_id = :s"),
                         {"s": sid}).scalar()
    return decrypt(blob, keys, context(sid)).decode() if blob else None


def _mark(engine: Engine, sid: uuid.UUID, state: str) -> None:
    with student_scope(engine, sid) as c:
        c.execute(text("UPDATE student_secrets SET google_status = :st WHERE student_id = :s"),
                  {"st": state, "s": sid})


def services(engine: Engine, keys: MasterKeys, sid: uuid.UUID, client_id: str, client_secret: str,
             build: Callable | None = None) -> tuple[Any, Any] | None:
    """(drive, calendar) clients for a connected student, refreshed now, or
    None when there is no grant. Calendar is None when the grant lacks it. A refresh Google refuses marks the grant
    broken and raises GoogleError."""
    with student_scope(engine, sid) as c:      # the token and its scopes in one read (the query ratchet)
        row = c.execute(text("SELECT google_refresh, google_scopes FROM student_secrets WHERE student_id = :s"),
                        {"s": sid}).first()
    if row is None or not row.google_refresh:
        return None
    token = decrypt(row.google_refresh, keys, context(sid)).decode()
    has = _scopes(True, row.google_scopes)
    from google.auth.exceptions import RefreshError
    from google.auth.transport.requests import Request
    from google.oauth2.credentials import Credentials
    if build is None:
        from googleapiclient.discovery import build as build_
        build = build_
    # No scope list on the refresh: naming a permission the grant lacks is invalid_scope,
    # which would mark a good Docs-only grant broken (2026-09-25).
    creds = Credentials(None, refresh_token=token, token_uri=TOKEN_URL, client_id=client_id,
                        client_secret=client_secret, scopes=None)
    try:
        creds.refresh(Request())
    except RefreshError as exc:
        _mark(engine, sid, "broken")
        raise GoogleError("Google no longer accepts StudyBuddy's grant; reconnect Google in Settings") from exc
    _mark(engine, sid, "ok")
    calendar = build("calendar", "v3", credentials=creds) if CALENDAR_SCOPE in has else None
    return build("drive", "v3", credentials=creds), calendar


# ------------------------------------------------ the student's own calendar

OWN_UID_PREFIX = "own-"
OWN_TTL = timedelta(minutes=10)
# The line the student's Claude ends each copy of a StudyBuddy event with (claude-runner.js; uid from
# tools.get_calendar): the copy is StudyBuddy's, not the student's own (Ari's Today, 2026-10-19).
RUNNER_MARK = re.compile(r"(?<![\w:])studybuddy:c[0-9a-f]{24}(?![0-9a-z])")   # Google may hand it back after a <br>
_own_cache: dict[uuid.UUID, tuple[datetime, list[CalendarEvent]]] = {}


def _where(ev: dict) -> str | None:
    if ev.get("location"):
        return ev["location"].strip()[:200]
    if ev.get("hangoutLink"):
        return ev["hangoutLink"]
    for p in (ev.get("conferenceData") or {}).get("entryPoints") or []:
        if p.get("entryPointType") == "video" and p.get("uri"):
            return p["uri"]
    return None


def _declined(ev: dict) -> bool:
    return any(a.get("self") and a.get("responseStatus") == "declined" for a in ev.get("attendees") or [])


def _when(value: str, fallback: str | None, tz: ZoneInfo) -> datetime:
    """A Google dateTime as naive campus time. Google sends an offset; a
    bare stamp, should one come, is read in the event's own zone."""
    stamp = datetime.fromisoformat(value)
    if stamp.tzinfo is None:
        stamp = stamp.replace(tzinfo=ZoneInfo(fallback) if fallback else tz)
    return stamp.astimezone(tz).replace(tzinfo=None)


def own_events(calendar: Any, first: date, last: date, tz: ZoneInfo = CAMPUS) -> list[CalendarEvent]:
    """What the student, or anyone with their calendar, put on the primary
    calendar between first and last inclusive, as timed blocks in campus
    time: a Zoom meeting, a lab, a shift (decision 2026-09-16). Never
    StudyBuddy's own blocks, which carry the UID property or, copied by the
    student's Claude, the runner's studybuddy: line, never an all-day
    event, which is a day rather than a commitment, and never an invitation
    the student declined. The location is the place, or the meeting link
    when there is only a link."""
    out: list[CalendarEvent] = []
    token = None
    while True:
        resp = calendar.events().list(
            calendarId="primary", singleEvents=True, orderBy="startTime", maxResults=250, pageToken=token,
            timeMin=datetime.combine(first, time.min, tz).isoformat(),
            timeMax=datetime.combine(last + timedelta(days=1), time.min, tz).isoformat()).execute()
        for ev in resp.get("items", []):
            private = (ev.get("extendedProperties") or {}).get("private") or {}
            start, end = (ev.get("start") or {}).get("dateTime"), (ev.get("end") or {}).get("dateTime")
            if (ev.get("status") == "cancelled" or UID_PROPERTY in private or RUNNER_MARK.search(ev.get("description") or "")
                    or not start or not end or _declined(ev)):
                continue
            out.append(CalendarEvent(
                uid=f"{OWN_UID_PREFIX}{ev['id']}", summary=(ev.get("summary") or "Busy").strip()[:120],
                start=_when(start, ev["start"].get("timeZone"), tz), end=_when(end, ev["end"].get("timeZone"), tz),
                location=_where(ev)))
        token = resp.get("nextPageToken")
        if not token:
            return out


def own_calendar(engine: Engine, keys: MasterKeys, sid: uuid.UUID, client_id: str, client_secret: str,
                 first: date, last: date, build: Callable | None = None,
                 now: datetime | None = None, tz: ZoneInfo = CAMPUS) -> list[CalendarEvent]:
    """own_events for the dashboard: empty without a grant, empty on any
    Google failure, and held ten minutes per student so a page load is not
    a token refresh and a list call every time. The answer is a convenience
    on Today, so a Google outage costs the rows and never the page."""
    now = now or datetime.now(timezone.utc)
    hit = _own_cache.get(sid)
    if hit and now - hit[0] < OWN_TTL:
        return hit[1]
    try:
        got = services(engine, keys, sid, client_id, client_secret, build)
        events = own_events(got[1], first, last, tz) if got and got[1] is not None else []
    except Exception:                                 # noqa: BLE001 - the rows are optional
        events = []
    _own_cache[sid] = (now, events)
    return events


# ---------------------------------------------------------------- Docs

@dataclass
class MirrorReport:
    uploaded: int = 0
    read_back: int = 0
    calendar: dict[str, int] = field(default_factory=dict)
    pruned: int = 0
    notes: list[str] = field(default_factory=list)


def _latest(engine: Engine, sid: uuid.UUID, papers: bool = False) -> list[dict]:
    """Each item's newest version that becomes a Doc; with `papers`, the LaTeX papers instead, which go as PDFs."""
    with student_scope(engine, sid) as c:
        return [dict(r) for r in c.execute(text(
            "SELECT s.id, s.kind, s.content, s.content_hash, s.meta, s.created_at, s.item_id, w.title, "
            "w.kind AS item_kind, co.code AS course FROM submissions s JOIN work_items w ON w.id = s.item_id "
            "LEFT JOIN courses co ON co.id = w.course_id WHERE s.student_id = :s "
            "AND s.version = (SELECT max(version) FROM submissions x WHERE x.item_id = s.item_id) "
            # Coursework only: a resume or an application answer is never copied to the student's Drive.
            f"AND s.kind NOT IN ('source', 'project') AND w.kind NOT IN ({careers.KINDS_SQL})"), {"s": sid}).mappings()
            # A LaTeX mock paper is a PDF, never a Doc (Ari, 2026-11-17): not read back, and copied as its PDF
            # by _mirror_paper (Ari, 2026-11-23).
            if documents.is_tex(dict(r)) == papers]


# What the mirror learns about the Doc itself, true of every version of the item once the upload is done: a version
# saved during the upload (a revise, a site edit) copied the baseline from before it, and would otherwise read
# StudyBuddy's own upload back as a student edit (Codex, train 75). `mirrored_hash` stays the uploaded version's alone,
# so a newer version is still uploaded next.
_DOC_STATE = ("doc_id", "doc_url", "doc_text", "doc_marked", "quiz_doc_id", "quiz_doc_url")


def _may_replace(engine: Engine, sid: uuid.UUID, drive: Any, row: dict, report: MirrorReport) -> bool:
    """The one check before any upload replaces a Doc, nightly or at submit time (Codex, train 75 pass 3).
    `row` must still be its item's newest version, read now: an older snapshot never goes over a newer one. And
    the Doc must still say what StudyBuddy last put there (its newest `doc_text`, read now): a Doc that says anything
    else holds a student's edit not yet read back, or could not be read, so it is left as it is and the next
    read-back keeps the student's words. A Doc with no text on record is one StudyBuddy never read; it is replaced, as
    before."""
    with student_scope(engine, sid) as c:
        head = c.execute(text("SELECT id FROM submissions WHERE item_id = :i ORDER BY version DESC LIMIT 1"),
                         {"i": row["item_id"]}).scalar_one()
        known = c.execute(text(
            "SELECT meta->>'doc_id' AS doc_id, meta->>'doc_text' AS doc_text, (meta->>'doc_marked')::boolean AS "
            "marked FROM submissions WHERE item_id = :i AND meta ? 'doc_text' ORDER BY version DESC LIMIT 1"),
            {"i": row["item_id"]}).first()
    if head != row["id"]:
        report.notes.append(f"Docs: {row['title']}: a newer version came first; it is mirrored instead")
        return False
    doc_id = (row["meta"] or {}).get("doc_id")
    if not doc_id or known is None or known.doc_id != doc_id:
        return True
    try:
        exported = _export_text(drive, doc_id)
    except Exception as exc:                          # noqa: BLE001 - unread is never replaced
        report.notes.append(f"Docs: {row['title']}: not replaced, the Doc could not be read ({type(exc).__name__})")
        return False
    cut = documents.unmarked if known.marked else (lambda t: t)
    if cut(exported).strip() != cut(known.doc_text).strip():
        report.notes.append(f"Docs: {row['title']}: not replaced, the student edited there; read back tonight")
        return False
    return True


def _published(engine: Engine, sid: uuid.UUID, row: dict, fields: dict) -> None:
    """The upload's bookkeeping, under the item's lock (documents.save_edit's), on the uploaded version and the
    Doc's state on every version made since."""
    with student_scope(engine, sid) as c:
        c.execute(text("SELECT 1 FROM work_items WHERE id = :i FOR UPDATE"), {"i": row["item_id"]})
        c.execute(text("UPDATE submissions SET meta = meta || CAST(:m AS jsonb) WHERE id = :i"),
                  {"m": json.dumps(fields), "i": row["id"]})
        # And a newer version is no longer marked as in its Doc: whichever upload finishes last, the newest
        # version is uploaded next, so the Doc never sticks on an older one (Codex, train 75 pass 3).
        c.execute(text("UPDATE submissions SET meta = (meta - 'mirrored_hash') || CAST(:m AS jsonb) "
                       "WHERE item_id = :i AND version > (SELECT version FROM submissions WHERE id = :s)"),
                  {"m": json.dumps({k: v for k, v in fields.items() if k in _DOC_STATE}),
                   "i": row["item_id"], "s": row["id"]})


def _set_meta(engine: Engine, sid: uuid.UUID, submission_id: uuid.UUID, **fields) -> None:
    with student_scope(engine, sid) as c:
        c.execute(text("UPDATE submissions SET meta = meta || CAST(:m AS jsonb) WHERE id = :i"),
                  {"m": json.dumps(fields), "i": submission_id})


def _export_text(drive: Any, file_id: str) -> str:
    data = drive.files().export(fileId=file_id, mimeType="text/plain").execute()
    return data.decode("utf-8-sig") if isinstance(data, bytes) else str(data)


def _mirror_row(engine: Engine, sid: uuid.UUID, drive: Any, today: date, row: dict,
                report: MirrorReport) -> str | None:
    """One submission into its Doc. Returns the Doc id, or None with a note."""
    from studybuddy.deadlines import bare_code
    from studybuddy.drive import doc_url, place
    term = term_label(today)
    meta = row["meta"] or {}
    doc = documents.compose(row)
    brand = documents.branded(row)
    html = documents.to_html(doc, f"StudyBuddy, {today:%d %B %Y}. Edits you make here are read back nightly.",
                             render=documents.DiagramCache(engine, sid).png, brand=brand)
    course = bare_code(row["course"] or "").upper() or "General"
    if not _may_replace(engine, sid, drive, row, report):
        return None
    try:
        folder = _course_folder(engine, sid, drive, term, course, SUBFOLDER.get(row["kind"], "Homework"))
        file_id = upload_html(drive, row["title"], html, meta.get("doc_id") or "")
        if not meta.get("doc_id") or meta.get("doc_id") != file_id:
            place(drive, file_id, folder)
        baseline = _export_text(drive, file_id)
    except Exception as exc:                          # noqa: BLE001 - one Doc, one note
        report.notes.append(f"Docs: {row['title']}: {type(exc).__name__}: {exc}")
        return None
    # `doc_marked` says this Doc carries the mark, so the read-back takes off that line and no other (Codex).
    fields = dict(doc_id=file_id, doc_url=doc_url(file_id), mirrored_hash=row["content_hash"], doc_text=baseline,
                  doc_marked=brand)
    # A chapter's quiz is its own Doc beside the notes (decision 2026-09-02:
    # one notes Doc, one quiz Doc). Its failure never costs the notes Doc.
    quiz = meta.get("quiz") if row["kind"] == "notes" else None
    if quiz:
        quiz_doc = documents.Doc(f"{row['title']} — quiz", documents.quiz_markdown(quiz))
        try:
            quiz_id = upload_html(drive, quiz_doc.title, documents.to_html(quiz_doc, brand=brand), meta.get("quiz_doc_id") or "")
            if meta.get("quiz_doc_id") != quiz_id:
                place(drive, quiz_id, folder)
            fields.update(quiz_doc_id=quiz_id, quiz_doc_url=doc_url(quiz_id), quiz_mirrored_hash=row["content_hash"])
        except Exception as exc:                      # noqa: BLE001
            report.notes.append(f"Docs: {quiz_doc.title}: {type(exc).__name__}: {exc}")
    _published(engine, sid, row, fields)
    report.uploaded += 1
    return file_id


PDF_URL = "https://drive.google.com/file/d/{}/view"


def _mirror_paper(engine: Engine, sid: uuid.UUID, drive: Any, today: date, row: dict,
                  report: MirrorReport) -> str | None:
    """A LaTeX paper's kept PDF into StudyBuddy/<term>/<course>/Mock exams, one file an item, replaced in place so the
    link the student has keeps working (Ari, 2026-11-23: everything reaches the student in the chat or their
    Drive, and StudyBuddy's own link wants a sign-in). Returns the file id, or None with a note. A version whose PDF
    is not kept yet is passed over: nothing here compiles."""
    from studybuddy.deadlines import bare_code
    from studybuddy.drive import _not_ours, _still_ours, place
    from googleapiclient.http import MediaInMemoryUpload
    meta = row["meta"] or {}
    # This version's own mark, as mirror_docs reads mirrored_hash: the night passes over a sent paper without
    # reading its bytes.
    if meta.get("pdf_file_id") and meta.get("pdf_mirrored_hash") == row["content_hash"]:
        return meta["pdf_file_id"]
    try:
        # One upload an item at a time, and only of its newest version (Codex gate pass 1): two at once each made
        # a file, and an older version's upload finishing last left the newer one marked as sent over old pages.
        # A lock of its own, held through the upload, so no edit of the item waits on Drive; and never waited
        # for (pass 2): an upload that finds it held leaves the paper to the night, which sends the newest.
        with student_scope(engine, sid) as c:
            if not c.execute(text("SELECT pg_try_advisory_xact_lock(hashtextextended(:k, 0))"),
                             {"k": f"paper-pdf:{row['item_id']}"}).scalar():
                return None
            newest, file_id, sent = c.execute(text(
                "SELECT (SELECT id FROM submissions WHERE item_id = :i ORDER BY version DESC LIMIT 1), "
                # The item's file, from whichever version was sent last: a new version is a new row with no id.
                "(SELECT meta->>'pdf_file_id' FROM submissions WHERE item_id = :i AND meta ? 'pdf_file_id' "
                " ORDER BY version DESC LIMIT 1), "
                "(SELECT meta->>'pdf_mirrored_hash' FROM submissions WHERE id = :v)"),
                {"i": row["item_id"], "v": row["id"]}).one()
            if newest != row["id"]:
                return None
            if file_id and sent == row["content_hash"]:
                return file_id
            pdf = c.execute(text("SELECT bytes FROM submission_files WHERE submission_id = :v AND format = 'pdf'"),
                            {"v": row["id"]}).scalar()
            if pdf is None:
                return None
            course = bare_code(row["course"] or "").upper() or "General"
            folder = _course_folder(engine, sid, drive, term_label(today), course, SUBFOLDER["mock_exam"])
            body = {"name": f"{row['title']}.pdf", "mimeType": "application/pdf"}
            media = MediaInMemoryUpload(bytes(pdf), mimetype="application/pdf", resumable=False)
            if file_id:
                try:
                    drive.files().update(fileId=file_id, body=body, media_body=media, fields="id").execute()
                    place(drive, file_id, folder)
                except Exception as exc:              # noqa: BLE001
                    # upload_binary's rule: a new file only for one deleted or out of reach. A refusal while Drive
                    # still shows the file as ours is the network's, and the night tries again, never a duplicate.
                    if not _not_ours(exc) or _still_ours(drive, file_id):
                        raise
                    file_id = None
            if not file_id:                           # made in its folder, so a file is never left in the root
                file_id = drive.files().create(body={**body, "parents": [folder]}, media_body=media,
                                               fields="id").execute()["id"]
            c.execute(text("UPDATE submissions SET meta = meta || CAST(:m AS jsonb) WHERE id = :v"),
                      {"m": json.dumps({"pdf_file_id": file_id, "pdf_mirrored_hash": row["content_hash"]}),
                       "v": row["id"]})
    except Exception as exc:                          # noqa: BLE001 - one paper, one note
        report.notes.append(f"Drive: {row['title']}: {type(exc).__name__}: {exc}")
        return None
    report.uploaded += 1
    return file_id


def mirror_one(engine: Engine, keys: MasterKeys, sid: uuid.UUID, client_id: str, client_secret: str,
               submission_id: uuid.UUID, build: Callable | None = None, today: date | None = None
               ) -> str | None:
    """At submit time (hosted-behavior §5): the Doc's URL for a connected
    student, a LaTeX paper's PDF in their Drive, or None. Never raises; the night retries what this misses."""
    try:
        got = services(engine, keys, sid, client_id, client_secret, build)
    except GoogleError:
        return None
    if got is None:
        return None
    drive, _ = got
    report = MirrorReport()
    row = next((r for r in _latest(engine, sid) if r["id"] == submission_id), None)
    if row is None:
        paper = next((r for r in _latest(engine, sid, papers=True) if r["id"] == submission_id), None)
        if paper is None:
            return None
        try:
            file_id = _mirror_paper(engine, sid, drive, today or campus.today(engine, sid), paper, report)
        except Exception:                             # noqa: BLE001 - the submit stands regardless
            return None
        return PDF_URL.format(file_id) if file_id else None
    file_id = _mirror_row(engine, sid, drive, today or campus.today(engine, sid), row, report)
    from studybuddy.drive import doc_url
    return doc_url(file_id) if file_id else None


def mirror_docs(engine: Engine, sid: uuid.UUID, drive: Any, today: date, report: MirrorReport,
                held: frozenset = frozenset()) -> None:
    """Every latest submission whose content is not yet in its Doc. An item in `held` is one whose Doc the
    read-back could not take tonight (its export failed, or a newer version came first): its Doc may hold a
    student edit not yet kept, so it is left as it is until a read-back takes it (Codex, train 75)."""
    for row in _latest(engine, sid):
        if row["item_id"] in held:
            continue
        meta = row["meta"] or {}
        quiz_pending = (row["kind"] == "notes" and meta.get("quiz")
                        and (not meta.get("quiz_doc_id") or meta.get("quiz_mirrored_hash") != row["content_hash"]))
        # A study Doc made before the mark is mirrored once more to take it, after this night's read-back has
        # brought in any edit the student made there (nightly runs read_back first) (Codex, train 75).
        unmarked_yet = bool(meta.get("doc_marked")) != documents.branded(row)
        if (meta.get("mirrored_hash") == row["content_hash"] and meta.get("doc_id") and not quiz_pending
                and not unmarked_yet):
            continue
        _mirror_row(engine, sid, drive, today, row, report)


def mirror_course_docs(engine: Engine, sid: uuid.UUID, drive: Any, today: date, report: MirrorReport) -> None:
    """One Doc per course holding every chapter, replaced when any chapter
    changed (the artifact's "All lectures in one doc"). Never read back:
    the chapters' own Docs are where edits are made. The Doc's id is kept
    the moment it exists and the hash only once it is in its folder, so a
    failure at any step is retried the next night without a second Doc."""
    import hashlib
    from studybuddy.deadlines import bare_code
    from studybuddy.drive import doc_url, place
    from studybuddy_server import weekly
    notes = weekly._notes(engine, sid)
    codes = sorted({bare_code(r["code"] or "").upper() for r in notes if r["code"]})
    with student_scope(engine, sid) as c:
        have = {r.course_code: r for r in c.execute(text(
            "SELECT course_code, doc_id, mirrored_hash FROM course_docs WHERE student_id = :s"), {"s": sid})}
    for code in codes:
        row = have.get(code)
        try:
            doc = weekly.course_document(engine, sid, code, rows=notes)
            if doc is None:
                continue
            # The mark's version is in the hash, so a pack made before the mark is made once more (never read back).
            h = hashlib.sha256(("marked 1\x00" + doc.body_markdown).encode()).hexdigest()
            if row is not None and row.mirrored_hash == h:
                continue
            html = documents.to_html(doc, f"StudyBuddy, {today:%d %B %Y}. Every chapter so far; edit the chapters' own Docs.",
                                     render=documents.DiagramCache(engine, sid).png, brand=True)
            file_id = upload_html(drive, doc.title, html, row.doc_id if row is not None else "")
            _keep_course_doc(engine, sid, code, file_id, doc_url(file_id), "")
            place(drive, file_id, _course_folder(engine, sid, drive, term_label(today), code, SUBFOLDER["notes"]))
            _keep_course_doc(engine, sid, code, file_id, doc_url(file_id), h)
        except Exception as exc:                      # noqa: BLE001 - one course, one note
            report.notes.append(f"Docs: {code} all lectures: {type(exc).__name__}: {exc}")


def _course_folder(engine: Engine, sid: uuid.UUID, drive, term: str, code: str, sub: str) -> str:
    """`StudyBuddy/<term>/<code>/<sub>`, the same walk as folder_path, keeping the
    ids of the three folders worth a link (drive_folders) on the way: the
    Notes tab and Settings link to them. The StudyBuddy folder is found by name
    wherever it was moved; a term or course folder renamed or moved out of
    the tree is rebuilt empty here, as before, and the link follows it."""
    root = folder_path(drive, ROOT_FOLDER)
    term_id = folder_path(drive, term, parent=root)
    course = folder_path(drive, code, parent=term_id)
    with student_scope(engine, sid) as c:
        for scope, folder_id in (("root", root), ("term", term_id), (code, course)):
            c.execute(text("INSERT INTO drive_folders (student_id, scope, folder_id) VALUES (:s, :sc, :f) "
                           "ON CONFLICT (student_id, scope) DO UPDATE SET folder_id = EXCLUDED.folder_id, updated_at = now()"),
                      {"s": sid, "sc": scope, "f": folder_id})
    return folder_path(drive, sub, parent=course)


def _keep_course_doc(engine: Engine, sid: uuid.UUID, code: str, file_id: str, url: str, mirrored_hash: str) -> None:
    with student_scope(engine, sid) as c:
        c.execute(text(
            "INSERT INTO course_docs (student_id, course_code, doc_id, doc_url, mirrored_hash) "
            "VALUES (:s, :c, :d, :u, :h) ON CONFLICT (student_id, course_code) DO UPDATE "
            "SET doc_id = EXCLUDED.doc_id, doc_url = EXCLUDED.doc_url, mirrored_hash = EXCLUDED.mirrored_hash, "
            "updated_at = now()"), {"s": sid, "c": code, "d": file_id, "u": url, "h": mirrored_hash})


def read_back(engine: Engine, sid: uuid.UUID, drive: Any, report: MirrorReport) -> frozenset:
    """A Doc that differs from what StudyBuddy last wrote or read is the
    student's edit: it becomes a new version of the submission. Returns the
    items whose Doc could not be read tonight, for mirror_docs to leave alone."""
    import hashlib
    held = set()
    for row in _latest(engine, sid):
        meta = row["meta"] or {}
        if not meta.get("doc_id") or meta.get("doc_text") is None:
            continue
        try:
            exported = _export_text(drive, meta["doc_id"])
        except Exception as exc:                      # noqa: BLE001
            report.notes.append(f"Docs read-back: {row['title']}: {type(exc).__name__}")
            held.add(row["item_id"])
            continue
        # `doc_text` is the Doc's text as exported, mark and all: one representation, cut the same way on both
        # sides. Only a Doc StudyBuddy marked loses its first line, and only a line with no word (Codex, train 75).
        cut = documents.unmarked if meta.get("doc_marked") else (lambda t: t)
        now_text, baseline = cut(exported), cut(str(meta["doc_text"]))
        if now_text.strip() == baseline.strip():
            continue
        # A paper is made LaTeX only through save_edit, which compiles it and keeps its PDF (Codex pass 2).
        if row["kind"] == "mock_exam" and documents.is_tex({"kind": "mock_exam", "content": now_text}):
            report.notes.append(f"Docs read-back: {row['title']}: LaTeX in its Doc is not kept; revise it in StudyBuddy")
            continue
        new_hash = hashlib.sha256(now_text.encode()).hexdigest()
        with student_scope(engine, sid) as c:
            # The lock every edit takes (documents.save_edit). The export above took seconds; a version written
            # meanwhile (a revise, a site edit) is newer than what this read compared against, so it waits for
            # the next night's read rather than being written over with this one's older meta (Codex, train 75).
            c.execute(text("SELECT 1 FROM work_items WHERE id = :i FOR UPDATE"), {"i": row["item_id"]})
            head = c.execute(text("SELECT id, version FROM submissions WHERE item_id = :i "
                                  "ORDER BY version DESC LIMIT 1"), {"i": row["item_id"]}).one()
            if head.id != row["id"]:
                report.notes.append(f"Docs read-back: {row['title']}: a newer version came first; read next night")
                held.add(row["item_id"])
                continue
            version = head.version + 1
            c.execute(text(
                "INSERT INTO submissions (student_id, item_id, kind, version, content_hash, content, meta) "
                "VALUES (:s, :i, :k, :v, :h, :c, :m) ON CONFLICT (student_id, item_id, content_hash) DO NOTHING"
            ), {"s": sid, "i": row["item_id"], "k": row["kind"], "v": version, "h": new_hash, "c": now_text,
                "m": json.dumps({**{k: v for k, v in meta.items() if k in ("chapter", "quiz", "filename",
                                                                             "answer_key", "doc_id", "quiz_doc_id",
                                                                             "quiz_doc_url", "quiz_mirrored_hash",
                                                                             "mermaid", "from_lecture", "week",
                                                                             "summary", "doc_marked")},
                                 "edited_in_docs": True, "mirrored_hash": new_hash, "doc_text": exported,
                                 "edit_chars": abs(len(now_text) - len(baseline))})})
        report.read_back += 1
    return frozenset(held)


# ------------------------------------------------------------ Calendar

def mirror_calendar(engine: Engine, sid: uuid.UUID, calendar: Any, today: date,
                    report: MirrorReport, now: datetime | None = None) -> None:
    events = feed.events_for(engine, sid, today)
    report.calendar = sync_events(calendar, "primary", events)
    keep = {e.uid for e in events}
    now = now or datetime.now(timezone.utc)
    with student_scope(engine, sid) as c:
        codes = c.execute(text(
            "SELECT co.code FROM enrolments e JOIN courses co ON co.id = e.course_id WHERE e.student_id = :s"),
            {"s": sid}).scalars().all()
    from studybuddy.deadlines import bare_code
    families = class_uid_prefixes(bare_code(code or "").upper() for code in codes if code) + (
        STUDY_UID_PREFIX, REVIEW_UID_PREFIX)
    report.pruned = prune_orphans(calendar, "primary", keep, time_min=now.isoformat(),
                                  uid_prefix=families, not_before=today)


def nightly(engine: Engine, keys: MasterKeys, sid: uuid.UUID, client_id: str, client_secret: str,
            today: date, build: Callable | None = None, now: datetime | None = None) -> MirrorReport:
    """Steps 6 and 9 for a connected student. Never raises past a note."""
    report = MirrorReport()
    try:
        got = services(engine, keys, sid, client_id, client_secret, build)
    except GoogleError as exc:
        report.notes.append(str(exc))
        return report
    if got is None:
        return report
    drive, calendar = got
    try:
        held = read_back(engine, sid, drive, report)
        mirror_docs(engine, sid, drive, today, report, held)
        for paper in _latest(engine, sid, papers=True):       # a PDF a submit could not send
            _mirror_paper(engine, sid, drive, today, paper, report)
        mirror_course_docs(engine, sid, drive, today, report)
    except Exception as exc:                          # noqa: BLE001
        report.notes.append(f"Docs mirror failed: {type(exc).__name__}: {exc}")
    if calendar is None:                              # a Docs-only grant: the feed carries the calendar
        return report
    from studybuddy_server import agentpath
    if agentpath.is_on(engine, sid):                  # Claude writes this student's calendar (plan 2026-10-02)
        return report
    try:
        mirror_calendar(engine, sid, calendar, today, report, now)
    except Exception as exc:                          # noqa: BLE001
        report.notes.append(f"Calendar mirror failed: {type(exc).__name__}: {exc}")
    return report
