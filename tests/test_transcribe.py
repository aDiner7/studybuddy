"""Placing a dropped lecture recording.

The crux is WHEN a recording started, because that is what decides which course
it belongs to -- lectures.py matches on time. Get it wrong and a lecture is
filed under the wrong class, or silently under none.
"""
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from studybuddy.transcribe import (
    header, is_audio, pending, stamp_from_name, started_at, transcript_path,
)


def test_start_is_derived_by_subtracting_duration_from_the_last_write():
    """A recorder writes the file when you STOP, so mtime is the end. Using it
    directly would place a 75-minute lecture an hour and a quarter late."""
    end = datetime(2026, 9, 2, 17, 45)
    got = started_at(Path("lecture.m4a"), timedelta(minutes=75), end.timestamp())
    assert got == datetime(2026, 9, 2, 16, 30)


def test_a_timestamp_in_the_filename_overrides_file_times():
    """A copied file can carry an mtime from the copy, not the recording."""
    wrong_mtime = datetime(2027, 1, 1, 9, 0).timestamp()
    got = started_at(Path("2026-09-02T1630-phy.m4a"), timedelta(minutes=75), wrong_mtime)
    assert got == datetime(2026, 9, 2, 16, 30)


@pytest.mark.parametrize("name,expected", [
    ("2026-09-02T1630-phy.m4a", datetime(2026, 9, 2, 16, 30)),
    ("2026-09-02_16:30 lecture.m4a", datetime(2026, 9, 2, 16, 30)),
    ("2026-09-02 1630.m4a", datetime(2026, 9, 2, 16, 30)),
])
def test_supported_filename_stamp_shapes(name, expected):
    assert stamp_from_name(name) == expected


@pytest.mark.parametrize("name", [
    "lecture.m4a", "phy-1021.m4a", "2026-13-45T9999-bad.m4a", "",
])
def test_an_unparseable_or_impossible_name_falls_back_rather_than_crashing(name):
    assert stamp_from_name(name) is None


def test_audio_files_are_recognised_and_others_ignored():
    assert is_audio(Path("a.m4a")) and is_audio(Path("b.WAV"))
    assert not is_audio(Path("notes.txt")) and not is_audio(Path("deck.pdf"))


def test_hidden_files_are_never_treated_as_recordings():
    """macOS scatters ._ and .DS_Store files through any folder."""
    assert not is_audio(Path("._lecture.m4a")) and not is_audio(Path(".DS_Store"))


def test_already_transcribed_recordings_are_not_redone():
    paths = [Path("a.m4a"), Path("b.m4a")]
    assert pending(paths, done={"a.m4a"}) == [Path("b.m4a")]


def test_a_backlog_is_processed_oldest_first():
    paths = [Path("2026-09-09-c.m4a"), Path("2026-09-02-a.m4a"), Path("2026-09-04-b.m4a")]
    assert [p.name[:10] for p in pending(paths, set())] == [
        "2026-09-02", "2026-09-04", "2026-09-09"]


def test_the_transcript_path_mirrors_the_notes_layout(tmp_path):
    got = transcript_path("PHY-1021", datetime(2026, 9, 2, 16, 30),
                          "Voice Memo 3", root=tmp_path)
    assert got == tmp_path / "PHY-1021" / "2026-09-02-voice-memo-3.txt"


def test_a_nameless_recording_still_gets_a_usable_path(tmp_path):
    got = transcript_path("PHY-1021", datetime(2026, 9, 2, 16, 30), "!!!", root=tmp_path)
    assert got.name == "2026-09-02-lecture.txt"


def test_the_transcript_carries_its_provenance():
    """This text feeds notes and quizzes Ari relies on; an unattributed
    transcript is unauditable."""
    text = header("PHY-1021", datetime(2026, 9, 2, 16, 30), Path("memo.m4a"))
    assert "PHY-1021" in text and "2026-09-02 16:30" in text
    assert "memo.m4a" in text and "verbatim" in text


def test_a_timestamped_filename_does_not_duplicate_the_date_in_the_path(tmp_path):
    """`2026-08-31-2026-08-31t1630-lecture.txt` reads like a bug."""
    got = transcript_path("PHY-1021", datetime(2026, 8, 31, 16, 30),
                          "2026-08-31T1630-lecture", root=tmp_path)
    assert got.name == "2026-08-31-lecture.txt"


def test_an_icloud_stub_is_recognised_as_a_not_yet_downloaded_recording():
    """iCloud evicts file CONTENT and leaves a zero-byte stub. Transcribing the
    stub would silently produce an empty transcript."""
    from studybuddy.transcribe import icloud_placeholder
    got = icloud_placeholder(Path("/x/.lecture.m4a.icloud"))
    assert got == Path("/x/lecture.m4a")


def test_a_normal_file_is_not_an_icloud_stub():
    from studybuddy.transcribe import icloud_placeholder
    assert icloud_placeholder(Path("/x/lecture.m4a")) is None
    assert icloud_placeholder(Path("/x/notes.icloud")) is None   # not dot-prefixed


@pytest.mark.parametrize("name,expected", [
    # Voice Memos names its own files with the exact recording start.
    ("20260902 163045.m4a", datetime(2026, 9, 2, 16, 30)),
    ("20260902_1630 lecture.m4a", datetime(2026, 9, 2, 16, 30)),
])
def test_the_voice_memos_filename_shape_is_understood(name, expected):
    assert stamp_from_name(name) == expected


def test_both_inboxes_are_watched():
    """Voice Memos costs nothing per recording but needs an iCloud toggle;
    iCloud Drive needs a tap but no toggle. Neither should be the only way in."""
    from studybuddy.transcribe import ICLOUD_DRIVE, INBOXES, VOICE_MEMOS
    assert VOICE_MEMOS in INBOXES and ICLOUD_DRIVE in INBOXES


def test_an_unreadable_inbox_is_skipped_rather_than_crashing_the_run(capsys):
    """macOS TCC: the Voice Memos library reports exists()==True and then
    refuses iterdir(). An unguarded walk would kill the whole nightly run over
    an inbox that is merely unavailable."""
    import sys
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
    from transcribe_lectures import ingest_from_inbox

    class FakeInbox:
        name = "Recordings"
        def exists(self): return True
        def iterdir(self): raise PermissionError(1, "Operation not permitted")

    assert ingest_from_inbox(FakeInbox()) == 0
    assert "not readable" in capsys.readouterr().out


def test_the_shortcuts_containers_lectures_folder_is_watched():
    """Save File's fixed destination is relative to iCloud Drive/Shortcuts,
    which is the Shortcuts app's iCloud container -- not a folder under
    com~apple~CloudDocs. A ten-second test recording on 2026-09-02 proved it:
    the phone showed /Lectures/, the Mac's iCloud Drive/Lectures stayed empty."""
    from studybuddy.transcribe import INBOXES, SHORTCUTS_INBOX
    assert SHORTCUTS_INBOX in INBOXES
    assert "iCloud~is~workflow~my~workflows" in str(SHORTCUTS_INBOX)
    assert SHORTCUTS_INBOX.name == "Lectures"


def test_the_tools_are_found_by_absolute_path():
    """launchd hands a job a near-empty PATH, so a bare command name does not
    resolve: every scheduled run failed with "No such file or directory:
    ffmpeg" while the same command worked in a shell."""
    import sys, pathlib
    sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "scripts"))
    from transcribe_lectures import tool
    import os
    for name in ("ffprobe", "ffmpeg"):
        found = tool(name)
        assert os.path.isabs(found), f"{name} did not resolve to a path"


def test_a_missing_ffprobe_raises_instead_of_guessing_a_duration():
    """It used to return zero, which made started_at fall back to the file's
    mtime -- when recording STOPPED. A 15:00 lecture was filed as the 16:30
    class, with a confident "[matched]" printed against the wrong course."""
    import sys, pathlib, shutil, pytest
    sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "scripts"))
    import transcribe_lectures as t

    from studybuddy import platform
    real_dirs, real_which = platform.tool_dirs, shutil.which
    platform.tool_dirs = lambda: ()
    shutil.which = lambda name: None
    try:
        with pytest.raises(FileNotFoundError):
            t.duration_of(pathlib.Path("whatever.m4a"))
    finally:
        platform.tool_dirs, shutil.which = real_dirs, real_which


def test_the_transcript_slug_is_shared_with_the_uploader():
    """The uploader has to find a recording's transcript again to know which
    course it belongs to. It guessed at the filename -- wrong extension AND
    wrong name -- so every recording uploaded as UNMATCHED even when its
    transcript had matched a class."""
    from datetime import datetime
    from studybuddy.transcribe import transcript_path, transcript_slug

    slug = transcript_slug("New Recording 47")
    assert slug == "new-recording-47"
    path = transcript_path("POL-1101", datetime(2026, 8, 31, 15, 1), "New Recording 47")
    assert path.name == "2026-08-31-new-recording-47.txt"
    # The uploader's lookup is "does the transcript stem END with the slug".
    assert path.stem.endswith(slug)


def test_a_leading_timestamp_is_not_repeated_in_the_slug():
    from studybuddy.transcribe import transcript_slug
    assert transcript_slug("2026-08-31T1630-lecture") == "lecture"


def test_the_ffmpeg_intermediate_is_never_offered_as_a_recording():
    """Two runs overlapped on 2 September: the sweep was mid-transcription
    with `New Recording 52.16k.wav` on disk, and the watch job listed the
    folder and transcribed that WAV as a second lecture."""
    paths = [Path("New Recording 52.m4a"), Path("New Recording 52.16k.wav")]
    assert pending(paths, set()) == [Path("New Recording 52.m4a")]


def test_the_intermediate_wav_lives_outside_the_recordings_folder():
    import sys
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
    from studybuddy.transcribe import RECORDINGS_DIR
    from transcribe_lectures import intermediate_wav
    wav = intermediate_wav(RECORDINGS_DIR / "New Recording 52.m4a")
    assert RECORDINGS_DIR not in wav.parents
    assert wav.suffix == ".wav"


def test_a_second_run_yields_while_the_first_holds_the_lock(tmp_path, capsys):
    """The lock is a directory holding a live pid, the same shape as the
    sweep's: fcntl.flock does not exist on Windows."""
    import os, sys
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
    import transcribe_lectures as tl
    tl.LOCK_FILE = tmp_path / "transcribe.lock"
    tl.LOCK_FILE.mkdir()
    (tl.LOCK_FILE / "pid").write_text(str(os.getpid()))    # this process: alive
    assert tl.main() == 0
    assert "another transcription run" in capsys.readouterr().out
    assert (tl.LOCK_FILE / "pid").read_text() == str(os.getpid()), "the holder's lock is untouched"


def test_bracketed_markers_are_not_words():
    from studybuddy.transcribe import real_words
    assert real_words("[SIDE CONVERSATION] [BLANK_AUDIO] hello there [Music]") == 2
    assert real_words("[SIDE CONVERSATION] " * 40) == 0


@pytest.mark.parametrize("words,minutes,faint", [
    (0, 71, True),        # tonight's ECO-1010: every line a marker
    (19 * 60, 60, True),  # just under the floor
    (20 * 60, 60, False), # exactly the floor is kept
    (140 * 60, 60, False),
    (5, 0, False),        # a zero-length file is not judged faint
])
def test_a_transcript_is_faint_below_the_words_per_minute_floor(words, minutes, faint):
    from studybuddy.transcribe import too_faint
    text = "word " * words
    assert too_faint(text, timedelta(minutes=minutes)) is faint


def test_the_embedded_end_time_beats_the_file_mtime():
    """Voice Memos writes a creation_time tag INTO the file at Stop. A copy
    of the ORIGINAL file made days later keeps that tag while its mtime
    becomes the copy. Without the tag the lecture would be filed at (today
    minus duration); with it, at the real start. (Voice Memos' Share is a
    re-export and re-stamps; the tag does not help there -- see started_at.)"""
    from datetime import timezone
    from studybuddy.transcribe import started_at
    saved_days_later = datetime(2026, 9, 5, 10, 50).timestamp()
    ended = datetime(2026, 9, 2, 17, 45).astimezone(timezone.utc)
    got = started_at(Path("New Recording 53.m4a"), timedelta(minutes=75),
                     saved_days_later, recorded_end=ended)
    assert got == datetime(2026, 9, 2, 16, 30)


def test_a_filename_stamp_still_wins_over_the_embedded_end_time():
    """The name is the one thing a human can correct."""
    from datetime import timezone
    from studybuddy.transcribe import started_at
    got = started_at(Path("2026-09-02T1630-phy.m4a"), timedelta(minutes=75),
                     datetime(2027, 1, 1).timestamp(),
                     recorded_end=datetime(2027, 6, 1, 12, 0, tzinfo=timezone.utc))
    assert got == datetime(2026, 9, 2, 16, 30)


def test_without_an_embedded_end_time_the_mtime_rule_is_unchanged():
    from studybuddy.transcribe import started_at
    end = datetime(2026, 9, 2, 17, 45)
    got = started_at(Path("lecture.m4a"), timedelta(minutes=75), end.timestamp(),
                     recorded_end=None)
    assert got == datetime(2026, 9, 2, 16, 30)


def test_the_creation_time_tag_is_read_as_an_aware_utc_instant():
    """ffprobe prints the tag as 2026-09-02T20:14:27.000000Z. It is kept aware
    so the duration is subtracted on an instant, not a local wall clock."""
    from datetime import timezone
    from studybuddy.transcribe import recorded_end_from_tag
    got = recorded_end_from_tag("2026-09-02T20:14:27.000000Z")
    assert got == datetime(2026, 9, 2, 20, 14, 27, tzinfo=timezone.utc)
    assert got.tzinfo is not None


def test_a_recording_that_spans_the_clock_change_is_placed_on_the_instant():
    """New York, 1 Nov 2026: 02:00 EDT becomes 01:00 EST. A two-hour recording
    that stops at 02:30 EST started at 01:30 EDT. Wall-clock subtraction says
    00:30, which is the wrong class. Both the tag route and the mtime route
    must agree on 01:30."""
    import os, time
    from datetime import timezone
    from studybuddy.transcribe import started_at
    ended = datetime(2026, 11, 1, 7, 30, tzinfo=timezone.utc)   # 02:30 EST
    two_hours = timedelta(hours=2)
    saved_tz = os.environ.get("TZ")
    os.environ["TZ"] = "America/New_York"
    time.tzset()
    try:
        by_tag = started_at(Path("x.m4a"), two_hours, 0.0, recorded_end=ended)
        by_mtime = started_at(Path("x.m4a"), two_hours, ended.timestamp())
    finally:
        if saved_tz is None:
            del os.environ["TZ"]
        else:
            os.environ["TZ"] = saved_tz
        time.tzset()
    assert by_tag == datetime(2026, 11, 1, 1, 30)
    assert by_mtime == datetime(2026, 11, 1, 1, 30)


@pytest.mark.parametrize("tag", ["", "   ", "not a date", "1904-01-01T00:00:00.000000Z"])
def test_a_missing_or_bogus_creation_time_tag_is_ignored(tag):
    """Some encoders write the QuickTime epoch or nothing at all. Either must
    fall back to mtime, never place a lecture in 1904."""
    from studybuddy.transcribe import recorded_end_from_tag
    assert recorded_end_from_tag(tag) is None


def _script_module():
    import sys
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
    import transcribe_lectures as tl
    return tl


def test_an_empty_copy_is_replaced_on_the_next_ingest(tmp_path, monkeypatch):
    """A file copied out of iCloud before its content had downloaded lands as
    zero bytes, and `target.exists()` then kept the real one out forever."""
    tl = _script_module()
    inbox = tmp_path / "inbox"
    inbox.mkdir()
    (inbox / "clip.m4a").write_bytes(b"real audio bytes")
    monkeypatch.setattr(tl, "RECORDINGS_DIR", tmp_path / "recordings")
    tl.RECORDINGS_DIR.mkdir()
    (tl.RECORDINGS_DIR / "clip.m4a").write_bytes(b"")

    assert tl.ingest_from_inbox(inbox) == 1
    assert (tl.RECORDINGS_DIR / "clip.m4a").read_bytes() == b"real audio bytes"


def test_a_recording_ffprobe_cannot_read_is_skipped_not_fatal(tmp_path, monkeypatch, capsys):
    """Two zero-byte test clips sorted ahead of the day's lecture, ffprobe
    failed on the first, and the traceback ended the run before the lecture
    was reached -- on every fire for a day. One bad file must not block
    the queue behind it."""
    import subprocess
    from datetime import timedelta
    tl = _script_module()
    model = tmp_path / "model.bin"
    model.write_bytes(b"x")
    recordings = tmp_path / "recordings"
    recordings.mkdir()
    (recordings / "Audio Recording bad.m4a").write_bytes(b"")
    (recordings / "New Recording 55.m4a").write_bytes(b"audio")
    monkeypatch.setattr(tl, "MODEL", model)
    monkeypatch.setattr(tl, "LOCK_FILE", tmp_path / "transcribe.lock")
    monkeypatch.setattr(tl, "RECORDINGS_DIR", recordings)
    monkeypatch.setattr(tl, "INBOXES", ())
    monkeypatch.setattr(tl, "pull_drive_inbox", lambda: 0)
    monkeypatch.setattr(tl, "load_done", lambda: set())
    monkeypatch.setattr(tl, "sessions", lambda: [])
    monkeypatch.setattr(tl.sys, "argv", ["transcribe_lectures.py", "--dry-run"])

    def probe(path):
        if path.stat().st_size == 0:
            raise subprocess.CalledProcessError(1, ["ffprobe", str(path)])
        return timedelta(minutes=78), None
    monkeypatch.setattr(tl, "probe", probe)

    assert tl.main() == 0
    out = capsys.readouterr().out
    assert "Audio Recording bad.m4a" in out and "SKIPPED" in out
    assert "New Recording 55.m4a" in out and "UNMATCHED" in out


def test_real_words_is_linear_on_unmatched_brackets():
    """A pasted transcript is anyone's text: forty thousand '[' with no ']'
    once took 0.4 s, and doubling it quadrupled that (Codex, 2026-09-29)."""
    import time as _time
    from studybuddy.transcribe import real_words
    start = _time.perf_counter()
    assert real_words("[" * 400_000 + " word") == 2     # quadratic, this took about 40 s
    assert _time.perf_counter() - start < 5, "a generous bound: this catches the quadratic, not a slow machine"
    assert real_words("a [BLANK_AUDIO] b [SIDE CONVERSATION] c") == 3
    # A marker holds no "[": a nested one strips its inner part only. Whisper
    # never nests, so this moves no real lecture's count.
    assert real_words("[a [b] c]") == 2
