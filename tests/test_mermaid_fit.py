"""Sizing the rendered concept map so it lands on one page."""
import struct
import zlib

from studybuddy.mermaid import MAX_H, MAX_W, fit, png_size


def _png(width: int, height: int) -> bytes:
    """A minimal valid PNG header with the given dimensions."""
    ihdr = struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0)
    chunk = struct.pack(">I", len(ihdr)) + b"IHDR" + ihdr + \
        struct.pack(">I", zlib.crc32(b"IHDR" + ihdr))
    return b"\x89PNG\r\n\x1a\n" + chunk


def test_dimensions_come_from_the_png_header():
    assert png_size(_png(1000, 2400)) == (1000, 2400)


def test_a_non_png_reports_nothing_rather_than_raising():
    assert png_size(b"not a png at all, really") == (0, 0)


def test_a_tall_graph_is_capped_by_HEIGHT_not_width():
    """The bug: capping width alone left a 1000x2400 map 1488px tall at 620
    wide -- taller than a page, so Docs bumped it to a new sheet and left the
    previous one blank."""
    width, height = fit((1000, 2400))
    assert height <= MAX_H
    assert width < MAX_W
    assert abs(width / height - 1000 / 2400) < 0.01, "aspect not preserved"


def test_a_wide_graph_is_capped_by_width():
    width, height = fit((2000, 500))
    assert width == MAX_W
    assert height <= MAX_H


def test_a_small_diagram_is_never_enlarged():
    """Blowing a 300px map up to 620 makes it blurry for no gain."""
    assert fit((300, 200)) == (300, 200)


def test_an_unreadable_size_still_yields_a_usable_width():
    assert fit((0, 0))[0] == MAX_W


def test_a_container_can_name_the_cli_and_a_puppeteer_config(monkeypatch, tmp_path):
    """The Docker image keeps mermaid-cli outside the repo and runs Chromium
    without a sandbox; both come in through the environment."""
    import importlib
    import subprocess
    cli = tmp_path / "cli.js"
    cli.write_text("")
    monkeypatch.setenv("STUDYBUDDY_MMDC", str(cli))
    monkeypatch.setenv("STUDYBUDDY_PUPPETEER_CONFIG", "/app/puppeteer.json")
    from studybuddy import mermaid
    importlib.reload(mermaid)
    try:
        seen = {}

        def run(command, **kw):
            seen["command"] = command
            (tmp_path / "d.png").write_bytes(b"")
            return subprocess.CompletedProcess(command, 0)
        monkeypatch.setattr(mermaid.subprocess, "run", run)
        monkeypatch.setattr(mermaid, "node_binary", lambda: "/usr/bin/node")
        mermaid.png_of("graph TD; A-->B")
        assert seen["command"][1] == str(cli)
        assert seen["command"][-2:] == ["-p", "/app/puppeteer.json"]
    finally:
        monkeypatch.delenv("STUDYBUDDY_MMDC")
        monkeypatch.delenv("STUDYBUDDY_PUPPETEER_CONFIG")
        importlib.reload(mermaid)


def test_the_studybuddy_theme_goes_to_the_renderer(monkeypatch, tmp_path):
    """Diagrams are drawn in StudyBuddy's ink on its ground, not mermaid's
    default purple on white (2026-09-28). The theme reaches mermaid-cli as
    a config and a stylesheet; the puppeteer config stays last."""
    import json
    import subprocess
    from studybuddy import mermaid
    seen = {}

    def run(command, **kw):
        c = command
        seen["background"] = c[c.index("-b") + 1]
        seen["config"] = json.loads(open(c[c.index("-c") + 1]).read())
        seen["css"] = open(c[c.index("-C") + 1]).read()
        return subprocess.CompletedProcess(command, 0)
    monkeypatch.setattr(mermaid.subprocess, "run", run)
    monkeypatch.setattr(mermaid, "available", lambda: True)
    monkeypatch.setattr(mermaid, "node_binary", lambda: "/usr/bin/node")
    mermaid.png_of("graph TD; A-->B")
    assert seen["background"] == mermaid.GROUND == "#faf9f6"
    variables = seen["config"]["themeVariables"]
    assert seen["config"]["theme"] == "base"
    assert variables["fontFamily"].startswith("Inter")
    assert variables["primaryColor"] == mermaid.GROUND
    # A font linked from the stylesheet arrives after mermaid has sized the
    # boxes and clips the text ("Where is the thesis placec"): the font is
    # installed, never loaded from CSS.
    assert "@font-face" not in seen["css"]


def test_a_stamp_marks_the_style_a_picture_was_drawn_in():
    from studybuddy import mermaid
    png = _png(1000, 400) + mermaid.IEND
    assert mermaid.stamped(_png(1000, 400)) == _png(1000, 400), "cut off after the header: left alone"
    assert not mermaid.current(png)
    stamped = mermaid.stamped(png)
    assert mermaid.current(stamped)
    assert mermaid.stamped(stamped) == stamped, "stamping twice changes nothing"
    assert png_size(stamped) == (1000, 400), "the header the reader sizes from is untouched"
    assert not mermaid.current(b"not a png")
