"""The signed Send to StudyBuddy file posts where its source says (2026-12-09, Codex pass 2: the signed
file still posted to the retired Coast server after the source had moved on)."""
import plistlib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SOURCE = ROOT / "tools" / "send-to-studybuddy.shortcut.plist"
SIGNED = ROOT / "src" / "studybuddy_server" / "static" / "send-to-studybuddy.shortcut"


def _urls(node):
    if isinstance(node, dict):
        for k, v in node.items():
            if k == "WFURL" and isinstance(v, str):
                yield v
            yield from _urls(v)
    elif isinstance(node, list):
        for v in node:
            yield from _urls(v)


def test_the_signed_shortcut_posts_to_the_url_its_source_names():
    urls = set(_urls(plistlib.loads(SOURCE.read_bytes())))
    assert urls == {"https://app.studybuddy.example/helper/lecture"}
    signed = SIGNED.read_bytes()
    assert all(u.encode() in signed for u in urls)
    assert b"fly.dev" not in signed and b"coast" not in signed.lower()
