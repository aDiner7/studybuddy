"""Turn a dropped lecture recording into a transcript filed under the right course.

Deliberately local. Everything that broke this term came from depending on
another product's internals -- NotebookLM's selectors, a note-taking app's
encrypted cache and paywalled transcripts. A recording on disk transcribed by a
local binary has no vendor, no tier, no UI to change underneath it.

The only genuinely hard part is deciding WHEN a recording started, because that
is what places it in a course: lectures.py matches on time. See started_at().
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
RECORDINGS_DIR = ROOT / "data" / "recordings"
TRANSCRIPT_DIR = ROOT / "data" / "cache" / "transcripts"

AUDIO_SUFFIXES = (".m4a", ".mp3", ".wav", ".aiff", ".aif", ".caf", ".mp4", ".mov")

# Where phone recordings arrive. Two sources, both watched, because they trade
# off differently:
#   - the Voice Memos library needs the iCloud > Voice Memos toggle on, but then
#     costs NOTHING per recording: stop recording and it is on the Mac.
#   - iCloud Drive needs a "Save to Files" tap each time, but works from any
#     recorder with no toggle.
# Watching both means neither has to be the only way in.
VOICE_MEMOS = (Path.home() /
               "Library/Group Containers/group.com.apple.VoiceMemos.shared/Recordings")
ICLOUD_DRIVE = (Path.home() / "Library/Mobile Documents/com~apple~CloudDocs/Lectures")
#   - the Shortcuts app's own iCloud container. "Save File" with a fixed
#     destination path resolves it INSIDE iCloud Drive/Shortcuts, never at the
#     root of iCloud Drive -- so the Record Lecture shortcut's "/Lectures/"
#     lands here, not in ICLOUD_DRIVE. Found 2026-09-02 by a ten-second test
#     recording that never reached ICLOUD_DRIVE. The container only syncs to
#     the Mac while iCloud > Shortcuts is on for both devices.
SHORTCUTS_INBOX = (Path.home() /
                   "Library/Mobile Documents/iCloud~is~workflow~my~workflows"
                   "/Documents/Lectures")
INBOXES = (VOICE_MEMOS, ICLOUD_DRIVE, SHORTCUTS_INBOX)
INBOX = ICLOUD_DRIVE          # kept: the README and older callers name it

# A leading timestamp in the filename wins over file times. Voice Memos names
# files by title, but a file copied between machines can carry a misleading
# mtime, and an explicit name is the one thing a human can correct.
# Two shapes: an explicit `2026-09-02T1630-...` a human typed, and the compact
# `20260902 163045` Voice Memos names its own files with -- which is the exact
# recording START, and so beats deriving it from mtime minus duration.
_STAMP = re.compile(
    r"^(\d{4})-(\d{2})-(\d{2})[T_ -](\d{2})[:.]?(\d{2})"
    r"|^(\d{4})(\d{2})(\d{2})[ _T-](\d{2})(\d{2})")


@dataclass(frozen=True)
class Recording:
    path: Path
    started_at: datetime
    duration: timedelta


def stamp_from_name(name: str) -> datetime | None:
    """Start time parsed from a filename like `2026-09-02T1630-phy.m4a`."""
    found = _STAMP.match(name)
    if not found:
        return None
    groups = [g for g in found.groups() if g is not None]
    if len(groups) != 5:
        return None
    year, month, day, hour, minute = (int(g) for g in groups)
    try:
        return datetime(year, month, day, hour, minute)
    except ValueError:
        return None


def started_at(path: Path, duration: timedelta, mtime: float,
               recorded_end: datetime | None = None) -> datetime:
    """When the recording BEGAN -- the value lectures.py matches a course on.

    Derived as (end) minus (duration), because a recorder writes the file out
    when you stop, so the end is what it records. Using it directly would place
    a 75-minute lecture an hour and a quarter late and match the wrong class,
    or nothing at all.

    The end is the file's embedded `creation_time` tag when there is one
    (an aware UTC datetime; Voice Memos stamps it at Stop), else the mtime --
    which is the end only if the file was saved right after Stop. A leading
    timestamp in the filename overrides both, since a name is the one thing a
    human can correct.

    Found 2026-09-05: Voice Memos' SHARE re-exports the audio and stamps the
    export time, so a memo shared to Drive two days after class carried a tag
    of the moment it was shared, not the lecture's end. The tag helps a
    recorder that copies the original file; it does not rescue a late Share.
    For those, the filename timestamp is the only route.

    The tag is ASSUMED to be the stop time. That is what Voice Memos writes
    (checked on four real files: tag equals mtime within ten seconds). A
    recorder that stamps the start instead would be placed one lecture-length
    early; the filename timestamp is the override for that.

    The subtraction is done on an instant (UTC, or a POSIX stamp), never on a
    local wall clock: on the night the clocks change, wall-clock arithmetic
    is an hour out.
    """
    named = stamp_from_name(path.name)
    if named:
        return named
    if recorded_end:
        return (recorded_end - duration).astimezone().replace(tzinfo=None)
    return datetime.fromtimestamp(mtime - duration.total_seconds())


def recorded_end_from_tag(text: str) -> datetime | None:
    """The `creation_time` tag ffprobe prints, as an aware UTC datetime, or None.

    ffprobe gives `2026-09-02T20:14:27.000000Z`. It stays aware so started_at
    can subtract the duration before going to local time. A tag before 2000 is
    the QuickTime epoch or an unset field, not a lecture, and is ignored so
    the mtime rule takes over.
    """
    text = text.strip()
    if not text:
        return None
    try:
        stamped = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None
    if stamped.year < 2000:
        return None
    if stamped.tzinfo is None:
        stamped = stamped.replace(tzinfo=timezone.utc)
    return stamped.astimezone(timezone.utc)


def is_audio(path: Path) -> bool:
    # `.16k.wav` is the ffmpeg intermediate a transcription run writes and
    # deletes. It was picked up as a second recording when two runs
    # overlapped, so it is refused by name whatever folder it sits in.
    return (path.suffix.lower() in AUDIO_SUFFIXES
            and not path.name.startswith(".")
            and not path.name.lower().endswith(".16k.wav"))


def transcript_slug(stem: str) -> str:
    """The slug a recording's transcript is filed under.

    Exported because the UPLOADER has to find that transcript again to know
    which course a recording belongs to. It used to guess at the filename and
    got both the extension and the name wrong, so every recording uploaded as
    UNMATCHED. One definition, used by both ends.
    """
    # Strip a leading timestamp: the path already starts with the date, and
    # `2026-08-31-2026-08-31t1630-lecture.txt` reads like a bug.
    trimmed = _STAMP.sub("", stem)
    return re.sub(r"[^A-Za-z0-9]+", "-", trimmed).strip("-").lower() or "lecture"


def transcript_path(course: str, started: datetime, stem: str,
                    root: Path = TRANSCRIPT_DIR) -> Path:
    """Where a transcript is filed. Course folder mirrors data/notes/."""
    return root / course / f"{started:%Y-%m-%d}-{transcript_slug(stem)}.txt"


def header(course: str, started: datetime, source: Path) -> str:
    """Provenance line. A transcript with no source is unauditable, and this
    text feeds notes and quizzes that Ari will rely on."""
    return (f"# {course} lecture transcript\n"
            f"# recorded {started:%Y-%m-%d %H:%M}\n"
            f"# source: {source.name}\n"
            f"# transcribed locally by whisper.cpp -- verbatim, not edited\n\n")


def icloud_placeholder(path: Path) -> Path | None:
    """The real file a `.name.icloud` stub stands for, else None.

    iCloud evicts file CONTENT while leaving a zero-byte stub behind, so a
    folder listing can show a recording that is not actually on this machine.
    Transcribing the stub would silently produce an empty transcript.
    """
    if path.suffix != ".icloud" or not path.name.startswith("."):
        return None
    return path.with_name(path.name[1:-len(".icloud")])


def pending(paths, done: set[str]) -> list[Path]:
    """Audio files not yet transcribed, oldest first so a backlog stays ordered."""
    fresh = [p for p in paths if is_audio(p) and p.name not in done]
    return sorted(fresh, key=lambda p: p.name)


# A lecture the phone actually caught runs 95-150 real words a minute on
# this term's transcripts. A recording it did not catch comes back as
# bracketed markers -- [SIDE CONVERSATION], [BLANK_AUDIO] -- and almost no
# words: tonight's ECO-1010 was 0 for 71 minutes. Twenty is far below any
# lecture and far above any failure.
MIN_WORDS_PER_MINUTE = 20
# No "[" inside a marker: with one allowed, each unmatched "[" rescanned to
# the end of the text, quadratic on a pasted transcript (Codex, 2026-09-29).
_MARKER = re.compile(r"\[[^\[\]]*\]")


def real_words(text: str) -> int:
    """Words whisper actually heard, with its bracketed markers removed."""
    return len(_MARKER.sub(" ", text).split())


def too_faint(text: str, duration: timedelta) -> bool:
    """Whether a transcript is too thin to be a lecture at all.

    Judged on the transcript, not the audio level: a quiet room with a
    clear voice transcribes fine, and a loud room full of chatter does not.
    """
    minutes = duration.total_seconds() / 60
    if minutes <= 0:
        return False
    return real_words(text) / minutes < MIN_WORDS_PER_MINUTE

