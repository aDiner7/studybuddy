"""The recordings helper's server side (hosted-behavior §10).

The helper on the student's machine transcribes locally and posts the
transcript with when the recording started. StudyBuddy places it by time
against that day's class sessions, through the library's own matcher,
stores the text as the student's own recording (private: it reaches no
other student's briefs), and the night stages a notes item from it. The
audio never leaves the machine.
"""
from __future__ import annotations

import hashlib
import re
import secrets
import uuid
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Any

from pydantic import BaseModel, Field, ValidationError
from sqlalchemy import Engine, text

from studybuddy.dashboard import display_name
from studybuddy.deadlines import bare_code
from studybuddy.lectures import Recording, match_recording
from studybuddy.transcribe import real_words, too_faint
from studybuddy_server import feed, study_blocks
from studybuddy_server.db import student_scope
from studybuddy_server.textsafe import clean_text


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def issue(engine: Engine, sid: uuid.UUID, label: str = "helper", replace_unused: bool = False) -> str:
    """A new token: it sends lectures in, from the shortcut or the laptop
    helper. helper_tokens.drive is left from the Drive inbox and unread (2026-10-01).
    `replace_unused` revokes the label's tokens never used first, so an agent's retry after a
    lost answer leaves one unused token live, not a pile (Codex P2, 2026-10-12)."""
    token = secrets.token_urlsafe(32)
    with student_scope(engine, sid) as c:
        if replace_unused:
            # Two mints at once would each revoke before either inserts (Codex P2 pass 2): one at a time per student.
            c.execute(text("SELECT pg_advisory_xact_lock(hashtextextended('studybuddy.helper_issue:' || CAST(:s AS text), 0))"),
                      {"s": sid})
            c.execute(text("UPDATE helper_tokens SET revoked = true WHERE student_id = :s AND label = :l "
                           "AND last_used IS NULL AND NOT revoked"), {"s": sid, "l": label[:60]})
        c.execute(text("INSERT INTO helper_tokens (token_hash, student_id, label) VALUES (:h, :s, :l)"),
                  {"h": _hash(token), "s": sid, "l": label[:60]})
    return token


def revoke_all(engine: Engine, sid: uuid.UUID) -> int:
    with student_scope(engine, sid) as c:
        return c.execute(text("UPDATE helper_tokens SET revoked = true WHERE student_id = :s AND NOT revoked"),
                         {"s": sid}).rowcount


def live_count(engine: Engine, sid: uuid.UUID) -> int:
    with student_scope(engine, sid) as c:
        return c.execute(text("SELECT count(*) FROM helper_tokens WHERE student_id = :s AND NOT revoked"),
                         {"s": sid}).scalar_one()


def connection(token: str) -> str:
    """A short, public name for one helper token (the page after Connect Chrome): what a listing sent with it is
    stamped with, so that page knows its own listing without a clock (Codex pass 1, 2026-11-27). Never the token."""
    return _hash(token)[:16]


def bearer_connection(header: str | None) -> str:
    """`connection` of the bearer token in an Authorization header, or "" without one."""
    if not header or not header.lower().startswith("bearer "):
        return ""
    return connection(header[7:].strip())


def bearer_student(engine: Engine, header: str | None) -> uuid.UUID | None:
    """The student a live token belongs to."""
    if not header or not header.lower().startswith("bearer "):
        return None
    h = _hash(header[7:].strip())
    with engine.connect() as c:
        sid = c.execute(text("SELECT helper_student(:h)"), {"h": h}).scalar()
    if sid is not None:
        with student_scope(engine, sid) as c:
            c.execute(text("UPDATE helper_tokens SET last_used = now() WHERE token_hash = :h"), {"h": h})
    return sid


class Transcript(BaseModel):
    started_at: datetime                      # when the recording began, with offset
    duration_s: float = Field(gt=0, le=6 * 3600)
    filename: str = Field(min_length=1, max_length=200)
    text: str = Field(min_length=1, max_length=400_000)
    title: str = Field(default="", max_length=200)
    course_code: str | None = Field(default=None, max_length=40)     # the student's own choice


@dataclass(frozen=True)
class Placed:
    course: str
    reason: str
    material_id: uuid.UUID


class Unplaced(ValueError):
    """No single class at that time; carries that day's candidates."""

    def __init__(self, message: str, candidates: list[str]) -> None:
        super().__init__(message)
        self.candidates = candidates


class Ambiguous(Unplaced):
    """Two of the student's current classes share the code; nothing is filed."""

    def __init__(self, message: str) -> None:
        super().__init__(message, [])


class Faint(ValueError):
    """Whisper heard too little for the length: not a lecture."""


def _sessions(engine: Engine, sid: uuid.UUID, day: date) -> list:
    with student_scope(engine, sid) as c:
        slug = c.execute(text("SELECT u.slug FROM students s JOIN universities u ON u.id = s.university_id "
                              "WHERE s.id = :s"), {"s": sid}).scalar() or ""
    from studybuddy_server.dashboard import expand
    events = expand(feed.events_for(engine, sid, day), day - timedelta(days=1), day + timedelta(days=1),
                    study_blocks.closed_days(slug), study_blocks.schedule_swaps(slug))
    return [e for e in events if not e.all_day and not e.summary.startswith(("Study:", "Review:"))]


def course_codes(engine: Engine, sid: uuid.UUID) -> set[str]:
    """The student's classes as `receive` names them: SUBJ-NUMBER, no section."""
    with student_scope(engine, sid) as c:
        return {r[0] for r in c.execute(text(
            "SELECT upper(split_part(co.code, '-', 1) || '-' || split_part(co.code, '-', 2)) "
            "FROM enrolments e JOIN courses co ON co.id = e.course_id WHERE e.student_id = :s AND e.active"),
            {"s": sid})}


def receive(engine: Engine, sid: uuid.UUID, payload: dict) -> Placed:
    try:
        t = Transcript.model_validate(payload)
    except ValidationError as exc:
        raise ValueError("; ".join(f"{'.'.join(str(p) for p in e['loc'])}: {e['msg']}" for e in exc.errors()[:5]))
    if too_faint(t.text, timedelta(seconds=t.duration_s)):
        raise Faint("whisper heard too few words for the length of the recording; not filed")
    from studybuddy_server import campus
    started = t.started_at.astimezone(campus.tz(engine, sid)).replace(tzinfo=None)
    sessions = _sessions(engine, sid, started.date())
    if t.course_code:
        course = bare_code(t.course_code).upper()
        reason = "chosen by the student"
    else:
        found = match_recording(Recording(note_id=t.filename, title=t.title, started_at=started), sessions)
        if found is None:
            day = sorted({(s.start, s.summary.split(" — ")[0]) for s in sessions if s.start.date() == started.date()})
            raise Unplaced("no single class at that time",
                           [f"{code} {start:%H:%M}" for start, code in day])
        course, reason = found.course.upper(), found.reason
    return store(engine, sid, course, reason, started, t.filename, t.text)


def course_id(engine: Engine, sid: uuid.UUID, course: str) -> uuid.UUID:
    """The student's own course of that code (SUBJ-NUMBER), or Unplaced."""
    with student_scope(engine, sid) as c:
        rows = c.execute(text(
            "SELECT co.id, e.active FROM enrolments e JOIN courses co ON co.id = e.course_id "
            "WHERE e.student_id = :s AND upper(split_part(co.code, '-', 1) || '-' || split_part(co.code, '-', 2)) = :code "
            # This term's class before last term's of the same code (Codex, 2026-09-29).
            "ORDER BY e.active DESC LIMIT 2"),
            {"s": sid, "code": course}).all()
    if not rows:
        raise Unplaced(f"{course} is not one of your courses", [])
    if len(rows) == 2 and rows[0].active and rows[1].active:
        # Two current classes share the code (a lecture and its lab): ask, never guess.
        raise Ambiguous(f"two of your classes share the code {course}; StudyBuddy cannot tell which")
    return rows[0].id


def store(engine: Engine, sid: uuid.UUID, course: str, reason: str, started: datetime, filename: str,
          body: str) -> Placed:
    """File a transcript under one of the student's own courses (SUBJ-NUMBER),
    whoever placed it: the helper by time, or the student by picking."""
    found = course_id(engine, sid, course)
    stem = re.sub(r"[^A-Za-z0-9._-]+", "-", filename).strip("-")[:80]
    name = f"{started:%Y-%m-%d-%H%M}-{stem}"
    body = clean_text(body).strip()
    content_hash = hashlib.sha256(body.encode()).hexdigest()
    # The student's own table (Codex pass A, 2026-09-08): a recording is the
    # student's, and its text reaches nobody else's briefs.
    with student_scope(engine, sid) as c:
        material_id = c.execute(text(
            "INSERT INTO recordings (student_id, course_id, filename, posted_on, content_hash, text) "
            "VALUES (:s, :c, :n, :p, :h, :t) "
            "ON CONFLICT (student_id, course_id, content_hash) DO UPDATE SET filename = EXCLUDED.filename "
            "RETURNING id"), {"s": sid, "c": found, "n": name, "h": content_hash, "p": started.date(), "t": body}
        ).scalar_one()
    return Placed(course=course, reason=reason, material_id=material_id)



# A pasted transcript (2026-09-29), from the Settings box or the Send to
# StudyBuddy shortcut: the phone already transcribed it, the student picks the
# class, and there is no length of audio to judge it faint by.
PASTE_WORDS, PASTE_CHARS = 150, 400_000   # a minute of lecture; the helper's own ceiling on a transcript


class Refused(ValueError):
    """A paste not filed; `code` names why: short, long, course, date or twice."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


def check_text(body: str) -> None:
    """Length first: the word count is only run on text that fits."""
    if len(body) > PASTE_CHARS:
        raise Refused("long")
    if real_words(body) < PASTE_WORDS:
        raise Refused("short")


def paste(engine: Engine, sid: uuid.UUID, course: str, day: str, body: str, filename: str = "pasted") -> Placed:
    """File a pasted lecture under the class the student picked. `course` is
    a bare code, or a choice as `choices` words it ("PHY-1021 · Physics I").
    An uploaded file is the same thing with a name (2026-09-30)."""
    code = bare_code((course.split() or [""])[0]).upper()
    if code not in course_codes(engine, sid):
        raise Refused("course")
    try:
        on = date.fromisoformat(day)
    except ValueError:
        raise Refused("date")
    check_text(body)
    try:
        return store(engine, sid, code, "chosen by the student", datetime.combine(on, datetime.min.time()),
                     filename, body)
    except Ambiguous:
        raise Refused("twice")


def choices(engine: Engine, sid: uuid.UUID, now: datetime) -> list[str]:
    """The student's classes for the shortcut's list, "PHY-1021 · Physics I":
    the one that ended last today first, then the rest by code."""
    with student_scope(engine, sid) as c:
        rows = c.execute(text(
            "SELECT co.code, co.name FROM enrolments e JOIN courses co ON co.id = e.course_id "
            "WHERE e.student_id = :s AND e.active AND NOT e.dropped"), {"s": sid}).all()     # not a hidden class (COAST-60)
    names = {bare_code(r.code or "").upper(): display_name(r.name, bare_code(r.code or "")) for r in rows if r.code}
    ended = [e for e in _sessions(engine, sid, now.date()) if e.start.date() == now.date() and e.end <= now]
    last = bare_code(max(ended, key=lambda e: e.end).summary.split(" — ")[0].strip()).upper() if ended else ""
    order = sorted(names, key=lambda code: (code != last, code))
    return [f"{code} · {names[code]}" for code in order]


HELPER_SCRIPT = r'''#!/usr/bin/env python3
"""StudyBuddy recordings helper. Transcribes lecture audio on this machine with
whisper.cpp and posts the transcript to StudyBuddy; the audio never leaves.

    python3 studybuddy-helper.py --folder ~/Lectures --watch

Needs: ffmpeg, whisper-cli (whisper.cpp) and a model, e.g.
~/.cache/whisper-cpp/ggml-small.en.bin (set WHISPER_MODEL to another path).
Set STUDYBUDDY_URL and STUDYBUDDY_HELPER_TOKEN (from Settings on the StudyBuddy site).
"""
import argparse, json, os, subprocess, sys, tempfile, time, urllib.error, urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

AUDIO = (".m4a", ".mp3", ".wav", ".aiff", ".aif", ".caf", ".mp4", ".mov")
MODEL = Path(os.environ.get("WHISPER_MODEL", Path.home() / ".cache/whisper-cpp/ggml-small.en.bin"))


def duration_of(path):
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0",
                          str(path)], capture_output=True, text=True, check=True).stdout.strip()
    return float(out)


def transcribe(path):
    with tempfile.TemporaryDirectory() as tmp:
        wav = Path(tmp) / "audio.wav"
        subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-i", str(path), "-ar", "16000", "-ac", "1",
                        "-c:a", "pcm_s16le", str(wav)], check=True, capture_output=True, timeout=1800)
        out = subprocess.run(["whisper-cli", "-m", str(MODEL), "-f", str(wav), "-nt", "-np"],
                             check=True, capture_output=True, text=True, timeout=7200).stdout
    return "\n".join(line.strip() for line in out.splitlines() if line.strip())


def post(url, token, payload):
    req = urllib.request.Request(url.rstrip("/") + "/helper/transcript", data=json.dumps(payload).encode(),
                                 headers={"Authorization": "Bearer " + token, "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            return resp.status, json.loads(resp.read() or b"{}")
    except urllib.error.HTTPError as exc:
        return exc.code, json.loads(exc.read() or b"{}")


def save_state(state_file, state):
    """Whole or untouched: a stop mid-write must not cost the transcripts
    that are the helper's only memory."""
    tmp = state_file.with_name(state_file.name + ".tmp")
    tmp.write_text(json.dumps(state, indent=1))
    os.replace(tmp, state_file)


def handle(path, url, token, state):
    seconds = duration_of(path)
    mtime = datetime.fromtimestamp(path.stat().st_mtime, tz=timezone.utc)
    started = mtime - timedelta(seconds=seconds)
    pending = state.get(path.name) or {}
    if pending.get("transcript"):
        text = pending["transcript"]          # transcribed last time; only the upload is retried
    else:
        print(f"{path.name}: transcribing ({seconds/60:.0f} min)...", flush=True)
        text = transcribe(path)
        # Saved before the first upload attempt: a dropped connection or a
        # timeout must not cost the hour of transcription it took.
        state[path.name] = {"status": "pending", "transcript": text[:400_000]}
    payload = {"started_at": started.isoformat(), "duration_s": seconds, "filename": path.name,
               "text": text, "title": path.stem.rsplit("~", 1)[0]}     # a file pulled from Drive before 2026-10-01 has its id after the ~
    status, body = post(url, token, payload)
    if status == 409 and body.get("candidates") is not None:
        print("  StudyBuddy could not place it by time. Classes that day: " + ", ".join(body["candidates"]))
        if sys.stdin.isatty():
            code = input("  Course code for this recording (blank to skip): ").strip()
            if code:
                status, body = post(url, token, {**payload, "course_code": code})
    if status == 200:
        print(f"  filed under {body['course']} ({body['reason']})")
        state[path.name] = {"status": "done", "course": body["course"]}
    else:
        # Not done: the transcript is kept beside the state and the file is
        # tried again next scan, so a fixed token or a chosen course lands it.
        print(f"  not filed ({status}): {body.get('detail') or body}; will retry")
        state[path.name] = {"status": "pending", "last": status, "transcript": text[:400_000],
                            "candidates": body.get("candidates")}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--folder", default=str(Path.home() / "Lectures"))
    ap.add_argument("--watch", action="store_true", help="keep running and check every minute")
    args = ap.parse_args()
    url, token = os.environ.get("STUDYBUDDY_URL", ""), os.environ.get("STUDYBUDDY_HELPER_TOKEN", "")
    if not url or not token:
        sys.exit("set STUDYBUDDY_URL and STUDYBUDDY_HELPER_TOKEN (Settings on the StudyBuddy site)")
    if not MODEL.exists():
        sys.exit(f"whisper model missing: {MODEL}  (download from https://huggingface.co/ggerganov/whisper.cpp)")
    folder = Path(args.folder).expanduser()
    state_file = folder / ".studybuddy-helper.json"
    state = json.loads(state_file.read_text()) if state_file.exists() else {}
    while True:
        for path in sorted(p for p in folder.iterdir() if p.suffix.lower() in AUDIO
                           and (state.get(p.name) or {}).get("status") != "done"):
            if time.time() - path.stat().st_mtime < 120:
                continue            # still being written
            try:
                handle(path, url, token, state)
            except Exception as exc:
                print(f"{path.name}: failed: {type(exc).__name__}: {exc}")
            save_state(state_file, state)
        if not args.watch:
            return
        time.sleep(60)


if __name__ == "__main__":
    main()
'''
