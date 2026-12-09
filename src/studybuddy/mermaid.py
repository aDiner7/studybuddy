"""Render a Mermaid diagram to a PNG, for documents that cannot draw one.

The dashboard draws diagrams itself -- the artifact runtime renders Mermaid
natively. A Google Doc cannot, so the concept map used to be carried as source
text, which is a diagram only to someone willing to read graph syntax.

Rendering is done by mermaid-cli in tools/jsrunner. It is an optional
dependency: without it `png_of()` returns None and the caller falls back to
the source block. A missing renderer must degrade, never crash a sweep.
"""
from __future__ import annotations

import base64
import json
import os
import re
import struct
import subprocess
import tempfile
import zlib
from pathlib import Path

from studybuddy.platform import find_tool

ROOT = Path(__file__).resolve().parents[2]
# The JS entry point, not the .bin shim: the shim is a shell script on a Mac
# and a .cmd on Windows, and neither runs under `node`.
MMDC = Path(os.environ.get("STUDYBUDDY_MMDC")
            or ROOT / "tools" / "jsrunner" / "node_modules" / "@mermaid-js" / "mermaid-cli" / "src" / "cli.js")
# A puppeteer config for a container, where Chromium runs without a sandbox
# and lives at a fixed path. Unset on a Mac, where the bundled browser is fine.
PUPPETEER_CONFIG = os.environ.get("STUDYBUDDY_PUPPETEER_CONFIG", "")
# 1000px: readable when Docs scales it to the page width and when printed,
# without the ~84KB of base64 that 1600px costs. The document is embedded as a
# data URI, so every pixel is paid for in the upload.
WIDTH = 1000
TIMEOUT = 90

# StudyBuddy's look (DESIGN.md), with diagram-design's restraint: hairline boxes
# on the ground, ink text, no fills, no shadows, no accent -- blue means "act"
# and a concept map asks for nothing. Inter is installed in the image, not
# loaded here: mermaid-cli adds the stylesheet after it has sized the boxes,
# so a linked font clipped the text. Where Inter is missing (a student's Mac)
# the fallback is used for sizing and drawing alike.
GROUND = "#faf9f6"
THEME = {
    "theme": "base",
    "themeVariables": {
        "fontFamily": "Inter, 'Helvetica Neue', Arial, sans-serif", "fontSize": "15px",
        "background": GROUND, "primaryColor": GROUND, "primaryTextColor": "#1d1c1a",
        "primaryBorderColor": "#b9b6ae", "lineColor": "#8f8c85", "edgeLabelBackground": GROUND,
        "tertiaryColor": GROUND, "clusterBkg": GROUND, "clusterBorder": "#d8d5cd",
    },
    "flowchart": {"curve": "basis", "nodeSpacing": 36, "rankSpacing": 48, "padding": 14},
}
THEME_CSS = (".node rect,.node polygon,.node circle{stroke-width:1px!important;rx:4px;ry:4px}"
             ".edgeLabel,.edgeLabel p{color:#5e5c57!important;font-size:13px}"
             ".flowchart-link{stroke-width:1.25px!important}"
             ".nodeLabel{line-height:1.35}")
# Written into every cached picture, so one drawn in an older style is
# known and redrawn. Change it whenever THEME or THEME_CSS changes.
IEND = b"\x00\x00\x00\x00IEND\xaeB`\x82"      # the chunk every whole PNG ends with
STYLE = b"studybuddy-diagram-style\x002026-09-28"


def node_binary() -> str:
    """An absolute path to node, or "" when there is none.

    mmdc's shebang is `#!/usr/bin/env node`, and the scheduler hands a job a
    near-empty PATH: run directly it failed with "env: node: No such file or
    directory" and every scheduled document silently lost its diagram. So
    node is resolved here and invoked explicitly. See studybuddy.platform.
    """
    return find_tool("node")


def available() -> bool:
    return MMDC.exists() and bool(node_binary())


# A node's box or diamond whose label has a parenthesis and no quote. Not a
# shape that opens with its own bracket -- [(db)], [[sub]], [/x/], [\\x\\],
# {{hex}} -- nor an edge label, which is |...| and not a node.
_BARE = re.compile(r"(\b[\w-]+)(\[(?![(\[/\\])|\{(?!\{))([^\[\]{}\"|\n]*[()][^\[\]{}\"|\n]*)([\]}])")
_FLOWCHART = re.compile(r"^\s*(graph|flowchart)\b")
_CLOSE = {"[": "]", "{": "}"}


def quote_labels(source: str) -> str:
    """Parentheses in a `[...]` or `{...}` label, quoted. Mermaid reads `(` there
    as shape syntax and fails the whole diagram (an ECO note, 2026-09-29);
    agents write such labels all the time. The stored source is untouched:
    the cache is keyed on it, and only the drawing sees this. Flowcharts
    only, one line at a time: a class or ER diagram's `{...}` is a body with
    `method(arg)` in it, not a label."""
    if not _FLOWCHART.match(source):
        return source
    def quote(m: re.Match) -> str:
        node, opener, label, closer = m.groups()
        if _CLOSE[opener] != closer:
            return m.group(0)
        return f'{node}{opener}"{label}"{closer}'
    return _BARE.sub(quote, source)


def png_of(source: str, width: int = WIDTH) -> bytes | None:
    """The diagram as PNG bytes, or None when it cannot be rendered.

    None covers every failure -- no renderer, bad syntax, a hung headless
    browser -- because the caller's fallback is the same in all of them and a
    document without a picture beats a sweep that dies.
    """
    if not source.strip() or not available():
        return None
    with tempfile.TemporaryDirectory() as tmp:
        src = Path(tmp) / "d.mmd"
        out = Path(tmp) / "d.png"
        config, css = Path(tmp) / "theme.json", Path(tmp) / "theme.css"
        src.write_text(quote_labels(source))
        config.write_text(json.dumps(THEME))
        css.write_text(THEME_CSS)
        try:
            # node explicitly, never the shebang: see node_binary().
            command = [node_binary(), str(MMDC), "-i", str(src), "-o", str(out),
                       "-b", GROUND, "-w", str(width), "-c", str(config), "-C", str(css)]
            if PUPPETEER_CONFIG:
                command += ["-p", PUPPETEER_CONFIG]
            subprocess.run(command, capture_output=True, timeout=TIMEOUT, check=True)
        except (subprocess.CalledProcessError, subprocess.TimeoutExpired,
                OSError):
            return None
        return out.read_bytes() if out.exists() else None


def stamped(png: bytes) -> bytes:
    """The picture with STYLE in a tEXt chunk after the header, so the
    width and height the reader reads at fixed offsets do not move."""
    whole = png.startswith(b"\x89PNG\r\n\x1a\n") and png[12:16] == b"IHDR" and png.endswith(IEND)
    if current(png) or not whole:
        return png                   # already stamped, or not a whole PNG it can go into
    chunk = b"tEXt" + STYLE
    at = 8 + 25                      # signature, then IHDR's length, type, 13 bytes and CRC
    return png[:at] + struct.pack(">I", len(STYLE)) + chunk + struct.pack(">I", zlib.crc32(chunk)) + png[at:]


def current(png: bytes) -> bool:
    """Whether the picture was drawn in today's style."""
    return png.startswith(b"\x89PNG\r\n\x1a\n") and STYLE in png[:128]


def data_uri(png: bytes) -> str:
    return "data:image/png;base64," + base64.b64encode(png).decode()


# A US-Letter page with 1in margins is 6.5in wide and 9in tall.
#
# 620 wide is the full text column. 620 TALL, not 760: at 760 the picture
# needed nearly the whole page, so a heading above it left too little room
# and Docs moved the whole block to the next sheet -- leaving most of a page
# blank, which is what made the document look broken. At 620 the heading,
# picture and caption fit together on one page.
MAX_W, MAX_H = 620, 620


def png_size(png: bytes) -> tuple[int, int]:
    """(width, height) read straight from the PNG header.

    No image library: the dimensions live at a fixed offset in the IHDR
    chunk, and adding Pillow to a sweep for 8 bytes would be absurd.
    """
    if len(png) < 24 or png[:8] != b"\x89PNG\r\n\x1a\n":
        return (0, 0)
    return (int.from_bytes(png[16:20], "big"),
            int.from_bytes(png[20:24], "big"))


def fit(size: tuple[int, int], max_w: int = MAX_W,
        max_h: int = MAX_H) -> tuple[int, int]:
    """Scale to fit the page box, preserving aspect. Never enlarges.

    Capping WIDTH alone was the bug: a tall vertical graph at 620 wide came
    out taller than a page, so Docs pushed it to a fresh page and left the
    one before it mostly blank. A concept map is read whole or not at all.
    """
    width, height = size
    if width <= 0 or height <= 0:
        return (max_w, 0)
    scale = min(max_w / width, max_h / height, 1.0)
    return (round(width * scale), round(height * scale))
