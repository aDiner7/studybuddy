"""Transcribe dropped lecture recordings and file them under the right course.

    Drop audio into data/recordings/, then:
    PYTHONPATH=src python scripts/transcribe_lectures.py
    PYTHONPATH=src python scripts/transcribe_lectures.py --dry-run

Exit codes: 0 = nothing new, 10 = transcripts written, 1 = error.

Transcription is local: whisper.cpp on this machine, no account, no tier,
and no speech service ever receives the audio. The recording is copied to
the student's own Google Drive afterwards, by scripts/upload_note_docs.py,
not by this script (see data/recordings/README.md).

A recording that cannot be matched to a class is transcribed anyway and filed
under UNMATCHED rather than discarded -- it may be a class whose schedule is
missing, and throwing away a lecture because the timetable is incomplete is the
worse failure.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from datetime import datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from build_dashboard import EXTRACT_DIR, class_events, load_extract  # noqa: E402
from studybuddy.lectures import Recording, match_recording         # noqa: E402
from studybuddy.platform import DirLock, find_tool                 # noqa: E402
from studybuddy.transcribe import (                                # noqa: E402
    INBOXES, MIN_WORDS_PER_MINUTE, RECORDINGS_DIR, TRANSCRIPT_DIR, header,
    icloud_placeholder, is_audio, pending, real_words, recorded_end_from_tag,
    started_at, too_faint, transcript_path,
)

ROOT = Path(__file__).resolve().parents[1]
DONE_FILE = ROOT / "data" / "cache" / "transcribed.json"
# The sweep at 20:00 and the WatchPaths job can run at the same moment. Two
# transcriptions of one file are only wasted minutes, but the second run
# also listed the first run's half-written WAV and filed it as a lecture.
LOCK_FILE = ROOT / "data" / "cache" / "transcribe.lock"
# Recordings whisper could not hear. Kept so the dashboard can say a lecture
# was DROPPED rather than silently never appearing.
DISCARD_FILE = ROOT / "data" / "cache" / "discarded-recordings.json"
WAV_DIR = ROOT / "data" / "cache" / "wav"
MODEL = Path(os.environ.get(
    "WHISPER_MODEL", Path.home() / ".cache/whisper-cpp/ggml-small.en.bin"))


def ingest_from_inbox(inbox: Path) -> int:
    """Copy new phone recordings out of iCloud Drive into data/recordings/.

    Copied rather than read in place: iCloud can evict a file's content
    mid-transcription, and `copy2` preserves mtime, which is what the start
    time is derived from.
    """
    if not inbox.exists():
        return 0
    try:
        entries = sorted(inbox.iterdir())
    except PermissionError:
        # macOS TCC. The Voice Memos library reports exists()==True and then
        # refuses iterdir(), so an unguarded walk crashes the whole nightly run
        # over an inbox that is merely unavailable. Skip it and carry on.
        print(f"  {inbox.name}: not readable (macOS privacy protection) -- skipping")
        return 0
    moved = 0
    for path in entries:
        real = icloud_placeholder(path)
        if real is not None:
            # Content is not on this machine yet. Ask for it and move on; the
            # next run picks it up rather than transcribing an empty stub.
            print(f"  {real.name}: not downloaded from iCloud yet, requesting")
            subprocess.run(["brctl", "download", str(real)],
                           capture_output=True, timeout=60, check=False)
            continue
        if not is_audio(path):
            continue
        target = RECORDINGS_DIR / path.name
        # A zero-byte target is a copy made before iCloud had downloaded the
        # content (a dataless file lists at full size and copies as nothing).
        # Take it again rather than let the stub keep the real one out.
        if target.exists() and target.stat().st_size > 0:
            continue
        shutil.copy2(path, target)          # copy2 keeps mtime
        print(f"  ingested {path.name} from iCloud Drive")
        moved += 1
    return moved


def pull_drive_inbox() -> int:
    """Fetch new recordings from the Drive inbox, or say why not.

    Never opens the consent browser: this runs under launchd, where a browser
    prompt would hang the job. A missing or too-narrow grant is a one-line
    hint pointing at `scripts/drive_inbox.py --authorise`.
    """
    from studybuddy.drive import drive_service
    from studybuddy.drive_inbox import INBOX_SCOPES, pull_inbox, token_has_readonly

    token = Path(os.getenv("GOOGLE_DRIVE_TOKEN_PATH", "./token-drive.json"))
    if not token_has_readonly(token):
        print("  Drive inbox: not authorised for reading -- run "
              "scripts/drive_inbox.py --authorise (opens a browser once)")
        return 0
    try:
        return len(pull_inbox(drive_service(INBOX_SCOPES)))
    except Exception as exc:                  # noqa: BLE001
        # Offline, token revoked, API off: none of these should stop the
        # local inboxes from being transcribed.
        print(f"  Drive inbox: skipped ({type(exc).__name__}: {exc})")
        return 0


def load_done() -> set[str]:
    try:
        return set(json.loads(DONE_FILE.read_text())["done"])
    except (OSError, ValueError, KeyError, TypeError):
        return set()


def record_discard(entry: dict) -> None:
    try:
        kept = json.loads(DISCARD_FILE.read_text())["discarded"]
    except (OSError, ValueError, KeyError, TypeError):
        kept = []
    kept = [e for e in kept if e.get("name") != entry["name"]] + [entry]
    DISCARD_FILE.parent.mkdir(parents=True, exist_ok=True)
    DISCARD_FILE.write_text(json.dumps({"discarded": kept}, indent=2))


def save_done(done: set[str]) -> None:
    DONE_FILE.parent.mkdir(parents=True, exist_ok=True)
    DONE_FILE.write_text(json.dumps({"done": sorted(done)}, indent=2))


def tool(name: str) -> str:
    """An absolute path to a command line tool, or "" when there is none.

    The scheduler hands a job a near-empty PATH, so a bare name does not
    resolve and every scheduled run failed with "No such file or directory:
    ffmpeg". Resolution lives in studybuddy.platform, for every tool alike.
    """
    return find_tool(name)


def probe(path: Path) -> tuple[timedelta, datetime | None]:
    """Length and embedded end time via one ffprobe call.

    The end is the container's `creation_time` tag, which Voice Memos writes
    at Stop; None when the recorder wrote none. Raises when the length cannot
    be established.

    It used to return zero on any failure. That was not "wrong but visible":
    a zero length makes started_at fall back to the file's mtime, which is
    when recording STOPPED -- so a 15:00 lecture was filed as the 16:30 one
    and the line printed a confident "[matched]" against the wrong course.
    A recording filed under the wrong class is worse than one left waiting.
    """
    binary = tool("ffprobe")
    if not binary:
        raise FileNotFoundError(
            "ffprobe not found -- install ffmpeg, or add its directory to "
            "TOOL_DIRS. Without it a recording cannot be placed in time.")
    out = subprocess.run(
        [binary, "-v", "error",
         "-show_entries", "format=duration:format_tags=creation_time",
         "-of", "default=noprint_wrappers=1", str(path)],
        capture_output=True, text=True, timeout=60, check=True).stdout
    fields = dict(line.split("=", 1) for line in out.splitlines() if "=" in line)
    return (timedelta(seconds=float(fields["duration"])),
            recorded_end_from_tag(fields.get("TAG:creation_time", "")))


def duration_of(path: Path) -> timedelta:
    return probe(path)[0]


def intermediate_wav(path: Path) -> Path:
    """Where the 16 kHz WAV for a recording is written: OUTSIDE the recordings
    folder, so no listing of that folder can ever mistake it for a lecture."""
    return WAV_DIR / (path.stem + ".16k.wav")


def transcribe(path: Path) -> str:
    """16 kHz mono WAV through whisper.cpp. Raises on failure; the caller
    records nothing for that file so it is retried next run."""
    wav = intermediate_wav(path)
    wav.parent.mkdir(parents=True, exist_ok=True)
    try:
        subprocess.run(
            [tool("ffmpeg") or "ffmpeg", "-loglevel", "error", "-y", "-i", str(path),
             "-ar", "16000", "-ac", "1", "-c:a", "pcm_s16le", str(wav)],
            check=True, capture_output=True, timeout=1800)
        out = subprocess.run(
            [tool("whisper-cli") or "whisper-cli", "-m", str(MODEL),
             "-f", str(wav), "-nt", "-np"],
            check=True, capture_output=True, text=True, timeout=7200).stdout
        return "\n".join(line.strip() for line in out.splitlines() if line.strip())
    finally:
        wav.unlink(missing_ok=True)


def sessions():
    found = []
    for path in sorted(EXTRACT_DIR.glob("*.json")):
        extract = load_extract(path.stem)
        if extract:
            found.extend(class_events(extract, path.stem))
    return [s for s in found if not s.all_day]


def main() -> int:
    lock = DirLock(LOCK_FILE)
    if lock.acquire():
        # Whatever the other run finds is exactly what this one would find.
        print("another transcription run holds the lock -- yielding")
        return 0
    try:
        return _run()
    finally:
        lock.release()


def _run() -> int:
    if not MODEL.exists():
        print(f"whisper model missing: {MODEL}\n"
              "  download from https://huggingface.co/ggerganov/whisper.cpp")
        return 1
    RECORDINGS_DIR.mkdir(parents=True, exist_ok=True)

    for inbox in INBOXES:
        ingest_from_inbox(inbox)            # copied files fall through below
    pull_drive_inbox()                      # any phone; pulled files likewise

    done = load_done()
    todo = pending(RECORDINGS_DIR.iterdir(), done)
    if not todo:
        watched = ", ".join(str(i) for i in INBOXES if i.exists()) or "none present"
        print(f"no new recordings in {RECORDINGS_DIR.relative_to(ROOT)}\n"
              f"  watching: {watched}")
        return 0

    timetable = sessions()
    written = 0
    for path in todo:
        try:
            length, ended = probe(path)
        except (subprocess.CalledProcessError, subprocess.TimeoutExpired) as exc:
            # One unreadable file (an empty copy, a truncated upload) used to
            # end the run here, and the lecture queued behind it was never
            # reached. Leave it out of the done-list so it is retried.
            print(f"{path.name}: SKIPPED -- ffprobe could not read it "
                  f"({type(exc).__name__}); will retry next run")
            continue
        began = started_at(path, length, path.stat().st_mtime, ended)
        match = match_recording(Recording(path.name, path.stem, began), timetable)
        course = match.course if match else "UNMATCHED"
        where = "matched" if match else "no class at that time -- filed as UNMATCHED"
        print(f"{path.name}: {began:%a %d %b %H:%M} ({length}) -> {course} [{where}]")

        if "--dry-run" in sys.argv:
            continue
        try:
            text = transcribe(path)
        except Exception as exc:                  # noqa: BLE001
            print(f"  FAILED: {type(exc).__name__}: {exc} -- will retry next run")
            continue
        if too_faint(text, length):
            # Nothing to write notes from. Filing it would have the morning
            # run produce a page of notes about nothing; dropping it silently
            # would look like the recording never arrived. Record it so the
            # dashboard can say what happened.
            minutes = length.total_seconds() / 60
            words = real_words(text)
            record_discard({
                "name": path.name, "course": course, "started": began.isoformat(),
                "minutes": round(minutes, 1), "words": words,
                "words_per_minute": round(words / minutes, 1),
                "floor": MIN_WORDS_PER_MINUTE,
                "discarded_at": datetime.now().replace(microsecond=0).isoformat(),
            })
            print(f"  DISCARDED: too faint -- {words} real words in "
                  f"{minutes:.0f} min, floor is {MIN_WORDS_PER_MINUTE}/min")
            done.add(path.name)
            written += 1          # the done-list changed; save it
            continue
        out = transcript_path(course, began, path.stem)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(header(course, began, path) + text + "\n")
        print(f"  -> {out.relative_to(ROOT)} ({len(text.split())} words)")
        done.add(path.name)
        written += 1

    if written and "--dry-run" not in sys.argv:
        save_done(done)
    return 10 if written else 0


if __name__ == "__main__":
    raise SystemExit(main())
