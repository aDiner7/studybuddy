"""Compile a drafted .tex into the PDF that is handed in.

Decision 2026-09-07. The engine is Tectonic: one binary, packages fetched on
first use, no TeX Live. It is looked up on PATH at call time so a student who
installs it after the first sweep needs no restart.
"""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

from studybuddy.platform import find_tool, install_hint


class LatexUnavailable(RuntimeError):
    """No engine on PATH."""


class LatexError(RuntimeError):
    """The document did not compile; the message carries the log tail."""


def engine() -> str | None:
    return find_tool("tectonic") or None


def _default_cache() -> Path:
    """Where this Tectonic keeps its bundle: the app-id folder on a Mac
    (the bare "Tectonic" folder is an older, usually empty, spelling)."""
    if sys.platform == "darwin":
        caches = Path.home() / "Library" / "Caches"
        for name in ("TectonicProject.Tectonic", "Tectonic"):
            if (caches / name).exists():
                return caches / name
        return caches / "TectonicProject.Tectonic"
    return Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache") / "Tectonic"


# What an untrusted compile may read on a Mac besides its job directory and
# the Tectonic cache: code trees only. Homebrew's var/ holds a Postgres
# data directory and its etc/ holds service secrets; /etc, /var/db and
# /Library/Preferences are not listed whole because a deployment may keep
# an env file or a service secret there (Codex pass D). The loader and the
# clock need the few files named under them.
SANDBOX_READ_ROOTS = ("/usr/bin", "/usr/lib", "/usr/libexec", "/usr/share", "/usr/sbin",
                  "/usr/local/bin", "/usr/local/Cellar", "/usr/local/lib", "/usr/local/opt", "/usr/local/share",
                  "/opt/homebrew/bin", "/opt/homebrew/Cellar", "/opt/homebrew/lib", "/opt/homebrew/opt",
                  "/opt/homebrew/share", "/opt/local/bin", "/opt/local/lib", "/opt/local/share",
                  "/System", "/Library/Apple", "/Library/Frameworks", "/bin", "/sbin", "/dev",
                  "/private/etc/localtime", "/etc/localtime", "/private/var/db/dyld", "/var/db/dyld",
                  "/private/var/db/timezone", "/var/db/timezone", "/private/var/select", "/var/select")


def _sandboxed(command: list[str], job: Path, cache: Path) -> list[str]:
    """The command wrapped in the platform's sandbox: bubblewrap on Linux
    (the server image), sandbox-exec on a Mac. LatexUnavailable when
    neither exists: a confined compile never falls back to an open one."""
    cache.mkdir(parents=True, exist_ok=True)
    bwrap = find_tool("bwrap")
    if bwrap:
        ro = [p for p in ("/usr", "/lib", "/lib64", "/bin", "/etc/ssl", "/etc/alternatives", "/opt")
              if Path(p).exists()]
        args = [bwrap, "--unshare-all", "--die-with-parent", "--new-session", "--dev", "/dev",
                "--proc", "/proc", "--tmpfs", "/tmp"]
        for p in ro:
            args += ["--ro-bind", p, p]
        args += ["--bind", str(job), str(job), "--bind", str(cache), str(cache), "--chdir", str(job)]
        return args + command
    sandbox_exec = find_tool("sandbox-exec") if sys.platform == "darwin" else ""
    if sandbox_exec:
        # Later rules win. The process may run, but reads nothing except
        # the operating system, the package managers' trees, the job
        # directory and the package cache: every other path, including a
        # home directory, the temp tree, an external volume or an
        # application-support folder, is denied because it is not listed
        # (Codex pass C). Metadata stays readable so paths resolve; the
        # network and every write outside the job and cache are denied.
        # /var is a symlink to /private/var on a Mac; a path may be seen
        # either way by the sandbox, so both spellings are allowed.
        job_alias = str(job).replace("/private/var/", "/var/", 1)
        cache_alias = str(cache).replace("/private/var/", "/var/", 1)
        readable = " ".join(f'(subpath "{p}")' for p in SANDBOX_READ_ROOTS + (str(job), job_alias, str(cache), cache_alias))
        profile = (
            "(version 1)(allow default)(deny network*)"
            "(deny file-read*)(allow file-read-metadata)"
            # The root directory itself: a process cannot start without it.
            f"(allow file-read* (literal \"/\") {readable})"
            "(deny file-write*)"
            f"(allow file-write* (subpath \"{job}\") (subpath \"{job_alias}\") (subpath \"{cache}\")"
            f" (subpath \"{cache_alias}\") (subpath \"/dev\"))"
        )
        return [sandbox_exec, "-p", profile] + command
    raise LatexUnavailable("no sandbox for an untrusted document: install bubblewrap (bwrap)")


def compile_pdf(tex: Path, timeout: int = 300, confined: bool = False) -> Path:
    """`<stem>.pdf` beside `tex`, freshly built.

    Runs in the .tex's own directory so \\input and figures resolve the way
    they would in Overleaf. Tectonic writes only the PDF -- no .aux or .log
    litter beside the brief.
    """
    binary = engine()
    if not binary:
        raise LatexUnavailable(
            f"no LaTeX engine on PATH; install it with `{install_hint('tectonic')}` and re-run")
    tex = Path(tex).resolve()
    command = [binary, "--outdir", str(tex.parent), tex.name]
    env = None
    if confined:
        command.insert(1, "--only-cached")      # no network in the sandbox: the cache is all there is
        # A document from someone else compiles inside a sandbox that can
        # read the TeX installation and its package cache, read and write
        # the job's own directory, and nothing else: no network, none of
        # the server's environment. Tectonic's untrusted mode (no shell
        # escape) is set as well, but it is the sandbox that confines file
        # reads: an absolute \input still resolves without it. Without a
        # sandbox the compile is refused rather than run loose.
        cache = Path(os.environ.get("TECTONIC_CACHE_DIR") or _default_cache())
        env = {"PATH": os.environ.get("PATH", ""), "HOME": str(tex.parent),
               "TECTONIC_UNTRUSTED_MODE": "1", "TECTONIC_CACHE_DIR": str(cache), "LANG": "C.UTF-8"}
        command = _sandboxed(command, tex.parent, cache)
    try:
        proc = subprocess.run(
            command, cwd=tex.parent, capture_output=True, text=True, timeout=timeout, env=env)
    except subprocess.TimeoutExpired as exc:
        # A runaway compile (a loop in a macro) is a document problem, and
        # the upload sweep must carry on to the other drafts.
        raise LatexError(f"{tex.name} did not compile within {timeout}s") from exc
    pdf = tex.with_suffix(".pdf")
    if proc.returncode != 0 or not pdf.exists():
        # The useful line is near the end: "! LaTeX Error: ..." followed by
        # the line number. The head is package loading noise.
        tail = "\n".join((proc.stderr or proc.stdout).strip().splitlines()[-25:])
        raise LatexError(f"{tex.name} did not compile:\n{tail}")
    return pdf
