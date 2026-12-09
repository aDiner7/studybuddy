"""Compiling a drafted .tex to the PDF that is handed in.

The engine is Tectonic, one binary; the tests that need it skip when it is
absent so the suite stays green on a machine that has not installed it.
"""
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import pytest

from studybuddy.latex import LatexError, LatexUnavailable, compile_pdf, engine

MINIMAL = r"""\documentclass{article}
\begin{document}
Let $x^2 = 4$, so $x = \pm 2$.
\end{document}
"""

needs_engine = pytest.mark.skipif(engine() is None, reason="no tectonic on PATH")


@needs_engine
def test_a_document_compiles_to_a_pdf_beside_it(tmp_path):
    tex = tmp_path / "PHY-1021-241-1.tex"
    tex.write_text(MINIMAL)
    pdf = compile_pdf(tex)
    assert pdf == tmp_path / "PHY-1021-241-1.pdf"
    assert pdf.read_bytes().startswith(b"%PDF")


@needs_engine
def test_a_broken_document_raises_with_the_log_not_a_traceback(tmp_path):
    """The upload sweep prints this; it must say what is wrong in the source."""
    tex = tmp_path / "bad.tex"
    tex.write_text(MINIMAL.replace(r"\end{document}", r"\end{itemize}"))
    with pytest.raises(LatexError) as err:
        compile_pdf(tex)
    assert "itemize" in str(err.value)


def test_a_missing_engine_says_how_to_install_it(tmp_path, monkeypatch):
    """A user who has not installed the engine gets the install line, not a stack."""
    from studybuddy import platform
    monkeypatch.setattr(shutil, "which", lambda name: None)
    monkeypatch.setattr(platform, "tool_dirs", lambda: ())
    tex = tmp_path / "x.tex"
    tex.write_text(MINIMAL)
    with pytest.raises(LatexUnavailable) as err:
        compile_pdf(tex)
    from studybuddy.platform import install_hint
    assert install_hint("tectonic") in str(err.value)
    assert "tectonic" in str(err.value)


def test_a_runaway_compile_is_a_compile_error_not_a_crash(tmp_path, monkeypatch):
    """The upload sweep catches LatexError and moves on; a raw
    TimeoutExpired would end the run before the registry is written."""
    import subprocess
    monkeypatch.setattr(shutil, "which", lambda name: "/usr/bin/tectonic")

    def boom(*a, **kw):
        raise subprocess.TimeoutExpired(cmd="tectonic", timeout=1)
    monkeypatch.setattr(subprocess, "run", boom)
    tex = tmp_path / "x.tex"
    tex.write_text(MINIMAL)
    with pytest.raises(LatexError, match="within"):
        compile_pdf(tex, timeout=1)


@pytest.mark.skipif(sys.platform != "darwin" or not shutil.which("sandbox-exec"), reason="macOS sandbox only")
def test_the_mac_sandbox_denies_reads_outside_the_allowlist(tmp_path):
    """Codex pass C: a file that is in none of the old denied subtrees
    (/var/tmp is neither a home, the temp tree, nor /tmp) must still be
    unreadable; the job directory stays readable."""
    from studybuddy.latex import _sandboxed
    outside = Path(tempfile.mkdtemp(prefix="studybuddy-canary-", dir="/private/var/tmp")) / "canary.txt"
    outside.write_text("CANARY-outside")
    inside = tmp_path / "job" / "inside.txt"
    inside.parent.mkdir()
    inside.write_text("INSIDE")
    cache = tmp_path / "cache"
    try:
        denied = subprocess.run(_sandboxed(["/bin/cat", str(outside)], inside.parent, cache),
                                capture_output=True, text=True, timeout=30)
        allowed = subprocess.run(_sandboxed(["/bin/cat", str(inside)], inside.parent, cache),
                                 capture_output=True, text=True, timeout=30)
    finally:
        shutil.rmtree(outside.parent, ignore_errors=True)
    assert denied.returncode != 0 and "CANARY-outside" not in denied.stdout
    assert allowed.returncode == 0 and allowed.stdout == "INSIDE"
    # A second student's job directory, the home directory and Homebrew's
    # data tree are just as closed (in-house audit).
    others = [tmp_path / "other-job" / "theirs.txt", Path.home() / f".studybuddy-canary-{tmp_path.name}"]
    brew_var = Path("/opt/homebrew/var")
    if brew_var.is_dir() and os.access(brew_var, os.W_OK):
        others.append(brew_var / f"studybuddy-canary-{tmp_path.name}")
    for canary in others:
        canary.parent.mkdir(exist_ok=True)
        canary.write_text("CANARY-other")
        try:
            got = subprocess.run(_sandboxed(["/bin/cat", str(canary)], inside.parent, cache),
                                 capture_output=True, text=True, timeout=30)
        finally:
            canary.unlink()
        assert got.returncode != 0 and "CANARY-other" not in got.stdout, canary


def test_the_mac_sandbox_lists_no_configuration_root():
    """Codex pass D: /etc, /var/db and /Library/Preferences whole would hand
    a compile any env file a deployment keeps there."""
    from studybuddy.latex import SANDBOX_READ_ROOTS
    broad = {"/", "/private", "/private/var", "/private/etc", "/etc", "/private/var/db", "/var/db", "/var",
             "/Library", "/Library/Preferences", "/usr", "/usr/local", "/opt", "/opt/homebrew", "/opt/local",
             "/Users", "/tmp", "/private/tmp", "/private/var/folders", "/Library/Application Support"}
    assert not broad & set(SANDBOX_READ_ROOTS)
    assert not any(r.startswith(("/opt/homebrew/var", "/opt/homebrew/etc", "/usr/local/var", "/usr/local/etc"))
                   for r in SANDBOX_READ_ROOTS)
