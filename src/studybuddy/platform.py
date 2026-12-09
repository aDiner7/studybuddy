"""The four things StudyBuddy does that differ between a Mac and a Windows PC.

Decision 2026-09-07: StudyBuddy runs natively on Windows. Everything the core does
-- Canvas, SQLite, extraction, Docs -- is plain Python and never cared. What
cared was the plumbing around it: how a job is scheduled, how a notification
is raised, how a tool is found when the scheduler hands the job a bare PATH,
and how a file is opened. All of it lives here, so no other module asks
`sys.platform` and the scheduler-specific code is in one place to test.

Everything here is best-effort where it can be. A notification that fails
must never fail the sweep that raised it.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

IS_WINDOWS = sys.platform == "win32"
IS_MAC = sys.platform == "darwin"


def venv_python(root: Path) -> Path:
    """The interpreter inside the repo's .venv, wherever this platform puts it."""
    if IS_WINDOWS:
        return root / ".venv" / "Scripts" / "python.exe"
    return root / ".venv" / "bin" / "python"


# Where tools live when PATH does not say. A scheduler (launchd, Task
# Scheduler) hands a job a near-empty environment, so `which` finds nothing
# and every scheduled run failed with "No such file or directory: ffmpeg"
# while the same command worked in a shell.
_POSIX_TOOL_DIRS = ("/opt/homebrew/bin", "/usr/local/bin", "/usr/bin", "/bin",
                    "/opt/local/bin")


def _windows_tool_dirs() -> tuple[str, ...]:
    env = os.environ
    programs = env.get("ProgramFiles", r"C:\Program Files")
    local = env.get("LOCALAPPDATA", "")
    return tuple(d for d in (
        os.path.join(programs, "nodejs"),
        os.path.join(programs, "Tesseract-OCR"),
        os.path.join(programs, "ffmpeg", "bin"),
        os.path.join(local, "Programs", "Tectonic") if local else "",
        os.path.join(local, "Microsoft", "WinGet", "Links") if local else "",
    ) if d)


def tool_dirs() -> tuple[str, ...]:
    return _windows_tool_dirs() if IS_WINDOWS else _POSIX_TOOL_DIRS


def find_tool(name: str) -> str:
    """An absolute path to a command line tool, or "" when there is none.

    PATH first so a version manager wins, then the usual install locations.
    On Windows `shutil.which` already tries PATHEXT, so `name` is bare.
    """
    found = shutil.which(name)
    if found:
        return found
    exts = os.environ.get("PATHEXT", ".EXE").split(os.pathsep) if IS_WINDOWS else [""]
    for directory in tool_dirs():
        for ext in exts:
            candidate = os.path.join(directory, name + ext.lower())
            if os.access(candidate, os.X_OK) and os.path.isfile(candidate):
                return candidate
    return ""


# One line per tool, per platform: what the student types to get it. The
# error that names a missing tool carries this, so nobody reads a stack.
_HINTS = {
    "tectonic": ("brew install tectonic",
                 "download tectonic.exe from https://github.com/tectonic-typesetting/tectonic/releases "
                 "and put it on PATH"),
    "tesseract": ("brew install tesseract",
                  "winget install --id UB-Mannheim.TesseractOCR"),
    "node": ("brew install node", "winget install --id OpenJS.NodeJS.LTS"),
    "ffmpeg": ("brew install ffmpeg", "winget install --id Gyan.FFmpeg"),
    "whisper-cli": ("brew install whisper-cpp",
                    "download whisper.cpp from https://github.com/ggml-org/whisper.cpp/releases "
                    "and put whisper-cli.exe on PATH"),
    "python": ("brew install python@3.12", "winget install --id Python.Python.3.12"),
}


def install_hint(tool: str) -> str:
    mac, windows = _HINTS.get(tool, (f"install {tool}", f"install {tool}"))
    return windows if IS_WINDOWS else mac


def notify(title: str, message: str) -> None:
    """Best-effort desktop notification. Never fail the run over cosmetics."""
    try:
        if IS_MAC:
            subprocess.run(
                ["osascript", "-e",
                 f'display notification {message!r} with title {title!r}'],
                check=False, capture_output=True, timeout=10)
        elif IS_WINDOWS:
            subprocess.run(
                ["powershell", "-NoProfile", "-NonInteractive", "-Command",
                 _toast_script(title, message)],
                check=False, capture_output=True, timeout=15)
        elif shutil.which("notify-send"):
            subprocess.run(["notify-send", title, message],
                           check=False, capture_output=True, timeout=10)
    except Exception:                                   # noqa: BLE001
        pass


def _toast_script(title: str, message: str) -> str:
    """A WinRT toast from PowerShell, no module to install. The two strings
    are XML-escaped and single-quoted for PowerShell, so a title with an
    apostrophe or an ampersand cannot break out of either."""
    from xml.sax.saxutils import escape
    t, m = (escape(s).replace("'", "''") for s in (title, message))
    return (
        "[Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType = WindowsRuntime] > $null;"
        "[Windows.Data.Xml.Dom.XmlDocument, Windows.Data.Xml.Dom.XmlDocument, ContentType = WindowsRuntime] > $null;"
        "$xml = New-Object Windows.Data.Xml.Dom.XmlDocument;"
        f"$xml.LoadXml('<toast><visual><binding template=\"ToastGeneric\"><text>{t}</text><text>{m}</text></binding></visual></toast>');"
        "$toast = New-Object Windows.UI.Notifications.ToastNotification $xml;"
        # The AppUserModelID of Windows PowerShell: registered on every PC, so
        # the toast has a sender without StudyBuddy registering itself as an app.
        "[Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier("
        "'{1AC14E77-02E7-4E5D-B744-2EB1AE5198B7}\\WindowsPowerShell\\v1.0\\powershell.exe').Show($toast)"
    )


def open_file(path: Path | str) -> None:
    """Open a file with whatever the desktop uses for it. Best-effort."""
    try:
        if IS_WINDOWS:
            os.startfile(str(path))                      # type: ignore[attr-defined]
        elif IS_MAC:
            subprocess.run(["open", str(path)], check=False)
        else:
            subprocess.run(["xdg-open", str(path)], check=False)
    except Exception:                                   # noqa: BLE001
        pass


def pid_alive(pid: int) -> bool:
    """Whether a process with this pid exists. Used to tell a live lock from
    one left behind by a crash. When the answer cannot be had, the process is
    assumed alive: a lock kept an hour too long costs a sweep, a lock taken
    from a live run costs a calendar."""
    if pid <= 0:
        return False
    if IS_WINDOWS:
        import ctypes
        kernel32 = ctypes.windll.kernel32                # type: ignore[attr-defined]
        PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
        ERROR_INVALID_PARAMETER = 87                     # no such pid
        handle = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
        if not handle:
            # No such pid: dead. Anything else (access denied on another
            # user's process, say) is a live process we cannot inspect.
            return kernel32.GetLastError() != ERROR_INVALID_PARAMETER
        try:
            code = ctypes.c_ulong()
            STILL_ACTIVE = 259
            if kernel32.GetExitCodeProcess(handle, ctypes.byref(code)):
                return code.value == STILL_ACTIVE
            return True
        finally:
            kernel32.CloseHandle(handle)
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


class DirLock:
    """One run at a time, by a directory holding the owner's pid.

    On 2026-09-02 a hand-run sweep overlapped the scheduled one: both wrote
    the same calendar until Google rate-limited one of them, and their output
    interleaved in one log so the traceback looked like it belonged to the
    run that survived. `fcntl.flock` does not exist on Windows, so the lock
    is a rename: the pid is written into a staging directory first, and the
    staging directory is renamed onto the lock path. A rename onto an
    existing, non-empty directory fails on every filesystem StudyBuddy runs on,
    so there is never a moment when the lock exists without its pid, and two
    processes cannot both succeed.

    A lock whose pid is dead is stale. It is retired by renaming it to a
    unique name -- again only one process can win that rename -- before the
    winner publishes its own. `acquire()` returns the pid of the live holder
    when refused, -1 when refused without a readable pid, else 0.

    Before 2026-09-07 the transcription lock was a regular file held by
    flock. A file at the lock path is that: nothing holds it now (flock
    state dies with its process), so it is removed.
    """

    def __init__(self, path: Path, out=None) -> None:
        self.path = Path(path)
        self.out = out
        self.held = False

    # A stale lock may be taken over by one process at a time. Without this
    # two runs that both read a dead pid could both retire and both publish:
    # the second retirement would take the first's fresh lock. The token is
    # an exclusive create; a token older than this is itself a crash residue.
    TAKEOVER_STALE_SECONDS = 60

    def acquire(self) -> int:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        if self.path.is_file():
            self.path.unlink(missing_ok=True)
        staging = self.path.with_name(f"{self.path.name}.{os.getpid()}.staging")
        shutil.rmtree(staging, ignore_errors=True)
        staging.mkdir()
        (staging / "pid").write_text(str(os.getpid()))
        try:
            if self._publish(staging):
                return 0
            other = self._owner()
            if other and pid_alive(other):
                return other
            return self._take_over(staging)
        finally:
            shutil.rmtree(staging, ignore_errors=True)

    def _publish(self, staging: Path) -> bool:
        try:
            os.rename(staging, self.path)
        except OSError:
            return False
        self.held = True
        return True

    def _take_over(self, staging: Path) -> int:
        import time
        token = self.path.with_name(f"{self.path.name}.takeover")
        try:
            os.close(os.open(token, os.O_CREAT | os.O_EXCL | os.O_WRONLY))
        except FileExistsError:
            try:
                age = time.time() - token.stat().st_mtime
            except OSError:
                age = 0.0
            if age > self.TAKEOVER_STALE_SECONDS:
                token.unlink(missing_ok=True)
            return -1                   # someone is mid-takeover; not a live holder
        try:
            # Holding the token: re-read, because the lock may have changed
            # hands while the token was someone else's.
            other = self._owner()
            if other and pid_alive(other):
                return other
            if self.path.exists():
                retired = self.path.with_name(f"{self.path.name}.stale.{os.getpid()}")
                try:
                    os.rename(self.path, retired)
                except OSError:
                    return self._owner() or -1
                print(f"stale lock left by pid {other or 'unknown'} -- taking it over",
                      file=self.out or sys.stdout, flush=True)
                shutil.rmtree(retired, ignore_errors=True)
            return 0 if self._publish(staging) else (self._owner() or -1)
        finally:
            token.unlink(missing_ok=True)

    def _owner(self) -> int:
        try:
            return int((self.path / "pid").read_text().strip())
        except (OSError, ValueError):
            return 0

    def release(self) -> None:
        """Remove the lock -- only if it is still ours."""
        if self.held and self._owner() == os.getpid():
            shutil.rmtree(self.path, ignore_errors=True)
        self.held = False

    def __enter__(self) -> "DirLock":
        return self

    def __exit__(self, *exc: object) -> None:
        self.release()
