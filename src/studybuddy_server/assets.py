"""The stylesheet and the script, served as files with a content hash in
the URL: a year of caching, and the strict Content-Security-Policy stays
(an inline <style> or <script> is blocked by default-src 'self', which is
why the first deploy rendered bare)."""
from __future__ import annotations

import hashlib
from pathlib import Path

STATIC = Path(__file__).parent / "static"
MEDIA = {"studybuddy.css": "text/css; charset=utf-8", "studybuddy.js": "text/javascript; charset=utf-8",
         # Session replay (replay.js says what and why): posthog-js's own bundle, and its setup.
         "posthog.js": "text/javascript; charset=utf-8", "replay.js": "text/javascript; charset=utf-8",
         # The marketing page (site.py), split into files by the site repo's
         # build.py and copied here by scripts/site_sync.sh.
         "site.css": "text/css; charset=utf-8", "site.js": "text/javascript; charset=utf-8",
         # The landing page (site.html, redesign 2026-11-08): its styles, its motion, and its three faces
         # (SIL OFL, self-hosted: Bricolage Grotesque for display, Geist for text, Archivo for the strong phrases).
         "landing.css": "text/css; charset=utf-8", "landing.js": "text/javascript; charset=utf-8",
         "landing-boot.js": "text/javascript; charset=utf-8",
         "landing-bricolage.woff2": "font/woff2", "landing-geist.woff2": "font/woff2", "landing-archivo.woff2": "font/woff2",
         # Earn at /earn (earn.py), which wears the marketing page's look: its form's rules, and its Copy button.
         "earn.css": "text/css; charset=utf-8", "earn.js": "text/javascript; charset=utf-8",
         "welcome.js": "text/javascript; charset=utf-8",          # the referral welcome page's text link (2026-11-17)
         # The connector page at /connector (connector.py), on Earn's look: its sections.
         "connector.css": "text/css; charset=utf-8", "skin.css": "text/css; charset=utf-8",
         # The member card (/member/card): drawn on a canvas, tilted on screen, saved flat as a PNG.
         "member-card.js": "text/javascript; charset=utf-8",
         # StudyBuddy for Canvas (decision 2026-10-12): setup's Add/Connect swap, and the first send followed live.
         "extension-connect.js": "text/javascript; charset=utf-8",
         # The icon and the share card (site._head, 2026-10-05): the logo mark, and the landing hero at 1200x630.
         "favicon.svg": "image/svg+xml", "favicon.ico": "image/x-icon", "apple-touch-icon.png": "image/png",
         "og.jpg": "image/jpeg",
         # Inter (SIL OFL), self-hosted: the policy allows no font from another origin.
         "site-inter.woff2": "font/woff2",
         # Source Serif 4 (SIL OFL), the dashboard's serif; it reuses Inter above as its sans.
         "studybuddy-serif.woff2": "font/woff2",
         # Each tab's capture twice: the desktop one, and "-m", the phone's.
         **{f"site-{tab}{m}.jpg": "image/jpeg" for tab in ("today", "assignments", "review", "notes", "status")
            for m in ("", "-m")},
         # The landing hero's demo video and its first frame (site._fill, 2026-10-13).
         "site-hero.mp4": "video/mp4", "site-hero.jpg": "image/jpeg",
         # Its vertical cut, for phones (site.html <source media>, 2026-10-14).
         "site-hero-m.mp4": "video/mp4", "site-hero-m.jpg": "image/jpeg",
         # The two story bands as phone videos, each with its first frame (site._fill, 2026-11-12).
         **{f"band-{n}.{x}": m for n in ("school", "internships") for x, m in (("mp4", "video/mp4"), ("jpg", "image/jpeg"))},
         # The Canvas step's clip and its first frame (onboarding.canvas_block).
         **{f"{n}.{x}": m for n in ("canvas-token", "cal-iphone", "cal-google", "agent-claude",
                                            "agent-claude-phone", "agent-chatgpt")
            for x, m in (("mp4", "video/mp4"), ("jpg", "image/jpeg"))}}


def asset(name: str) -> tuple[bytes, str] | None:
    """(bytes, media type) for a known file, None for anything else: the
    route never touches the filesystem with a caller's name."""
    if name not in MEDIA:
        return None
    return (STATIC / name).read_bytes(), MEDIA[name]


def version(name: str) -> str:
    data, _ = asset(name)
    return hashlib.sha256(data).hexdigest()[:12]


def url(name: str) -> str:
    return f"/static/{name}?v={version(name)}"


def head() -> str:
    """The two tags every page carries."""
    return f"<link rel=stylesheet href='{url('studybuddy.css')}'><script defer src='{url('studybuddy.js')}'></script>"
