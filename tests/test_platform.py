"""StudyBuddy runs on Windows as well as a Mac (decision 2026-09-07).

The Windows branches cannot execute on the machine that writes them, so each
is pinned by what it would run: the command line, the hint, the path. The
CI matrix executes the same tests on windows-latest.
"""
import os
import subprocess
import sys
from pathlib import Path

import pytest

from studybuddy import platform


def test_the_venv_interpreter_is_where_each_platform_puts_it(monkeypatch):
    root = Path("/repo")
    monkeypatch.setattr(platform, "IS_WINDOWS", False)
    assert platform.venv_python(root) == root / ".venv" / "bin" / "python"
    monkeypatch.setattr(platform, "IS_WINDOWS", True)
    assert platform.venv_python(root) == root / ".venv" / "Scripts" / "python.exe"


def test_a_tool_off_PATH_is_found_in_the_platform_directories(tmp_path, monkeypatch):
    """The scheduler hands a job an empty PATH; the fallback directories are
    what let it find ffmpeg, node and tesseract anyway."""
    exe = tmp_path / ("hammer.exe" if platform.IS_WINDOWS else "hammer")
    exe.write_text("")
    exe.chmod(0o755)
    monkeypatch.setenv("PATH", "")
    monkeypatch.setattr(platform, "tool_dirs", lambda: (str(tmp_path),))
    assert platform.find_tool("hammer") == str(exe)
    assert platform.find_tool("anvil") == ""


def test_the_windows_directories_come_from_the_environment(monkeypatch):
    monkeypatch.setenv("ProgramFiles", r"D:\PF")
    monkeypatch.setenv("LOCALAPPDATA", r"D:\Local")
    dirs = platform._windows_tool_dirs()
    assert os.path.join(r"D:\PF", "nodejs") in dirs
    assert os.path.join(r"D:\PF", "Tesseract-OCR") in dirs
    assert any(d.startswith(r"D:\Local") for d in dirs)


def test_install_hints_speak_the_platforms_package_manager(monkeypatch):
    monkeypatch.setattr(platform, "IS_WINDOWS", False)
    assert platform.install_hint("tesseract") == "brew install tesseract"
    monkeypatch.setattr(platform, "IS_WINDOWS", True)
    assert platform.install_hint("tesseract").startswith("winget install")
    # Tectonic is not on winget: the hint is the release download, not a lie.
    assert "github.com/tectonic-typesetting" in platform.install_hint("tectonic")
    assert platform.install_hint("unheard-of") == "install unheard-of"


def test_a_windows_notification_is_a_powershell_toast_with_the_text_escaped(monkeypatch):
    calls = []
    monkeypatch.setattr(platform, "IS_MAC", False)
    monkeypatch.setattr(platform, "IS_WINDOWS", True)
    monkeypatch.setattr(subprocess, "run", lambda argv, **kw: calls.append(argv))
    platform.notify("StudyBuddy", "Ari's <deadline> moved & so did you")
    (argv,) = calls
    assert argv[0] == "powershell"
    script = argv[-1]
    assert "ToastNotificationManager" in script
    assert "Ari''s &lt;deadline&gt; moved &amp; so did you" in script
    assert "<deadline>" not in script


def test_a_mac_notification_is_osascript(monkeypatch):
    calls = []
    monkeypatch.setattr(platform, "IS_MAC", True)
    monkeypatch.setattr(platform, "IS_WINDOWS", False)
    monkeypatch.setattr(subprocess, "run", lambda argv, **kw: calls.append(argv))
    platform.notify("StudyBuddy", "hello")
    assert calls[0][0] == "osascript"


def test_a_failing_notification_never_raises(monkeypatch):
    def boom(*a, **k):
        raise OSError("no powershell here")
    monkeypatch.setattr(subprocess, "run", boom)
    platform.notify("StudyBuddy", "hello")          # cosmetics must not fail a sweep


def test_open_file_uses_the_desktop_of_the_platform(monkeypatch, tmp_path):
    calls = []
    monkeypatch.setattr(subprocess, "run", lambda argv, **kw: calls.append(argv))
    monkeypatch.setattr(platform, "IS_WINDOWS", False)
    monkeypatch.setattr(platform, "IS_MAC", True)
    platform.open_file(tmp_path / "d.html")
    assert calls == [["open", str(tmp_path / "d.html")]]
    calls.clear()
    monkeypatch.setattr(platform, "IS_WINDOWS", True)
    opened = []
    monkeypatch.setattr(os, "startfile", lambda p: opened.append(p), raising=False)
    platform.open_file(tmp_path / "d.html")
    assert opened == [str(tmp_path / "d.html")] and calls == []


def test_pid_alive_tells_this_process_from_a_dead_one():
    assert platform.pid_alive(os.getpid())
    assert not platform.pid_alive(2 ** 22 + 12345)    # above any real pid table
    assert not platform.pid_alive(0)


def test_the_dir_lock_refuses_a_live_holder_and_takes_over_a_dead_one(tmp_path, capsys):
    path = tmp_path / "x.lock"
    first = platform.DirLock(path)
    assert first.acquire() == 0 and first.held
    second = platform.DirLock(path)
    assert second.acquire() == os.getpid(), "refused: the holder is alive"
    assert not second.held
    first.release()
    assert not path.exists()

    path.mkdir()
    (path / "pid").write_text(str(2 ** 22 + 12345))    # a crash left this behind
    third = platform.DirLock(path)
    assert third.acquire() == 0
    assert "stale lock" in capsys.readouterr().out
    assert (path / "pid").read_text() == str(os.getpid())
    third.release()


def test_a_legacy_flock_file_at_the_lock_path_is_not_a_holder(tmp_path):
    """Before 2026-09-07 transcribe.lock was a regular file held by flock. An
    upgraded Mac has that file on disk; treating it as a live lock would
    silently stop transcription forever."""
    path = tmp_path / "transcribe.lock"
    path.write_text("")
    lock = platform.DirLock(path)
    assert lock.acquire() == 0
    assert path.is_dir() and (path / "pid").read_text() == str(os.getpid())
    lock.release()


def test_release_never_removes_a_lock_that_is_no_longer_ours(tmp_path):
    path = tmp_path / "x.lock"
    lock = platform.DirLock(path)
    assert lock.acquire() == 0
    (path / "pid").write_text("424242")           # another process took over
    lock.release()
    assert path.exists() and (path / "pid").read_text() == "424242"


def test_the_lock_is_published_with_its_pid_and_nothing_is_left_behind(tmp_path):
    path = tmp_path / "x.lock"
    lock = platform.DirLock(path)
    lock.acquire()
    assert sorted(p.name for p in tmp_path.iterdir()) == ["x.lock"], "no staging dir survives"
    lock.release()
    assert list(tmp_path.iterdir()) == []


def test_the_stale_message_goes_where_the_caller_says(tmp_path):
    import io
    path = tmp_path / "x.lock"
    path.mkdir()
    (path / "pid").write_text(str(2 ** 22 + 12345))
    out = io.StringIO()
    lock = platform.DirLock(path, out=out)
    assert lock.acquire() == 0
    assert "stale lock" in out.getvalue()
    lock.release()


def test_a_stale_lock_is_taken_over_by_one_process_at_a_time(tmp_path):
    """Two runs that both read a dead pid must not both win: while one holds
    the takeover token the other is refused, and a token left by a crash is
    ignored once it is old."""
    import time
    path = tmp_path / "x.lock"
    path.mkdir()
    (path / "pid").write_text(str(2 ** 22 + 12345))
    token = tmp_path / "x.lock.takeover"
    token.write_text("")
    refused = platform.DirLock(path)
    assert refused.acquire() == -1 and not refused.held
    assert path.exists() and token.exists(), "a fresh token means someone else is mid-takeover"

    old = time.time() - platform.DirLock.TAKEOVER_STALE_SECONDS - 5
    os.utime(token, (old, old))
    second = platform.DirLock(path)
    assert second.acquire() == -1, "the stale token is cleared, the caller tries again next run"
    assert not token.exists()
    third = platform.DirLock(path)
    assert third.acquire() == 0
    assert (path / "pid").read_text() == str(os.getpid())
    assert sorted(p.name for p in tmp_path.iterdir()) == ["x.lock"], "no token, staging or retired dir left"
    third.release()


def test_the_dir_lock_releases_on_exit(tmp_path):
    path = tmp_path / "x.lock"
    with platform.DirLock(path) as lock:
        assert lock.acquire() == 0
        assert path.exists()
    assert not path.exists()


@pytest.mark.skipif(sys.platform != "win32", reason="the toast itself needs Windows")
def test_the_toast_script_is_valid_powershell():
    """On the Windows runner, actually hand the script to PowerShell. A toast
    on a headless runner may not show, but a syntax error would surface."""
    done = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command",
                           platform._toast_script("StudyBuddy", "CI says hello")],
                          capture_output=True, text=True, timeout=60)
    assert "ParserError" not in done.stderr
